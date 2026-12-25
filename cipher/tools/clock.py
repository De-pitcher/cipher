from datetime import datetime

from . import tool


@tool(patterns=[
    r"what(?:'s| is|s)? (?:the )?(?:time|date)(?: is it)?(?: now| today)?",
    r"what day is (?:it|today)",
])
def get_time() -> str:
    """Get the current local date and time."""
    now = datetime.now()
    return f"It's {now.strftime('%I:%M %p').lstrip('0')} on {now.strftime('%A, %B')} {now.day}."
