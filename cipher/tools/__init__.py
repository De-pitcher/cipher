"""Tool registry. To add a skill, drop a .py file in this folder containing:

    from . import tool

    @tool(patterns=[r"flip a coin"])
    def flip_coin() -> str:
        '''Flip a coin.'''
        return "Heads."

The docstring and type hints become the schema the LLM sees. Modules are imported
automatically, so nothing else needs to change.

If misheard speech could do harm, return a Confirm instead of acting:

        return Confirm("Delete the file notes?", lambda: delete(path))
"""
import importlib
import pkgutil
import re
from dataclasses import dataclass
from typing import Callable, Sequence


class ToolError(Exception):
    """An expected failure. Its message is spoken to the user."""


@dataclass
class Confirm:
    """Returned by a tool that must not act yet. The question is spoken, and the
    action runs only if the user's next words are a clear yes. Check the target
    again inside the action: things may have changed while the user was deciding."""
    question: str
    action: Callable[[], str]


@dataclass
class Tool:
    func: Callable[..., str | Confirm]
    patterns: list[re.Pattern]
    direct: bool


_registry: dict[str, Tool] = {}


def tool(patterns: Sequence[str] = (), direct: bool = True):
    """Register a function as a tool.

    patterns: regexes that must match the whole request; they run the tool without
              the LLM. Named groups become arguments.
    direct:   speak the return value as is, instead of passing it back to the LLM.
    """
    def register(func):
        _registry[func.__name__] = Tool(func, [re.compile(p, re.I) for p in patterns], direct)
        return func
    return register


def functions() -> list[Callable]:
    return [t.func for t in _registry.values()]


def is_direct(name: str) -> bool:
    return name not in _registry or _registry[name].direct


def clean(text: str) -> str:
    """Strip punctuation and politeness, but keep numbers such as 1.5 and 10:30 intact."""
    text = re.sub(r"(?<=[a-z0-9])-(?=[a-z])", " ", text.replace("\u2019", "'"), flags=re.I)
    text = re.sub(r"(?!(?<=\d)[.:](?=\d))[^\w\s']", "", text).strip()
    text = re.sub(r"^(?:(?:hey|okay|ok|please|cipher|can you|could you)\s+)+", "", text, flags=re.I)
    return re.sub(r"\s+(?:please|for me)$", "", text, flags=re.I)


def match(text: str) -> str | Confirm | None:
    """Try the fast path. None means the LLM should handle the request."""
    cleaned = clean(text)
    for name, t in _registry.items():
        for pattern in t.patterns:
            m = pattern.fullmatch(cleaned)
            if m:
                try:
                    return t.func(**m.groupdict())
                except ToolError:
                    continue  # another tool may fit: "start a timer" also looks like an app
                except Exception as e:
                    return _failed(name, m.groupdict(), e)
    return None


def run(name: str, args: dict) -> str | Confirm:
    """Run a tool the LLM asked for. Always returns something speakable, or a Confirm."""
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
    try:
        return confirm.action()
    except ToolError as e:
        return str(e)
    except Exception as e:
        print(f"[tool error] {confirm.question!r}: {e!r}")
        return "Sorry, that didn't work."


def _failed(name: str, args: dict, error: Exception) -> str:
    print(f"[tool error] {name}({args}): {error!r}")
    return f"The {name.replace('_', ' ')} tool failed."


for _module in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{_module.name}")
