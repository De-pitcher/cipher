from .. import projects
from . import tool

SPOKEN = 5  # nobody wants to hear forty names


@tool(patterns=[
    r"(?:what|which|how many)(?: are)?(?: the| my)? projects?(?: do i have| do you know(?: about)?| are there| can you open)?",
    r"(?:list|show|name|tell me)(?: me)?(?: all)?(?: of)?(?: the| my)? projects",
], examples={"what was I working on lately": ""})
def list_projects() -> str:
    """Say which coding projects the user has, most recent first."""
    names = [p.name for p in projects.recent()]
    if not names:
        return "I don't know any projects yet. List your folders in config.local.toml."
    if len(names) == 1:
        return f"You have one project, {names[0]}."
    first = names[:SPOKEN]
    listed = f"{', '.join(first[:-1])} and {first[-1]}"
    if len(names) <= SPOKEN:
        return f"You have {len(names)} projects: {listed}."
    return f"You have {len(names)} projects. The most recent are {listed}."
