"""Read-only file sets and Git observations. Raw remote URLs stay inside this module."""
import os
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import discovery
from .config import CONFIG
from .projects import Project

EXTENSIONS = {"python": ("py", "pyi"), "typescript": ("ts", "tsx"), "javascript": ("js", "jsx", "mjs", "cjs"),
              "c sharp": ("cs",), "markdown": ("md", "markdown"), "rust": ("rs",), "golang": ("go",)}
LIMIT = 100_000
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


class Unavailable(Exception):
    """Only sanitized, user-facing messages may escape the observation boundary."""


def executable(name):
    # Do not let Windows implicitly resolve a repository-local executable.
    for folder in os.get_exec_path():
        if folder and os.path.isabs(folder):
            match = shutil.which(name + (".exe" if os.name == "nt" else ""), path=folder)
            if match and Path(match).parent == Path(folder):
                return str(Path(match).absolute())
    raise Unavailable(f"I couldn't find {name} on the search path.")


def _read(program, args, cwd, empty=None):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1",
               GH_NO_UPDATE_NOTIFIER="1")
    try:
        result = subprocess.run([executable(program), *args], cwd=cwd, env=env, timeout=6,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        raise Unavailable(f"I couldn't finish checking {program}.") from None
    if empty is not None and result.returncode == empty:
        return ""
    if result.returncode:
        raise Unavailable(f"I couldn't verify that with {program}.")
    return result.stdout.decode("utf-8", errors="replace").strip("\r\n")


def git(folder, *args):
    return _read("git", ["-c", "core.fsmonitor=false", "-c", "core.quotePath=false", *args], folder)


def grep(folder, text):
    """Lines containing a literal text, as "file:line:content". Ignored and binary files are left out."""
    return _read("git", ["-c", "core.fsmonitor=false", "-c", "core.quotePath=false", "grep", "-I", "-n", "-i", "-F",
                         "--untracked", "--no-color", "--max-count=3", "-e", text, "--", ".",
                         *(f":(exclude,icase)*{end}" for end in (".json", ".jsonl", ".lock", ".svg", ".map", ".html", ".csv"))],
                 folder, empty=1).splitlines()


def _disk_files(root):
    pending = [root]
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as entries:
            for entry in entries:
                path = Path(entry.path)
                if discovery.excluded(path, CONFIG["projects"]):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if (not entry.name.startswith(".") and entry.name.lower() not in discovery.SKIP
                            and discovery.plain(path, True)):
                        pending.append(path)
                elif discovery.plain(path, False):
                    yield path


def _git_files(root):
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--deduplicate", "--", ".")
    checked = {root: True}
    for name in listed.split("\0"):
        if not name:
            continue
        path = root / name
        if ".." in path.parts or not path.is_relative_to(root):
            continue
        parent = root
        for part in path.relative_to(root).parts[:-1]:
            parent /= part
            if parent not in checked:
                checked[parent] = discovery.plain(parent, True) and not discovery.excluded(parent, CONFIG["projects"])
            if not checked[parent]:
                break
        else:
            if discovery.plain(path, False) and not discovery.excluded(path, CONFIG["projects"]):
                yield path


@dataclass(frozen=True)
class FileSet:
    project: Project
    counts: Counter
    scope: str

    def filter(self, extension):
        value = extension.casefold().removeprefix("dot ").lstrip(".")
        if not value:
            return self
        if value not in EXTENSIONS and not re.fullmatch("[a-z0-9]{1,12}", value):
            raise Unavailable("Please give me a file extension or a programming language.")
        keys = EXTENSIONS.get(value, (value,))
        return FileSet(self.project, Counter({k: self.counts[k] for k in keys}), self.scope)


@dataclass(frozen=True)
class FileResult:
    """Keep the source for a different filter and the selection for a subset."""
    source: FileSet
    selected: FileSet
    extension: str
    turn: int

    @property
    def project(self):
        return self.source.project

    def continuation(self, words):
        """Resolve one facet. Every other word must belong to the count request."""
        tokens = words.casefold().split()
        if not tokens or len(tokens) > 20:
            return None
        links = {"and", "also", "what", "how", "about", "the", "those", "these", "ones",
                 "there", "of", "them", "many", "are", "is", "files", "file", "just", "only",
                 "please", "that", "within", "from", "out", "same", "for", "dot", "figure",
                 "break", "could", "you", "give", "me", "number"}
        # Never silently consume an explicit new project, task, or second filter.
        if not re.fullmatch(r"[\w\s]+", words):
            return None
        found = []
        for i, token in enumerate(tokens):
            pair = " ".join(tokens[i:i+2])
            if " " in pair and pair in EXTENSIONS:
                found.append((i, i+2))
            elif token in EXTENSIONS or token not in links and token in self.source.counts:
                found.append((i, i+1))
        if len(found) != 1:
            return None
        start, end = found[0]
        rest = set(tokens[:start]+tokens[end:])
        if rest - links or rest and not rest.intersection({
                "and", "about", "many", "only", "just", "those", "these", "within", "ones",
                "figure", "number", "break", "them", "also", "dot"}):
            return None
        return " ".join(words.split()[start:end])


def enumerate_files(project):
    root = project.path
    # A nested package may belong to an enclosing Git repository.
    versioned = any(discovery.plain(p / ".git", True) or discovery.plain(p / ".git", False)
                    for p in (root, *root.parents))
    scope = "tracked and non-ignored untracked files" if versioned else "files outside hidden and build directories"
    files = _git_files(root) if versioned else _disk_files(root)
    counts = Counter()
    try:
        for number, path in enumerate(files, 1):
            if number > LIMIT:
                raise Unavailable("That project exceeds my file count limit. Please choose a smaller folder.")
            counts[path.suffix.lower().lstrip(".")] += 1
    except OSError:
        raise Unavailable("I couldn't read every folder, so I don't have a reliable count.") from None
    return FileSet(project, counts, scope)


def _github_ssh_host(host):
    """Read simple host aliases locally. Never invoke SSH or evaluate Match exec."""
    host = host.casefold()
    allowed = {"github.com", "ssh.github.com"}
    if host in allowed:
        return True
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", host):
        return False
    config = discovery.read(Path.home() / ".ssh" / "config", 65537)
    if len(config) > 65536:
        return False
    selected = False
    for line in config.splitlines():
        line = line.partition("#")[0].strip().casefold()
        parts = re.split(r"\s*=\s*|\s+", line, maxsplit=1)
        if len(parts) != 2:
            continue
        key, value = parts
        if key in {"include", "match"}:
            return False  # Effective settings depend on other files or conditions.
        if key == "host":
            names = value.split()
            selected = host in names and not any(n.startswith("!") for n in names)
        elif key == "hostname" and selected:
            return value.strip('"') in allowed
    return False


def github_owner(remote):
    """Accept only known GitHub fetch URL shapes. Discard userinfo, query and fragment."""
    match = re.fullmatch(r"git@([a-z0-9._-]+):([^/]+)/[^/\s]+", remote, re.I)
    if match:
        if not _github_ssh_host(match[1]):
            return None
        owner = match[2]
    else:
        try:
            url = urlsplit(remote)
            if url.scheme == "ssh":
                if not _github_ssh_host(url.hostname or ""):
                    return None
            elif url.hostname != "github.com" or url.scheme not in {"https", "git"}:
                return None
            owner, _ = url.path.strip("/").split("/")
        except ValueError:
            return None
    return owner if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}", owner) else None


def identity(kind, project=None):
    if kind == "account":
        account = _read("gh", ["auth", "status", "--active", "--hostname", "github.com",
            "--json", "hosts", "--jq", '.hosts["github.com"][] | select(.active and .state=="success") | .login'], None)
        if re.fullmatch(r"[\w-]{1,39}", account):
            return f"The active GitHub CLI login on github.com is {account}."
        return "I couldn't verify an active GitHub CLI login."
    if kind == "owner":
        owner = github_owner(git(project.path, "remote", "get-url", "origin"))
        if owner:
            return f"The GitHub origin for {project.name} belongs to {owner}. That may be an organization."
        return "I couldn't verify a GitHub owner for that origin."
    if kind == "author":
        name = git(project.path, "var", "GIT_AUTHOR_IDENT").partition(" <")[0]
        if name and re.fullmatch(r"[\w .'-]{1,80}", name):
            return f"The Git author configured for {project.name} is {name}."
        return "I couldn't verify a Git author name."
    raise Unavailable("Which Git identity do you mean?")
