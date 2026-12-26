import os

from ..config import CONFIG
from . import ToolError, tool


@tool(patterns=[r"(?:open|launch|start)(?: up)?(?: the)? (?P<name>.+?)(?: app)?"],
      examples={"fire up the calculator": "calculator"})
def open_app(name: str) -> str:
    """Open an application on this computer.

    Args:
        name: The app's name, for example "notepad"
    """
    # The model only ever picks a key from the allowlist. Its text never reaches a shell.
    key = name.replace("_", " ").strip().lower()
    target = CONFIG["apps"].get(key)
    if target is None:
        raise ToolError(f"{name} isn't in my list of allowed apps.")
    try:
        os.startfile(target)
    except OSError:
        return f"I couldn't open {key}. It may not be installed."
    return f"Opening {key}."
