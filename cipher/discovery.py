"""Bounded workspace discovery. Only configured roots and opted-in local metadata are trusted."""
import fnmatch
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

SKIP = frozenset("node_modules venv __pycache__ site-packages appdata vendor dist build target "
                 "coverage out bin obj bower_components generated pods".split())
MARKERS = {
    "package.json", "pyproject.toml", "cargo.toml", "go.mod", "composer.json",
    "pubspec.yaml", "pom.xml", "docker-compose.yml", "docker-compose.yaml", "compose.yaml", "compose.yml",
    "build.gradle", "build.gradle.kts", "setup.py",
}
WORKSPACE_DIRS = {"packages", "apps", "services", "crates", "modules", "libs"}
PROFILE_FILES = {"precompiledapp.config", "main.py", "__main__.py", "app.py", "main.go", "main.dart",
                 "index.ts", "index.js", "server.js", "manage.py", "lib.rs", "main.rs", "makefile"}


def documentation(name):
    return bool(re.fullmatch(r"read[ _-]?me(?:[ _-]?first)?(?:\.(?:md|txt|rst))?", name)
                or name in {"roadmap.md", "changelog.md", "contributing.md"}
                or (name.endswith((".pdf", ".docx")) and any(w in name for w in ("guide", "manual", "protocol"))))


def plain(path: Path, directory: bool) -> bool:
    """Reject symlinks, junctions, device files and other reparse points."""
    try:
        info = path.lstat()
        return (not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                and (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode))
    except OSError:
        return False


def read(path: Path, limit: int = 65536) -> str:
    if not plain(path, False):
        return ""
    try:
        with path.open("rb") as f:
            return f.read(limit).decode("utf-8-sig", errors="replace")
    except OSError:
        return ""


def json_object(path: Path, limit: int = 65536) -> dict:
    try:
        value = json.loads(read(path, limit))
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _editor_paths(source: str):
    """Return individual workspace paths, never the entire parent of a recent project."""
    home = Path.home()
    roaming = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    if source == "vscode":
        for file in (roaming / "Code/User/workspaceStorage").glob("*/workspace.json"):
            doc = json_object(file)
            uri = doc.get("folder") or doc.get("workspace")
            if isinstance(uri, str) and uri.startswith("file:///"):
                raw = unquote(urlsplit(uri).path)
                path = Path(raw.lstrip("/") if os.name == "nt" else raw)
                if path.suffix == ".code-workspace":
                    for entry in json_object(path).get("folders", []) or []:
                        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                            yield path.parent / entry["path"]
                else:
                    yield path
    elif source == "jetbrains":
        for file in (roaming / "JetBrains").glob("*/options/recentProjects.xml"):
            content = read(file, 1 << 20)
            if not content or "<!DOCTYPE" in content:
                continue
            try:
                tree = ElementTree.fromstring(content)
            except ElementTree.ParseError:
                continue
            for node in tree.findall(".//option[@name='additionalInfo']/map/entry"):
                yield Path(node.get("key", "").replace("$USER_HOME$", str(home)))
    elif source == "claude":
        for file in (home / ".claude/projects").glob("*/sessions-index.json"):
            path = json_object(file, 1 << 20).get("originalPath")
            if isinstance(path, str):
                yield Path(path)
    elif source == "codex":
        state = json_object(home / ".codex/.codex-global-state.json", 4 << 20)
        for field in ("electron-saved-workspace-roots", "active-workspace-roots"):
            for path in state.get(field, []) or []:
                if isinstance(path, str):
                    yield Path(path)


def roots(settings: dict) -> dict[Path, str]:
    locations = {Path(f).expanduser().absolute(): "workspace" for f in settings["folders"]}
    for source in settings.get("sources", []):
        try:
            for path in _editor_paths(source):
                if path.is_absolute() and not str(path).startswith(("\\\\", "//")) and ".." not in path.parts:
                    locations.setdefault(path, source)
        except (ValueError, OSError, TypeError):
            continue
    return locations


