"""Only the user can create or remove spoken aliases."""
from .. import projects
from ..conversation import CURRENT, OTHER, PREVIOUS, YESTERDAY, key
from . import Confirm, tool


@tool(patterns=[r"(?:remember|save) (?:this|that|the current) project as (?P<alias>.+)",
                r"call (?:this|that) project (?P<alias>.+)"], dictated=("alias",))
def remember_project(alias: str, *, _session=None) -> str | Confirm:
    """Remember a spoken name for the last project used."""
    if not _session or not _session.focus:
        return "Open a project first so I know which one you mean."
    project = _session.focus
    name = key(alias).removeprefix("the ")
    if not name or len(name) > 64 or name in CURRENT | OTHER | PREVIOUS | YESTERDAY | {"all"}:
        return "Please choose a more specific nickname."
    if any(projects._sound(name) == projects._sound(p.name) and p.path != project.path
           for p in projects.known()):
        return "That name already belongs to another project."
    return Confirm(f"Use {name} for {project.name} from now on?", lambda: _session.nickname(name, project))


@tool(patterns=[r"forget (?:the )?(?:project )?nickname (?P<alias>.+)"], dictated=("alias",))
def forget_project(alias: str, *, _session=None) -> str | Confirm:
    """Forget a saved nickname without changing the project."""
    if not _session:
        return "Project memory is unavailable."
    name = key(alias).removeprefix("the ")
    return Confirm(f"Forget the nickname {name}?", lambda: _session.nickname(name, None))
