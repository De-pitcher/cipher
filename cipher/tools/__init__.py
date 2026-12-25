"""Tool registry. To add a skill, drop a .py file in this folder containing:

    from . import tool

    @tool(patterns=[r"flip a coin"])
    def flip_coin() -> str:
        '''Flip a coin.'''
        return "Heads."

The docstring and type hints become the schema the LLM sees. Modules are imported
automatically, so nothing else needs to change.
"""
import importlib
import pkgutil
import re
from dataclasses import dataclass
from typing import Callable, Sequence


class ToolError(Exception):
    """An expected failure. Its message is spoken to the user."""


@dataclass
class Tool:
    func: Callable[..., str]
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


def match(text: str) -> str | None:
    """Try the fast path. None means the LLM should handle the request."""
    cleaned = re.sub(r"[^\w\s']", "", text).strip()
    cleaned = re.sub(r"^(?:(?:hey|okay|ok|please|cipher|can you|could you)\s+)+", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+(?:please|for me)$", "", cleaned, flags=re.I)
    for name, t in _registry.items():
        for pattern in t.patterns:
            m = pattern.fullmatch(cleaned)
            if m:
                try:
                    return t.func(**m.groupdict())
                except ToolError:
                    return None
                except Exception as e:
                    return _failed(name, m.groupdict(), e)
    return None


def run(name: str, args: dict) -> str:
    """Run a tool the LLM asked for. Always returns something speakable."""
    if name not in _registry:
        return f"I don't have a tool called {name}."
    try:
        return _registry[name].func(**args)
    except ToolError as e:
        return str(e)
    except Exception as e:
        return _failed(name, args, e)


def _failed(name: str, args: dict, error: Exception) -> str:
    print(f"[tool error] {name}({args}): {error!r}")
    return f"The {name.replace('_', ' ')} tool failed."


for _module in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{_module.name}")
