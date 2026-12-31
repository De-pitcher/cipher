import re
from pathlib import Path

from .. import knowledge, projects
from . import ToolError, tool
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
    r"(?P<query>(?:what (?:does|do) .+ (?:do|does)(?: exactly)?|compare .+|what(?:'s| is| are) the differences? between .+|"
    r"(?:tell me about|describe) .+ and .+|how (?:can|do) i (?:start|run|launch) .+|how do you know|"
    r"what about .+|what was (?:the )?.+ result|where (?:is|are) .+|(?:tell me about|describe) (?:it|them|both|the .+ one)))",
    r"(?P<query>(?:who|which|where|is|are|has|have|does|do|why|how|so|technically|and|what)\b.*"
    r"\b(?:read ?me|documentation|docs|depend on|dependencies|dependency|library|libraries|standalone|sdk|compiled|source|demo|"
    r"entry point|other one|first one|second one|former|latter|evidence|confidence)\b.*)",
], dictated=("query",))
def project_facts(query: str, *, _session=None) -> str:
    """Compare named projects or answer a follow-up from indexed facts."""
    catalog = projects.known()
    if isinstance(catalog, projects.Catalog):
        answer = knowledge.answer(query, catalog, _session)
        if answer:
            return answer
    raise ToolError("I don't have enough project information to answer that.")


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
        knowledge.remember(_session, [p])
        text = f"I found {p.name} in {p.path.parent.name}."
        if not isinstance(catalog, projects.Catalog) or p.path not in catalog.records:
            return text
        return knowledge.describe(catalog, [p])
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
                r"(?:which|what) (?:of my |of the |my )?projects? (?:use |are using |handle |have |are |did I )?(?P<query>.+)",
                r"find (?:the )?(?P<query>.+ (?:connected|related) to .+)"],
      dictated=("query",))
def find_projects(query: str, *, _session=None) -> str:
    """Search local names and project metadata without opening anything."""
    catalog = projects.known()
    if not isinstance(catalog, projects.Catalog):
        return "The project index is unavailable."
    if notice := projects.index_notice():
        return notice
    if re.search(r"\b(?:abandoned|inactive|unused)\b", query, re.I):
        return "I can report recent activity, but a lack of activity doesn't prove a project is abandoned."
    focus = None
    if _session and re.search(r"\b(?:connected|related) to (?:this|that|it|the current)\b", query, re.I):
        focus = _session.discussed or _session.focus
    recent = _session.recent_paths() if _session else set()
    matches = catalog.suggest(query, focus, recent=recent)
    if not matches:
        return "I couldn't find a matching project."
    knowledge.remember(_session, matches[:SPOKEN], search=True)
    names = [p.name for p in projects.distinguish(matches)[:SPOKEN]]
    return f"I found {len(matches)}. " + ", ".join(names) + "."
