"""Which projects a cloud model may see. Decided from the projects themselves, so there is no list to keep.

A project stays on this computer when its own rules say that its code must not be exposed.
The rule usually covers a family of repositories, so it also covers repositories with the
same owner, and those carrying the family's name. Anything that can't be checked stays here.
"""

import re
import threading
import time
from pathlib import Path

from . import projects
from .config import CONFIG

RULES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursorrules", ".github/copilot-instructions.md")
RESTRICTED = re.compile(
    r"(?:do not|don['’]t|never|must not|may not)\W+(?:\w+\W+){0,3}?(?:expose|share|send|upload|leak|disclose)\W+"
    r"(?:\w+\W+){0,5}?(?:codebase|source code|proprietary|this code|our code)\b", re.I)
URL = re.compile(r"^\s*url\s*=\s*(\S+)", re.M)
FRESH = 120  # seconds before the rules are read again
# Too ordinary to identify one project.
GENERIC = set("""admin agent android api app application apps assets auth backend backup bot build client code console content core
creation data demo desktop docs email enterprise example files flutter fork frontend game home item lib library log main management
mobile model native new node page platform portfolio project python react repo sample scripts server service services
shared simple site starter store studio system tech team temp template test tests tool tools tutorial user vendor voice web website
windows work com org git github gitlab group labs dev inc ltd software solutions the and for with""".split())

_lock = threading.Lock()
_result, _when, _seen = (frozenset(), {}), 0.0, None


def words(text):
    return re.findall(r"[a-z0-9]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).casefold())


def _root(path, spaces=()):
    """The repository a folder belongs to, or the folder itself. A workspace folder doesn't count."""
    for folder in (path, *list(path.parents)[:6]):
        if folder in spaces and folder != path:
            break
        if (folder / ".git").exists():
            return folder
    return path


def _owner(root):
    """The remote address and its owner, read without starting Git."""
    try:
        found = URL.search((root / ".git" / "config").read_text("utf-8", "replace"))
    except OSError:
        return "", ""
    if not found:
        return "", ""
    parts = [p for p in re.split(r"[/:]", re.sub(r"^\w+://(?:[^@/]*@)?|^[^@/]+@", "", found[1])) if p]
    return "/".join(parts).casefold(), (parts[-2].casefold() if len(parts) > 2 else "")


def _has_rule(folder):
    for name in RULES:
        file = folder / name
        try:
            if file.is_file() and RESTRICTED.search(file.read_text("utf-8", "replace")[:200_000]):
                return True
        except OSError:
            return True  # there are rules, but they can't be read
    return False


def _describes(folder):
    """What a project says about itself, to recognise a member of a family by more than its name."""
    text = ""
    for name in ("README.md", "readme.md", "package.json", "pubspec.yaml", "pyproject.toml", *RULES):
        try:
            with (folder / name).open(encoding="utf-8", errors="replace") as file:
                text += file.read(20_000)
        except OSError:
            pass
    return text.casefold()


def _survey(found):
    spaces = {Path(f).expanduser() for f in CONFIG["projects"].get("folders", ())}
    roots = {p.path: _root(p.path, spaces) for p in found}
    remotes = {root: _owner(root) for root in set(roots.values())}
    folders = {f for p in found for f in (p.path, roots[p.path])}
    ruled = {f for f in folders if _has_rule(f)}
    # A workspace folder is not a parent project. Its rules name the projects they cover.
    listed = {projects._sound(n) for n in CONFIG.get("cloud", {}).get("private", ())}
    ruled |= {p.path for p in found if projects._sound(p.name) in listed}

    owners = {remotes[f][1] for f in ruled if f in remotes} - {""}
    names = {w for f in ruled - spaces for w in words(f.name)}
    family = {w for o in owners for w in words(o)} & names - GENERIC
    private, about = set(), {}
    for p in found:
        root = roots[p.path]
        address, owner = remotes[root]
        identity = f"{p.path.name} {root.name} {p.name} {address}".casefold()
        if (p.path in ruled or root in ruled or owner in owners or any(w in identity for w in family)
                or family and any(w in about.setdefault(root, _describes(root)) for w in family)
                or any(f in p.path.parents for f in ruled - spaces)):
            private.add(p.path)
    # A package belongs to the project around it, for whatever reason that one is private.
    around = private - spaces
    private |= {p.path for p in found if not around.isdisjoint(p.path.parents)}
    return frozenset(private), family


def _current():
    """The last survey. New projects are checked at once, and known ones again in the background."""
    global _result, _when, _seen
    found = list(projects.known())
    paths = frozenset(p.path for p in found)
    with _lock:
        if paths != _seen:
            _result, _when, _seen = _survey(found), time.monotonic(), paths
        elif time.monotonic() - _when > FRESH:
            _when = time.monotonic()
            threading.Thread(target=_again, args=(found, paths), daemon=True).start()
        return paths, *_result


def _again(found, paths):
    global _result
    result = _survey(found)
    with _lock:
        if paths == _seen:
            _result = result


def allowed(project):
    """Whether a cloud model may see this project."""
    known, private, _ = _current()
    return project.path in known and project.path not in private


def private():
    """The projects that stay on this computer."""
    _, hidden, _ = _current()
    return [p for p in projects.known() if p.path in hidden]


def mentions_private(text):
    """Whether text contains a distinctive word from a private project's name."""
    _, hidden, family = _current()
    ours, theirs = set(), set(family)
    for p in projects.known():
        (theirs if p.path in hidden else ours).update(w for w in words(p.name) if len(w) > 2)
    said = " ".join(words(text))
    # People also use initials for a long name.
    theirs |= {"".join(w[0] for w in words(p.name)) for p in private() if len(words(p.name)) > 2}
    full = any(len(n.split()) > 1 and f" {n} " in f" {said} " for n in (" ".join(words(p.name)) for p in private()))
    return full or bool(set(said.split()) & (theirs - (ours - family) - GENERIC))


def names(limit=300):
    """The projects that may be sent, by name. Whole projects come before the packages inside them."""
    shared = sorted((p for p in projects.known() if allowed(p)), key=lambda p: len(p.path.parts))
    return list(dict.fromkeys(p.name for p in shared if not mentions_private(p.name)))[:limit]


_aliases: dict[Path, int] = {}
ALIAS = re.compile(r"private[-_ ]project[-_ ](\d+)", re.I)


def alias(project):
    """A stand-in for a private project's name, which only this computer can turn back."""
    return f"private-project-{_aliases.setdefault(project.path, len(_aliases) + 1)}"


def reveal(text):
    """Put the real names back before anything is spoken or looked up."""
    names = {number: path for path, number in _aliases.items()}
    labels = {p.path: p.name for p in projects.known()}
    return ALIAS.sub(lambda m: labels.get(names.get(int(m[1])), "a private project"), text)


def note():
    hidden = private()
    return f"{len(hidden)} of {len(list(projects.known()))} projects stay on this computer" if hidden else ""