def excluded(path: Path, settings: dict) -> bool:
    name = path.as_posix().casefold()
    return any(fnmatch.fnmatchcase(path.name.casefold(), pattern) or fnmatch.fnmatchcase(name, pattern)
               for p in settings.get("exclude", []) for pattern in [Path(p).expanduser().as_posix().casefold()])


def allowed(path: Path, root: Path, settings: dict) -> bool:
    """Recheck boundaries on cached records, including after a directory was replaced."""
    if not path.is_relative_to(root) or ".." in path.parts:
        return False
    if len(path.relative_to(root).parts) > int(settings.get("max_depth", 8)):
        return False
    return not any(excluded(parent, settings) for parent in [path, *path.parents])


def marker(name: str) -> bool:
    return name in MARKERS or name.endswith((".csproj", ".sln", ".fsproj"))


@dataclass(frozen=True)
class Location:
    path: Path
    root: Path
    source: str
    marker: str
    stamp: str
    changed: float
    files: dict[str, str]
    workspace: str = ""
    container: str = ""
    shared: tuple[str, ...] = ()
    structure: tuple[str, ...] = ()


def discover(settings: dict, locations: dict[Path, str], stopping=lambda: False):
    """Scan only workspace containers and project roots, never the full source tree."""
    depth = max(0, min(int(settings.get("max_depth", 8)), 64))
    seen = set()

    def visit(path: Path, root: Path, source: str, left: int, workspace: str = "", bundle=None):
        if stopping() or excluded(path, settings) or not plain(path, True):
            return
        files, subdirs, stamps, structure = {}, {}, [], []
        git = False
        try:
            changed = path.stat().st_mtime
            with os.scandir(path) as entries:
                for entry in entries:
                    name = entry.name.casefold()
                    if name == ".git":
                        if not plain(Path(entry.path), True):
                            return  # gitfile: submodule or temporary worktree
                        git = True
                        changed = entry.stat().st_mtime
                        continue
                    if name.startswith((".", "$")) or name in SKIP:
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        subdirs[name] = entry.name
                    elif marker(name) or name in {"tsconfig.json", "pnpm-workspace.yaml", "go.work"} or (
                            settings.get("metadata", True) and (documentation(name) or name in PROFILE_FILES
                            or name.endswith((".aspx", ".aspx.cs")))):
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode):
                            files[name] = entry.name
                            stamps.append((entry.name, info.st_size, info.st_mtime_ns))
                            changed = max(changed, info.st_mtime)
        except OSError:
            return
        primary = ".git" if git else next((files[n] for n in sorted(files) if marker(n)), "")
        if settings.get("metadata", True):
            structure = sorted(subdirs.keys() & {"src", "app_code", "tests", "docs", "examples", "pages", "lib", "app"})
            docs = tuple(sorted(actual for n, actual in files.items() if documentation(n)))[:16]
            if not primary:
                category = re.search(r"(?:^|[^a-z])(?:sdk|demos?|examples?|samples?)(?:$|[^a-z])", path.name, re.I)
                if docs or (category and path != root and not bundle):
                    bundle = (str(path), docs, tuple(sorted(stamps)))
        if primary and path not in seen:
            seen.add(path)
            if git:
                try:
                    info = (path / ".git/config").lstat()
                    stamps.append(("origin", info.st_size, info.st_mtime_ns))
                except OSError:
                    pass
            container, shared, parent_stamp = bundle or ("", (), ())
            stamp = repr((sorted(stamps), structure, container, parent_stamp))
            yield Location(path, root, source, primary, stamp, changed, files, workspace,
                           container, shared, tuple(structure))
        if left <= 0 or (source != "workspace" and path == root and not primary):
            return
        for name, actual in subdirs.items():
            if stopping():
                return
            if primary and path != root and name not in WORKSPACE_DIRS:
                continue
            if primary and source != "workspace" and name not in WORKSPACE_DIRS:
                continue
            owner = str(path) if primary and name in WORKSPACE_DIRS else workspace
            yield from visit(path / actual, root, source, left - 1, owner, bundle)

    for root, source in locations.items():
        if not any(excluded(p, settings) for p in root.parents):
            yield from visit(root, root, source, depth)
