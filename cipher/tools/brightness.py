from ..numbers import parse_level
from . import ToolError, tool

LOWEST = 10  # some screens go black at 0, which would be hard to undo


class _Screen:
    """The built-in display, through WMI. External monitors don't offer this."""

    def __init__(self):
        import comtypes
        from comtypes.client import CoGetObject

        comtypes.CoInitialize()
        self._wmi = CoGetObject(r"winmgmts:\\.\root\wmi", dynamic=True)

    def _first(self, name: str):
        try:
            for item in self._wmi.ExecQuery(f"SELECT * FROM {name} WHERE Active = TRUE"):
                return item
        except OSError:  # COMError: Windows reports "not supported" when there is no such display
            pass
        raise ToolError("I can't control the brightness of this screen.")

    def get(self) -> int:
        return self._first("WmiMonitorBrightness").Properties_("CurrentBrightness").Value

    def set(self, level: int) -> None:
        methods = self._first("WmiMonitorBrightnessMethods")
        args = methods.Methods_("WmiSetBrightness").InParameters.SpawnInstance_()
        args.Properties_("Timeout").Value = 0
        args.Properties_("Brightness").Value = level
        methods.ExecMethod_("WmiSetBrightness", args)


@tool(patterns=[
    r"(?:set|change|turn|put)(?: the| my)?(?: screen)? brightness(?: up| down)? (?:to|at) (?P<change>.+)",
    r"(?:turn|put)(?: the| my)?(?: screen)? brightness (?P<change>(?:up|down)(?: by .+)?)",
    r"turn (?P<change>up|down)(?: the| my)?(?: screen)? brightness",
    r"(?:screen )?brightness (?P<change>.+)",
    r"(?:what(?:'s| is)|check)(?: the| my)?(?: screen)? brightness(?: level| at)?",
], examples={"the display is blinding me": "down", "full brightness": "100"})
def set_brightness(change: str = "") -> str:
    """Change or check the screen brightness.

    Args:
        change: A percentage such as "40", or "up", "down" or "up by 20". Leave empty to check it
    """
    screen = _Screen()
    current = screen.get()
    change = str(change).strip()
    if not change:
        return f"The brightness is at {current} percent."
    level = parse_level(change, current)
    if level is None:
        raise ToolError("I need a brightness from 0 to 100 percent.")
    level = max(LOWEST, level)
    screen.set(level)
    return f"Brightness at {level} percent."
