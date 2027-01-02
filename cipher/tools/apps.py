import os

from .. import apps
from . import ToolError, tool


@tool(patterns=[r"(?:open|launch|start)(?: up)?(?: the)? (?P<name>.+?)(?: app)?"],
      examples={"fire up the calculator": "calculator"})
def open_app(name: str) -> str:
    """Open an application on this computer.

    Args:
        name: The app's name, for example "notepad"
    """
    # The name only selects an entry from the allowlist or the Start menu. It never reaches a shell.
    found = apps.find(name)
    if found is None:
        raise ToolError(f"I can't find an app called {name}.")
    key, target = found
    try:
        os.startfile(target)
    except OSError:
        return f"I couldn't open {key}. It may not be installed."
    return f"Opening {key}."
