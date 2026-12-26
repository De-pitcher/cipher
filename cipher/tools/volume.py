from ..numbers import parse_level
from . import ToolError, tool

WORDS = {"louder": "up", "quieter": "down"}


def _speakers():
    """The Windows volume control of the current default output device."""
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()
    return AudioUtilities.GetSpeakers().EndpointVolume


@tool(patterns=[
    r"(?:set|change|turn|put)(?: the| my)? volume(?: up| down)? (?:to|at) (?P<change>.+)",
    r"(?:turn|put)(?: the| my)? volume (?P<change>(?:up|down)(?: by .+)?)",
    r"turn (?P<change>up|down)(?: the| my)? volume",
    r"volume (?P<change>.+)",
    r"(?P<change>mute|unmute)(?: the| my)?(?: volume| sound| audio| speakers| computer| laptop)?",
    r"(?:make it |turn it )?(?:a bit |a little )?(?P<change>louder|quieter)",
    r"(?:what(?:'s| is)|check)(?: the| my)? volume(?: level| at)?",
], examples={"I can barely hear you": "up", "shut the sound off": "mute"})
def set_volume(change: str = "") -> str:
    """Change or check the speaker volume.

    Args:
        change: A percentage such as "40", or "up", "down", "up by 20", "mute" or "unmute". Leave empty to check it
    """
    speakers = _speakers()
    current = round(speakers.GetMasterVolumeLevelScalar() * 100)
    change = str(change).strip().lower()
    change = WORDS.get(change, change)
    if not change:
        return f"The volume is {'muted' if speakers.GetMute() else f'at {current} percent'}."
    if change in ("mute", "unmute"):
        speakers.SetMute(change == "mute", None)
        return "Muted." if change == "mute" else f"Unmuted, at {current} percent."
    level = parse_level(change, current)
    if level is None:
        raise ToolError("I need a volume from 0 to 100 percent.")
    speakers.SetMasterVolumeLevelScalar(level / 100, None)
    if not change.startswith("down"):
        speakers.SetMute(False, None)
    return f"Volume at {level} percent."
