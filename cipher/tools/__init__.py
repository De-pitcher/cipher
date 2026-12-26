"""Tool registry. To add a skill, drop a .py file in this folder containing:

    from . import tool

    @tool(patterns=[r"flip a coin"])
    def flip_coin() -> str:
        '''Flip a coin.'''
        return "Heads."

The docstring becomes the command list the LLM sees, and it calls a tool by writing
"/flip_coin". Modules are imported automatically, so nothing else needs to change.

If misheard speech could do harm, return a Confirm instead of acting:

        return Confirm("Delete the file notes?", lambda: delete(path))

If the user should dictate something, return an Ask. It gets their next words exactly as spoken:

        return Ask("What should the note say?", lambda words: save(words))
"""
import importlib
import inspect
import pkgutil
import re
from dataclasses import dataclass
from typing import Callable, Mapping, Sequence


class ToolError(Exception):
    """An expected failure. Its message is spoken to the user."""


@dataclass
class Question:
    question: str


@dataclass
class Confirm(Question):
    """Returned by a tool that must not act yet. The question is spoken, and the
    action runs only if the user's next words are a clear yes. Check the target
    again inside the action: things may have changed while the user was deciding."""
    action: Callable[[], str]


@dataclass
class Ask(Question):
    """Returned by a tool that needs dictated words. They skip the fast path and the LLM,
    so nothing rewords them. Return a Confirm from use() before acting on them."""
    use: Callable[[str], str | Question]


@dataclass
class Tool:
    func: Callable[..., str | Question]
    patterns: list[re.Pattern]
    direct: bool
    examples: Mapping[str, str]
    verbatim: bool = False


_registry: dict[str, Tool] = {}


def tool(patterns: Sequence[str] = (), direct: bool = True, examples: Mapping[str, str] = {},
         verbatim: bool = False):
    """Register a function as a tool.

    patterns: regexes that must match the whole request; they run the tool without
              the LLM. Named groups become arguments.
    direct:   speak the return value as is, instead of passing it back to the LLM.
    examples: {request: argument} shown to the LLM. One is usually enough. Use wording
              the patterns don't cover, since that is what the LLM has to deal with.
    verbatim: match the patterns against the words with their punctuation, for dictation.
    """
    def register(func):
        _registry[func.__name__] = Tool(func, [re.compile(p, re.I | re.S) for p in patterns], direct, examples, verbatim)
        return func
    return register


def command(name: str, *values: str) -> str:
    """How a call is written, by the LLM and in the conversation history."""
    return f"/{name} {' | '.join(values)}".strip()


def describe() -> str:
    """The commands, for the system prompt."""
    lines = []
    for name, t in _registry.items():
        summary, _, args = inspect.getdoc(t.func).partition("\n\nArgs:\n")
        about = " ".join(line.strip().rstrip(".") + "." for line in args.splitlines())
        lines.append(f"{command(name, *(f'<{p}>' for p in _params(name)))}  {summary} {about}".strip())
    return "\n".join(lines)


def examples() -> str:
    return "\n".join(f"{request} -> {command(name, value)}"
                     for name, t in _registry.items() for request, value in t.examples.items())


def parse(line: str) -> tuple[str, dict]:
    """Split a command written by the LLM into a tool name and its arguments."""
    name, _, rest = line.strip().lstrip("/").partition(" ")
    params = _params(name) if name in _registry else []
    values = [v.strip() for v in rest.split("|", max(0, len(params) - 1))]
    return name, {p: v for p, v in zip(params, values) if v}


def _params(name: str) -> list[str]:
    return list(inspect.signature(_registry[name].func).parameters)


def is_direct(name: str) -> bool:
    return name not in _registry or _registry[name].direct


def clean(text: str) -> str:
    """Strip punctuation and politeness, but keep numbers such as 1.5 and 10:30 intact."""
    text = re.sub(r"(?<=[a-z0-9])-(?=[a-z])", " ", text.replace("\u2019", "'"), flags=re.I)
    text = re.sub(r"(?!(?<=\d)[.:](?=\d))[^\w\s']", "", text).strip()
    text = re.sub(r"^(?:(?:hey|okay|ok|please|cipher|can you|could you)\s+)+", "", text, flags=re.I)
    return re.sub(r"\s+(?:please|for me)$", "", text, flags=re.I)


def _exact(text: str) -> str:
    """The user's own words, without a leading "hey Cipher, please"."""
    return re.sub(r"^(?:(?:hey|okay|ok|please|cipher|can you|could you)\b[\s,.!]*)+", "", text.strip(), flags=re.I)


def match(text: str) -> tuple[str, str | Question] | None:
    """Try the fast path. Returns the command it ran and the result, or None if the
    LLM should handle the request."""
    cleaned = clean(text)
    for name, t in _registry.items():
        for pattern in t.patterns:
            m = pattern.fullmatch(_exact(text) if t.verbatim else cleaned)
            if m:
                used = command(name, *(m[p] for p in _params(name) if p in m.groupdict()))
                try:
                    return used, t.func(**m.groupdict())
                except ToolError:
                    continue  # another tool may fit: "start a timer" also looks like an app
                except Exception as e:
                    return used, _failed(name, m.groupdict(), e)
    return None


def run(name: str, args: dict) -> str | Question:
    """Run a tool the LLM asked for. Always returns something speakable, or a question."""
    if name not in _registry:
        return f"I don't have a tool called {name}."
    try:
        return _registry[name].func(**args)
    except ToolError as e:
        return str(e)
    except Exception as e:
        return _failed(name, args, e)


def run_confirmed(confirm: Confirm) -> str:
    """Run an action the user has just said yes to."""
    return _settle(confirm, confirm.action)


def run_answered(ask: Ask, words: str) -> str | Question:
    """Hand over the words the user has just dictated."""
    return _settle(ask, lambda: ask.use(words))


def _settle(question: Question, action: Callable[[], str | Question]) -> str | Question:
    try:
        return action()
    except ToolError as e:
        return str(e)
    except Exception as e:
        print(f"[tool error] {question.question!r}: {e!r}")
        return "Sorry, that didn't work."


def _failed(name: str, args: dict, error: Exception) -> str:
    print(f"[tool error] {name}({args}): {error!r}")
    return f"The {name.replace('_', ' ')} tool failed."


for _module in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{_module.name}")
