"""Shared by the tools that work in a project. Not a tool itself."""
from .. import projects
from ..projects import Project
from . import ToolError


def one_project(said: str) -> Project | str:
    """The project meant, or the question to ask."""
    found = projects.find(said)
    if not found:
        raise ToolError(f"I don't know a project called {said}.")
    return found[0] if len(found) == 1 else projects.which(found)
