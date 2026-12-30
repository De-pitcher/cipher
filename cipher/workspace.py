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


def _read(program, args, cwd):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1",
               GH_NO_UPDATE_NOTIFIER="1")
    try:
        result = subprocess.run([executable(program), *args], cwd=cwd, env=env, timeout=6,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        raise Unavailable(f"I couldn't finish checking {program}.") from None
    if result.returncode:
        raise Unavailable(f"I couldn't verify that with {program}.")
    return result.stdout.decode("utf-8", errors="replace").strip("\r\n")


def git(folder, *args):
    return _read("git", ["-c", "core.fsmonitor=false", "-c", "core.quotePath=false", *args], folder)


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


def github_owner(remote):
    """Accept only known GitHub fetch URL shapes. Discard userinfo, query and fragment."""
    match = re.fullmatch(r"git@github\.com:([^/]+)/[^/\s]+", remote, re.I)
    if match:
        owner = match[1]
    else:
        try:
            url = urlsplit(remote)
            if url.hostname != "github.com" or url.scheme not in {"https", "ssh", "git"}:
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
