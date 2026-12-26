from datetime import datetime

from . import tool


@tool(patterns=[
    r"what(?:'s| is|s)? (?:the )?(?:time|date)(?: is it)?(?: now| today)?",
    r"what(?:'s| is) today's date",
    r"what day(?: of the week)? is (?:it|today)(?: today)?",
], examples={"how late is it": "", "is it Tuesday": "", "have the shops closed yet": "", "is it still summer": ""})
def get_time() -> str:
    """Get the current time, day of the week and date."""
    now = datetime.now()
    return f"It's {now.strftime('%I:%M %p').lstrip('0')} on {now.strftime('%A, %B')} {now.day}."
