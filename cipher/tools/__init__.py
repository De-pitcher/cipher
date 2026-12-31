"""Tool registry. To add a skill, drop a .py file in this folder containing:

    from . import tool

    @tool(patterns=[r"flip a coin"])
    def flip_coin() -> str:
        '''Flip a coin.'''
        return "Heads."

The docstring describes the intent to the model. Modules are imported automatically.

If misheard speech could do harm, return a Confirm instead of acting:

        return Confirm("Delete the file notes?", lambda: delete(path))

If the user should dictate something, return an Ask. It gets their next words exactly as spoken:

        return Ask("What should the note say?", lambda words: save(words))
"""
import importlib
import inspect
import pkgutil
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Mapping, Sequence

if TYPE_CHECKING:
    from ..projects import Project


class ToolError(Exception):
    """An expected failure. Its message is spoken to the user."""


@dataclass
class Question:
    question: str
    project: str | None = field(default=None, kw_only=True)
    target: "Project | None" = field(default=None, kw_only=True)


@dataclass
class Confirm(Question):
    """Returned by a tool that must not act yet. The question is spoken, and the
    action runs only if the user's next words are a clear yes. Check the target
    again inside the action: things may have changed while the user was deciding."""
    action: Callable[[], str]
    verb: str = ""
    qualifier: str = ""  # optional words allowed after yes for this specific action


@dataclass
class Ask(Question):
    """Request a field. Project, task and identity slots accept interruptions.
    Other dictation stays literal. Return a Confirm before acting on task text."""
    use: Callable[[str], str | Question]
    slot: str = "dictation"


@dataclass
class Choice(Question):
    """A follow-up with a fixed set of answers. An optional model suggestion
    can only select an index, and must still go through the tool's confirmation."""
    options: tuple[str, ...]
    match: Callable[[str], list[int]]
    select: Callable[[int], str | Question]
    restart: Ask
    suggest: bool = False
    description: str = ""
    offset: int = 0
    hints: tuple[str, ...] = ()
    on_explicit: Callable[[int], None] | None = None


@dataclass
class Tool:
    func: Callable[..., str | Question]
    patterns: list[re.Pattern]
    direct: bool
    examples: Mapping[str, str]
    verbatim: bool = False
    dictated: tuple[str, ...] = ()


_registry: dict[str, Tool] = {}


def tool(patterns: Sequence[str] = (), direct: bool = True, examples: Mapping[str, str] = {},
         verbatim: bool = False, dictated: tuple[str, ...] = ()):
    """Register a function as a tool.

    patterns: regexes that must match the whole request; they run the tool without
              the LLM. Named groups become arguments.
    direct:   speak the return value as is, instead of passing it back to the LLM.
    examples: {request: argument} shown to the LLM. One is usually enough. Use wording
              the patterns don't cover, since that is what the LLM has to deal with.
    verbatim: match the patterns against the words with their punctuation, for dictation.
    dictated: arguments that only a human can supply, excluded from the model schema.
    """
    def register(func):
        _registry[func.__name__] = Tool(func, [re.compile(p, re.I | re.S) for p in patterns],
                                        direct, examples, verbatim, dictated)
        return func
    return register


PREFIX = r"^(?:(?:hey|okay|ok|please|cipher|can you|could you|cool|all right|alright|now)\b[\s,.!]*)+"


def clean(text: str, *, keep_prefix: bool = False) -> str:
    """Strip punctuation and politeness, but keep numbers such as 1.5 and 10:30 intact."""
    text = re.sub(r"(?<=[a-z0-9])-(?=[a-z])", " ", text.replace("\u2019", "'"), flags=re.I)
    text = re.sub(r"(?!(?<=\d)[.:](?=\d))[^\w\s']", "", text).strip()
    if not keep_prefix:
        text = re.sub(PREFIX, "", text, flags=re.I) or text
    return re.sub(r"\s+(?:please|for me)$", "", text, flags=re.I)


def _exact(text: str) -> str:
    """The user's own words, without a leading "hey Cipher, please"."""
    return re.sub(PREFIX, "", text.strip(), flags=re.I)


def without_task(text: str) -> str:
    """Exclude only the dictated task when looking for multiple user requests."""
    exact = _exact(text)
    for pattern in _registry["start_agent"].patterns:
        match = pattern.fullmatch(exact)
        if match and match.groupdict().get("task"):
            return exact[:match.start("task")] + exact[match.end("task"):]
    return text


def proposals(text: str):
    """Pattern matching is pure. A proposed tool has no access to a device yet."""
    from ..intent import Intent

    cleaned, exact = clean(text), _exact(text)
    for name, t in _registry.items():
        for pattern in t.patterns:
            m = pattern.fullmatch(exact if t.verbatim else cleaned)
            if m:
                yield Intent(name, {k: v for k, v in m.groupdict().items() if v is not None})


def match(text: str, session=None):
    """Programmatic entry point using the same ranking as a spoken turn."""
    from ..controller import inspect as inspect_turn

    turn = inspect_turn(text)
    return dispatch_turn(turn, session)


def dispatch_turn(turn, session):
    if not turn.read_back:
        return dispatch(turn.candidates, session)
    from ..intent import review
    plan, = turn.candidates
    # Force the spoken read-back even when the text names an allowed app.
    prompt = review(plan, "")
    if not prompt:
        return plan, "Please restate the command."
    return plan, Confirm(prompt, lambda: run(plan.name, plan.args, session))


def dispatch(candidates, session):
    """A read-only lookup can decline a candidate before any side effect."""
    for plan in candidates:
        try:
            return plan, run(plan.name, plan.args, session, defer=True)
        except ToolError:
            continue
    return None


def run(name: str, args: dict, session=None, *, defer: bool = False) -> str | Question:
    """Execute a validated action. Only application code may inject a session."""
    if session and session.cancel and session.cancel.is_set():
        return "Interrupted."
    if name not in _registry:
        return f"I don't have a tool called {name}."
    func = _registry[name].func
    if "_session" in inspect.signature(func).parameters:
        args = {**args, "_session": session}
    try:
        return func(**args)
    except ToolError as e:
        if defer:
            raise
        return str(e)
    except Exception as e:
        return _failed(name, args, e)


def run_confirmed(confirm: Confirm) -> str:
    """Run an action the user has just said yes to."""
    return _settle(confirm, confirm.action)


def run_answered(ask: Ask, words: str) -> str | Question:
    """Hand over the words the user has just dictated."""
    return _settle(ask, lambda: ask.use(words))


def run_choice(question: Choice, index: int) -> str | Question:
    return _settle(question, lambda: question.select(index))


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
