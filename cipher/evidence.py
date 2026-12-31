"""Local, read-only facts. Arguments come from a closed vocabulary, never the transcript."""

import re
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from threading import Event

from . import discovery, projects, servers, workspace

# Count files, not LOC or bytes. Each suffix has a single owner. Exclude markup,
# shell scripts and data. Count tests and declarations under the same rules.
LANGUAGES = {
    "Python": ("py", "pyi", "pyw"),
    "JavaScript": ("js", "jsx", "cjs", "mjs"),
    "TypeScript": ("ts", "tsx", "mts", "cts"),
    "Java": ("java",),
    "C#": ("cs",),
    "Go": ("go",),
    "Rust": ("rs",),
    "Swift": ("swift",),
    "Kotlin": ("kt", "kts"),
    "Ruby": ("rb",),
    "PHP": ("php",),
    "Dart": ("dart",),
    "Scala": ("scala",),
    "C": ("c",),
    "C++": ("cc", "cpp", "cxx", "hpp"),
    "F#": ("fs", "fsx"),
    "Visual Basic": ("vb",),
    "Lua": ("lua",),
    "Elixir": ("ex", "exs"),
    "Vue": ("vue",),
    "Svelte": ("svelte",),
    "R": ("r",),
    "Zig": ("zig",),
}
CONFLICTS = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}


@dataclass(frozen=True)
class Changes:
    staged: int
    unstaged: int
    untracked: int
    conflicts: int

    @classmethod
    def parse(cls, status):
        counts = Counter()
        for row in status.split("\0"):
            if not row:
                continue
            if (
                len(row) < 4
                or row[2] != " "
                or not re.fullmatch(r"\?\?|[ MADTURC]{2}", row[:2])
            ):
                raise workspace.Unavailable("I couldn't verify the Git status.")
            if row[:2] in CONFLICTS:
                counts["conflicts"] += 1
            elif row.startswith("??"):
                counts["untracked"] += 1
            else:
                counts["staged"] += row[0] != " "
                counts["unstaged"] += row[1] != " "
        return cls(
            *(counts[k] for k in ("staged", "unstaged", "untracked", "conflicts"))
        )

    def describe(self):
        fields = [
            (self.staged, "staged"),
            (self.unstaged, "unstaged"),
            (self.untracked, "untracked"),
            (self.conflicts, "in conflict"),
        ]
        parts = [f"{n} {kind}" for n, kind in fields if n]
        if not parts:
            return "The Git working tree is clean."
        return "Git reports " + ", ".join(parts) + "."


def latest(project):
    # Directory scope also matters for a package in a monorepo. Never report the
    # repository author's identity as proof of who was at the keyboard.
    raw = workspace.git(
        project.path,
        "log",
        "-1",
        "--no-show-signature",
        "--format=%h%x00%cs%x00%s",
        "--",
        ".",
    )
    if not raw:
        return "I found no commit for this folder."
    parts = raw.split("\0", 2)
    if (
        len(parts) != 3
        or not re.fullmatch("[a-f0-9]{4,64}", parts[0])
        or not re.fullmatch(r"\d{4}-\d\d-\d\d", parts[1])
    ):
        raise workspace.Unavailable("I couldn't verify the latest commit.")
    sha, day, subject = parts
    # The title is untrusted data. Keep it out of chat history and strip controls.
    title = " ".join("".join(c if c.isprintable() else " " for c in subject).split())[
        :120
    ]
    if re.search(
        r"(?i)password|credential|token|secret|api.?key|https?://|\S{32,}", subject
    ):
        title = ""
    return f"The latest commit for this folder was {sha} on {day}" + (
        f", titled “{title}”." if title else "."
    )


def prerequisites(root, recipe):
    """Static facts only. Never import the application, load .env or run package scripts."""
    if not recipe.label.startswith("npm run "):
        return "I verified the launcher only. Dependencies and runtime settings are unchecked."
    package = discovery.json_object(root / "package.json", 256 << 10)
    deps = set()
    for group in ("dependencies", "devDependencies"):
        values = package.get(group, {})
        if isinstance(values, dict):
            deps.update(
                name
                for name in values
                if re.fullmatch(
                    r"(?:@[a-zA-Z0-9_-][\w.-]*/)?[a-zA-Z0-9_-][\w.-]*", name
                )
            )
    if not deps or len(deps) > 500:
        return "The npm launcher exists. I couldn't verify the dependency set or runtime settings."
    # Dependencies may be hoisted. Absence here is a potential blocker, never a diagnosis.
    base = root / "node_modules"
    installed = discovery.plain(base, True)

    def present(dep):
        path = base
        for part in dep.split("/"):
            path /= part
            if not discovery.plain(path, True):
                return False
        return discovery.plain(path / "package.json", False)

    missing = sum(not installed or not present(dep) for dep in deps)
    if missing:
        return (
            f"I couldn't verify {missing} of {len(deps)} declared packages locally. "
            "They may be missing or installed in a parent workspace."
        )
    return (
        f"I found all {len(deps)} declared package folders. "
        "Versions, environment settings, ports and external services are unchecked."
    )


@dataclass
class Evidence:
    """A per-question memo. Multiple projections share reads, never across turns."""

    project: projects.Project
    cancel: Event | None

    def check(self):
        if self.cancel and self.cancel.is_set():
            raise workspace.Unavailable("Interrupted.")
        if not projects.available(self.project.path):
            raise workspace.Unavailable("That project is no longer available.")

    @cached_property
    def files(self):
        self.check()
        return workspace.enumerate_files(self.project)

    @cached_property
    def languages(self):
        return Counter(
            {
                name: sum(self.files.counts[ext] for ext in extensions)
                for name, extensions in LANGUAGES.items()
            }
        )

    @cached_property
    def status(self):
        self.check()
        raw = workspace.git(
            self.project.path,
            "status",
            "--porcelain=v1",
            "-z",
            "--no-renames",
            "--untracked-files=all",
            "--ignore-submodules=all",
            "--",
            ".",
        )
        return Changes.parse(raw)

    def activity(self):
        report = self.status.describe()
        self.check()
        try:
            return latest(self.project) + " " + report
        except workspace.Unavailable:
            return "I couldn't verify a commit for this folder. " + report

    def launch(self, check):
        self.check()
        recipe = servers.recipe_for(self.project.path)
        if not recipe:
            return "I couldn't verify a supported development command."
        command = (
            "python manage.py runserver --noreload"
            if recipe.label == "Django runserver"
            else recipe.label
        )
        answer = f"The development command is {command}."
        if check:
            self.check()
            answer += " " + prerequisites(self.project.path, recipe)
        return answer + " I didn't start it."
