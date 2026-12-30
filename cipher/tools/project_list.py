import re
from pathlib import Path

from .. import metadata, projects
from . import tool
from ._which import in_project

SPOKEN = 5  # nobody wants to hear forty names


@tool(patterns=[
    r"(?:how many|count|list|show)(?: the| my)? projects?\b.*\bparent (?:directory|folder)\b.*",
    r"(?:how many|count|list|show)(?: the| my)? projects?\b.*\b(?:one level up|next to (?:this|the current) project)",
])
def parent_projects(*, _session=None) -> str:
    """Count indexed projects directly inside the parent of the working directory."""
    catalog = projects.known()
    if notice := projects.index_notice():
        return notice
    focused = _session and "project" in _session.current_words.split() and _session.focus
    parent = (focused.path if focused else Path.cwd()).parent
    if isinstance(catalog, projects.Catalog):
        paths = [p for p in catalog.records if p.parent == parent]
    else:
        paths = {p.path for p in catalog if p.path.parent == parent}
    noun = "project" if len(paths) == 1 else "projects"
    answer = f"I have {len(paths)} indexed {noun} directly in {parent.name}."
    if _session and _session.current_words.startswith(("list", "show")) and paths:
        answer += " " + ", ".join(p.name for p in sorted(paths)[:SPOKEN]) + "."
    return answer


@tool(patterns=[
    r"(?:.*\b)?(?:what do you know about|tell me about|describe|do you have access to|do you know about|can you see)"
    r" (?:the |my )?(?P<project>.+?)(?: projects?| folder| repo)?",
])
def describe_project(project: str, *, _session=None) -> str:
    """Look up one indexed project and its local description.

    Args:
        project: Name of the project to inspect
    """
    catalog = projects.known()
    def describe(p):
        if not projects.available(p.path):
            return "That project is no longer available."
        if _session:
            _session.last_topic = "project"
            _session.discussed = p
        text = f"I found {p.name} in {p.path.parent.name}."
        if not isinstance(catalog, projects.Catalog) or p.path not in catalog.records:
            return text
        hint = catalog.records[p.path].info.hint
        if hint:
            text += f" Its stack includes {hint}."
        if catalog.metadata_enabled:
            line = re.split(r"(?<=[.!?])\s", metadata.introduction(p.path))[0]
            if line:
                text += f" Its README says, {line[:180]}"
        return text
    if project.casefold() in {"it", "that", "this project", "current", "this"}:
        current = _session and (_session.discussed or _session.focus)
        if current:
            return describe(current)
        if isinstance(catalog, projects.Catalog) and Path.cwd() in catalog.labels:
            return describe(catalog.labels[Path.cwd()])
    return in_project(project, describe, session=_session)


@tool(patterns=[
    r"(?:what|which|how many)(?: are)?(?: the| my)? projects?(?: do i have| do you know(?: about)?| are there| can you open)?",
    r"(?:list|show|name|tell me)(?: me)?(?: all)?(?: of)?(?: the| my)? projects",
], examples={"what was I working on lately": ""})
def list_projects() -> str:
    """Say which coding projects the user has, most recent first."""
    names = [p.name for p in projects.recent()]
    if not names:
        return projects.index_notice() or "I couldn't find any projects. Check the workspace folders in config.local.toml."
    if len(names) == 1:
        return f"You have one project, {names[0]}."
    first = names[:SPOKEN]
    listed = f"{', '.join(first[:-1])} and {first[-1]}"
    if len(names) <= SPOKEN:
        return f"You have {len(names)} projects: {listed}."
    return f"You have {len(names)} projects. The most recent are {listed}."


@tool(patterns=[r"(?:find|search for|look for) (?:the |my )?projects? (?:about |for |using |matching )?(?P<query>.+)",
                r"find (?:the )?(?P<query>.+ (?:connected|related) to .+)"],
      dictated=("query",))
def find_projects(query: str, *, _session=None) -> str:
    """Search local names and project metadata without opening anything."""
    catalog = projects.known()
    if not isinstance(catalog, projects.Catalog):
        return "The project index is unavailable."
    if notice := projects.index_notice():
        return notice
    focus = _session.focus if _session and {"this", "that", "its", "connected", "related"} & set(query.lower().split()) else None
    matches = catalog.suggest(query, focus)
    if not matches:
        return "I couldn't find a matching project."
    names = [p.name for p in projects.distinguish(matches)[:SPOKEN]]
    return f"I found {len(matches)}. " + ", ".join(names) + "."
