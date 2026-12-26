"""Finds the user's projects, and the one they mean when they say its name.

A project is a git repository inside one of the folders listed in the config, so new ones
need no setup. Nothing is cached: a search takes milliseconds, because it never looks
inside a repository.
"""
import os
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from .config import CONFIG

DEPTH = 3  # levels below a listed folder; enough for src/github.com/owner/repo
SKIP = {"node_modules", "venv", "__pycache__", "site-packages", "appdata"}
GOOD = 0.8     # how alike a misheard name must be, from 0 to 1
POSSIBLE = 0.65  # enough for a guess that the user gets to check
MARGIN = 0.08  # projects this close to the best one are too close to call
WORD_BREAK = re.compile(r"[\W_]+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


@dataclass(frozen=True)
class Project:
    name: str  # spoken, such as "Acme POS backend"
    path: Path


def _words(text: str) -> list[str]:
    return [w for w in WORD_BREAK.split(text) if w]


def _sound(name: str) -> str:
    """Equal for names that nobody can tell apart by ear."""
    return "".join(_words(name)).lower()


def _spoken(folder: str) -> str:
    # Speech engines may spell out capitals, which is right for "POS" but not "ENTERPRISE".
    return " ".join(w.lower() if w.isupper() and len(w) > 4 else w for w in _words(folder)) or folder


def _repositories(folder: str, depth: int = DEPTH, top: bool = True):
    try:
        with os.scandir(folder) as entries:
            entries = {e.name.lower(): e for e in entries}
        git = entries.get(".git")
        if git and git.is_dir():
            yield Path(folder)
        if (git and not top) or depth == 0:
            return  # a .git file marks a temporary worktree or a submodule
        inside = [e.path for name, e in entries.items()
                  if name[0] not in ".$" and name not in SKIP and e.is_dir(follow_symlinks=False)]
    except OSError:
        return  # missing, or not ours to read
    for path in inside:
        yield from _repositories(path, depth - 1, top=False)


def _nicknames(folders: list[Path]) -> list[Project]:
    found = []
    for nickname, target in CONFIG["projects"]["nicknames"].items():
        places = [folder / Path(target).expanduser() for folder in folders or [Path.home()]]
        path = next((p for p in places if p.is_dir()), None)
        if path:
            found.append(Project(nickname, path))
    return found


def known() -> list[Project]:
    """Every project, nicknames first. One with a nickname is listed under both names, and
    a nickname hides any other project that sounds the same."""
    folders = [Path(f).expanduser() for f in CONFIG["projects"]["folders"]]
    paths = list(dict.fromkeys(p for f in folders for p in _repositories(str(f))))
    count = Counter(p.name.lower() for p in paths)
    nicknamed = _nicknames(folders)
    taken = {_sound(p.name) for p in nicknamed}
    named = [Project(_spoken(p.name if count[p.name.lower()] == 1 else f"{p.parent.name} {p.name}"), p)
             for p in paths]
    return nicknamed + [p for p in named if _sound(p.name) not in taken]


def recent() -> list[Project]:
    """Each project once, the most recently used first."""
    def changed(project: Project) -> float:
        try:
            return (project.path / ".git").stat().st_mtime  # git touches it on most commands
        except OSError:
            return 0
    return sorted(_unique(known()), key=changed, reverse=True)


def find(said: str) -> list[Project]:
    """The projects a spoken name may mean: one if it is clear, several if the user has to
    choose, none if nothing fits."""
    words = [w.lower() for w in _words(said)]
    if not words:
        return []
    projects = [(p, [w.lower() for w in _words(p.name)]) for p in known()]
    exact = [p for p, name in projects if "".join(name) == "".join(words)]
    if exact:
        return _unique(exact)
    partial = [p for p, name in projects if set(words) <= set(name)]
    if partial:
        return _unique(partial)
    return _alike(words, projects, GOOD)


def closest(said: str) -> Project | None:
    """A guess for a name that find() doesn't know. Ask the user before acting on it."""
    projects = [(p, [w.lower() for w in _words(p.name)]) for p in known()]
    alike = _alike([w.lower() for w in _words(said)], projects, POSSIBLE)
    return alike[0] if len(alike) == 1 else None


def _alike(words: list[str], projects: list[tuple[Project, list[str]]], enough: float) -> list[Project]:
    scores = [(_likeness(words, name), p) for p, name in projects] if words else []
    best = max((score for score, _ in scores), default=0)
    return _unique([p for score, p in scores if score >= best - MARGIN]) if best >= enough else []


def _likeness(said: list[str], name: list[str]) -> float:
    """Whole against whole for "back end" and "backend", or word by word for part of a name."""
    def ratio(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio()
    return max(ratio("".join(said), "".join(name)),
               sum(max(ratio(s, n) for n in name) for s in said) / len(said))


def _unique(projects: list[Project]) -> list[Project]:
    return list({p.path: p for p in reversed(projects)}.values())[::-1]


def which(projects: list[Project]) -> str:
    """The question to ask when a name fits several projects."""
    names = list({_sound(p.name): p.name for p in projects}.values())
    if len(names) == 1:
        return f"{len(projects)} projects sound like {names[0]}. Give one a nickname in your config file."
    if len(names) > 3:
        return f"{len(names)} projects fit that, such as {', '.join(names[:2])} and {names[2]}. Which one?"
    return f"Which one: {', '.join(names[:-1])} or {names[-1]}?"
