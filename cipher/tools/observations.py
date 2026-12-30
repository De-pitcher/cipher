"""Read-only operations on project snapshots. Never expose raw command output."""
import re
from pathlib import Path

from .. import knowledge, projects, workspace
from ..conversation import CURRENT, key
from . import Ask, tool
from ._which import in_project

PROJECT = r"(?: (?:in|of|for|under|from) (?:the |my )?(?:project )?(?P<project>.+?)(?: project| folder| repo)?)?"


def _observe(project, session, use):
    def run(p):
        if not projects.available(p.path):
            return "That project is no longer available."
        try:
            result = use(p)
        except workspace.Unavailable as error:
            return str(error)
        knowledge.remember(session, [p])
        return result

    if not project or key(project) in CURRENT:
        if session and len(session.subjects) > 1:
            return Ask("Which project do you mean?", lambda name: _observe(name, session, use), slot="project")
        if session and (session.discussed or session.focus):
            return run(session.discussed or session.focus)
        known = projects.known()
        if isinstance(known, projects.Catalog) and Path.cwd() in known.labels:
            return run(known.labels[Path.cwd()])
        project = ""
    return in_project(project, run, session=session)


@tool(patterns=[
    r"(?:(?:i want to know|tell me|show me) )?(?:how many|count(?: the)?|number of)(?: the)? (?:(?P<extension>[\w]+|dot [\w]+|c sharp) )?"
    r"files?(?: are there| are| do i have)?" + PROJECT,
    r"(?:how many of (?:those|these|them) (?:are|end in)|of (?:those|these|them) how many (?:are|end in)) "
    r"(?P<extension>(?:dot )?\w+|c sharp)(?: files)?",
])
def file_count(project: str = "", extension: str = "", *, _session=None) -> str:
    """Count files in an indexed project, or filter the previous file count.

    Args:
        project: Project name or it
        extension: Optional programming language or file suffix
    """
    def report(files):
        selected = files.filter(extension)
        if _session:
            _session.file_set = selected
        count = selected.counts.total()
        detail = f" {extension}" if extension else ""
        noun = "file" if count == 1 else "files"
        return f"{files.project.name} has {count}{detail} {noun} in that set." if extension else (
            f"I counted {count} files in {files.project.name}, including {files.scope}.")

    if not project and extension and _session:
        previous = _session.file_set
        if re.search(r"\b(?:those|these|them|end in|how many are)\b", _session.current_words):
            if (not previous or _session.subjects != (previous.project.path,)
                    or not projects.available(previous.project.path)):
                return "That file selection is no longer current. Please name the project."
            try:
                return report(previous)
            except workspace.Unavailable as error:
                return str(error)
    if _session:
        _session.file_set = None
    return _observe(project, _session, lambda p: report(workspace.enumerate_files(p)))


@tool(patterns=[
    r"(?:who owns|what(?:'s| is)(?: the)? owner of) (?:the )?(?:github )?(?P<kind>origin)(?: remote)?" + PROJECT,
    r"(?:what(?:'s| is)|show|tell me)(?: me)? (?:my |the )?(?P<kind>github origin username|git (?:author|user ?name)|"
    r"github (?:cli )?(?:username|account|login))(?: on this (?:machine|computer))?" + PROJECT,
    r"(?:who|which account|what account) am i (?:signed|logged) in (?:to|on|as (?:on|in)) (?:the )?"
    r"(?P<kind>github cli|github|gh)(?: as)?",
])
def git_identity(kind: str, project: str = "", *, _session=None) -> str:
    """Distinguish a repository's origin owner, Git author, or authenticated GitHub CLI account.

    Args:
        kind: owner, author, account or clarify
        project: Optional project name
    """
    kind = key(kind)
    if re.search(r"\b(?:no|not|never|don t|cancel|neither|none)\b", kind):
        return "Okay, I won't check that."
    if kind in {"github origin username", "github username", "clarify"} and not project:
        def choose(words):
            return git_identity(words, project, _session=_session)
        return Ask("Do you mean the repository owner, your GitHub CLI login, or your Git author name?",
                   choose, slot="identity")
    if re.search(r"\b(?:owner|origin|remote)\b", kind):
        return _observe(project, _session, lambda p: workspace.identity("owner", p))
    if re.search(r"\b(?:author|git)\b", kind):
        return _observe(project, _session, lambda p: workspace.identity("author", p))
    if kind in {"account", "gh", "github", "github cli"} or re.search(r"\b(?:login|account|cli)\b", kind):
        try:
            return workspace.identity("account")
        except workspace.Unavailable as error:
            return str(error)
    return "I couldn't identify which Git identity you meant."
