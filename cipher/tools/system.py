import os

import psutil

from . import tool

GB = 1024 ** 3


def _battery() -> str:
    b = psutil.sensors_battery()
    if b is None:
        return "I can't find a battery."
    return f"The battery is at {round(b.percent)} percent and {'plugged in' if b.power_plugged else 'not charging'}."


def _memory() -> str:
    m = psutil.virtual_memory()
    return f"{m.available / GB:.0f} of {m.total / GB:.0f} gigabytes of memory are free."


def _cpu() -> str:
    return f"The processor is at {round(psutil.cpu_percent(interval=0.5))} percent."


def _disk() -> str:
    d = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    return f"The main drive has {d.free / GB:.0f} gigabytes free."


PARTS = {"battery": _battery, "memory": _memory, "cpu": _cpu, "disk": _disk}
ALIASES = {"ram": "memory", "processor": "cpu", "storage": "disk", "drive": "disk"}


@tool(patterns=[
    r"(?:what(?:'s| is|s)|check|how(?:'s| is|s)|how much)(?: the| my)? "
    r"(?P<part>battery|memory|ram|cpu|processor|disk|storage)"
    r"(?: level| usage| space| status| percentage)?(?: do i have| is)?(?: left| free)?",
], examples={"will my charge last": "battery", "what is slowing this thing down": "cpu"})
def get_system_info(part: str = "all") -> str:
    """Check this computer's battery, memory, CPU or disk space.

    Args:
        part: One of "battery", "memory", "cpu", "disk" or "all"
    """
    key = part.strip().lower()
    key = ALIASES.get(key, key)
    if key in PARTS:
        return PARTS[key]()
    return " ".join(check() for check in PARTS.values())
