"""Per-assistant conversation state and optional local project memory."""
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from . import projects
from .projects import Project

if TYPE_CHECKING:
    from .intent import Intent
    from .tools import Question


def key(words: str) -> str:
    return " ".join(re.findall(r"\w+", words.casefold()))


CURRENT = {"it", "that", "this", "there", "same", "current", "that one", "this one",
           "same one", "that project", "this project", "current project", "same project"}
OTHER = {"other", "other one", "other agent", "other project", "other terminal"}
PREVIOUS = {"previous", "previous one", "previous project", "last project", "last time"}
YESTERDAY = {"yesterday", "yesterday s", "yesterday s project", "project from yesterday", "project i used yesterday"}


class Conversation:
    """Keep the interaction separate from the model's bounded chat history.

    Successful opens, confirmed project selections and user-approved nicknames go to disk.
    Project paths from storage are identifiers, never authority to open a folder.
    """
    def __init__(self, database: Path | None = None):
        self.pending: tuple[Question, float] | None = None
        self.turn = 0
        self.unsure: tuple[Question, int] | None = None  # a question whose yes sounded cut off, and how often
        self.actions: list[tuple[float, str, str]] = []  # what Cipher did since it started: when, which tool, result
        self.cancel = None
        self.foreground = None
        self.misses = 0
        self.file_set = None
        self.intent: Intent | None = None
        self.focus: Project | None = None
        self.previous: Project | None = None
        self.current_words = ""
        self.last_topic = ""
        self.discussed: Project | None = None
        self.subjects: tuple[Path, ...] = ()
        self.comparison: tuple[Path, ...] = ()
        self.mentions: list[tuple[Project, int]] = []
        self.search_results: tuple[Path, ...] = ()
        self.selection: tuple[str, Path] | None = None
        self.db = None
        try:
            if database:
                database.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(database or ":memory:", timeout=0.5)
            with self.db:
                self.db.execute("CREATE TABLE IF NOT EXISTS aliases (name TEXT PRIMARY KEY, path TEXT)")
                self.db.execute("CREATE TABLE IF NOT EXISTS recent (day TEXT, path TEXT, PRIMARY KEY(day,path))")
                self.db.execute("""CREATE TABLE IF NOT EXISTS selections (
                    family TEXT, path TEXT, uses INTEGER, PRIMARY KEY(family,path))""")
                self.db.execute("DELETE FROM recent WHERE day < ?", ((date.today() - timedelta(days=30)).isoformat(),))
        except (OSError, sqlite3.Error):
            self.db = None
            print("[memory] Local project memory is unavailable.")

    def preferences(self, family: str, candidates: list[Project]) -> list[Project]:
        """Repeated confirmed choices affect ordering only. Never drop an alternative."""
        if not self.db:
            return candidates
        try:
            counts = {Path(path): uses for path, uses in self.db.execute(
                "SELECT path,uses FROM selections WHERE family=? AND uses>=2", (family,))}
        except sqlite3.Error:
            return candidates
        return sorted(candidates, key=lambda p: -counts.get(p.path, 0))

    def foreground_job(self, terminal):
        """A deictic reference is valid only for the same recently observed job."""
        self.foreground = (terminal, terminal.snapshot(), self.turn)

    def recent_job(self, live):
        if not self.foreground:
            return None
        terminal, snapshot, turn = self.foreground
        active = [t for t in live if t.server or t.agent]
        if (self.turn == turn + 1 and active == [terminal] and terminal.snapshot() == snapshot
                and terminal.project.path in self.subjects):
            return terminal
        return None

    def mention(self, items):
        """Bound references to observed project IDs in this conversation only."""
        paths = {item.path for item in items}
        older = [(item, turn) for item, turn in self.mentions
                 if item.path not in paths and self.turn - turn <= 8]
        self.mentions = ([(item, self.turn) for item in items] + older)[:4]

    def used(self, project: Project, *, confirmed: bool = False) -> None:
        self.mention([project])
        if self.file_set and self.file_set.project.path != project.path:
            self.file_set = None
        self.discussed = project
        self.subjects, self.comparison = (project.path,), ()
        if not self.focus or self.focus.path != project.path:
            self.previous, self.focus = self.focus, project
        if self.db:
            try:
                with self.db:
                    self.db.execute("INSERT OR REPLACE INTO recent VALUES (?,?)",
                                    (date.today().isoformat(), str(project.path)))
                    if confirmed and self.selection and self.selection[1] == project.path:
                        self.db.execute("""INSERT INTO selections VALUES (?,?,1)
                            ON CONFLICT(family,path) DO UPDATE SET uses=uses+1""",
                            (self.selection[0], str(project.path)))
            except sqlite3.Error:
                print("[memory] Could not save recent project.")

    def recent_paths(self):
        if self.db:
            try:
                return {Path(row[0]) for row in self.db.execute("SELECT DISTINCT path FROM recent")}
            except sqlite3.Error:
                pass
        return set()

    def nickname(self, name: str, project: Project | None) -> str:
        if not self.db:
            return "Project memory is unavailable."
        try:
            with self.db:
                if project is None:
                    self.db.execute("DELETE FROM aliases WHERE name=?", (key(name),))
                    return f"I forgot the nickname {name}."
                self.db.execute("INSERT OR REPLACE INTO aliases VALUES (?,?)", (key(name), str(project.path)))
                return f"I'll remember {name} for {project.name}."
        except sqlite3.Error:
            return "I couldn't save that change."

    def resolve(self, spoken: str, active: list[Project] | None = None) -> list[Project] | None:
        """None means ordinary name search. An empty list means a missing reference."""
        ref = key(spoken).removeprefix("the ")
        if ref in OTHER:
            if active is None or not self.focus:
                return []
            return list({p.path: p for p in active if p.path != self.focus.path}.values())
        if ref in CURRENT:
            paths = [self.focus.path] if self.focus else []
        elif ref in PREVIOUS and self.previous:
            paths = [self.previous.path]
        elif self.db:
            try:
                if ref in YESTERDAY:
                    day = (date.today() - timedelta(days=1)).isoformat()
                    rows = self.db.execute("SELECT path FROM recent WHERE day=? ORDER BY rowid DESC", (day,))
                elif ref in PREVIOUS:
                    rows = self.db.execute("SELECT path FROM recent ORDER BY rowid DESC LIMIT 1")
                else:
                    rows = self.db.execute("SELECT path FROM aliases WHERE name=?", (ref,))
                paths = [Path(row[0]) for row in rows]
            except sqlite3.Error:
                return []
            if not paths and ref not in PREVIOUS | YESTERDAY:
                return None
        else:
            return [] if ref in PREVIOUS | YESTERDAY else None
        inventory = active if active is not None else projects.known()
        indexed = isinstance(inventory, projects.Catalog)
        available = inventory.labels if indexed else {p.path: p for p in projects.distinguish(inventory)}
        if ref not in CURRENT | PREVIOUS | YESTERDAY:
            # A newly created repository or configured nickname takes precedence over a learned alias.
            if (bool(inventory.exact.get(projects._sound(ref))) if indexed else
                    any(projects._sound(p.name) == projects._sound(ref) for p in inventory)):
                return None
        available = {path: available[path] for path in paths if path in available}
        for p in (self.focus, self.previous):
            if p and p.path in available:
                available[p.path] = p
        return [available[path] for path in paths if path in available]
