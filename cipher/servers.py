"""Local startup recipes and monitoring. No shell syntax is accepted from speech or a model."""
import hashlib
import socket
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import console, discovery, jobs, workspace


@dataclass(frozen=True)
class Recipe:
    program: str
    arguments: tuple[str, ...]
    label: str
    revision: str


def _revision(folder, files):
    digest = hashlib.sha256()
    for name in sorted(files):
        path = folder / name
        if not path.exists():
            continue
        if not discovery.plain(path, False) or not path.resolve().is_relative_to(folder.resolve()):
            raise workspace.Unavailable("A startup file is linked. I won't run it.")
        size = path.stat().st_size
        if size > 32 << 20:
            raise workspace.Unavailable("A startup file is too large to verify.")
        digest.update(name.encode() + b"\0" + size.to_bytes(8, "little"))
        with path.open("rb") as f:
            for part in iter(lambda: f.read(65536), b""):
                digest.update(part)
    return digest.hexdigest()


def discover(folder):
    """Identify one supported development entry point from the selected workspace."""
    package = folder / "package.json"
    if package.exists():
        config = discovery.json_object(package, 256 << 10)
        scripts = config.get("scripts")
        if not isinstance(scripts, dict):
            return None
        script = next((key for key in ("dev", "start:dev", "serve", "start")
                       if isinstance(scripts.get(key), str) and scripts[key].strip()), None)
        if not script:
            return None
        manager = config.get("packageManager", "npm")
        if (not isinstance(manager, str) or manager.partition("@")[0] != "npm"
                or any((folder / f).exists() for f in ("yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb"))):
            raise workspace.Unavailable("This project needs a different package manager. I didn't run npm.")
        node = workspace.executable("node")
        cli = Path(node).parent / "node_modules/npm/bin/npm-cli.js"
        if not discovery.plain(cli, False):
            raise workspace.Unavailable("I couldn't verify the npm installation next to Node.")
        files = ("package.json", "package-lock.json", "npm-shrinkwrap.json", ".npmrc")
        hooks = " with lifecycle hooks" if any(p + script in scripts for p in ("pre", "post")) else ""
        return Recipe(node, (str(cli), "run", script), f"npm run {script}{hooks}", _revision(folder, files))
    if discovery.plain(folder / "manage.py", False) and "django" in discovery.read(folder / "manage.py").lower():
        python = folder / ".venv/Scripts/python.exe"
        if not discovery.plain(python, False) or not python.resolve().is_relative_to(folder.resolve()):
            raise workspace.Unavailable("The Django project needs a local virtual environment.")
        return Recipe(str(python), ("manage.py", "runserver", "--noreload"), "Django runserver",
                      _revision(folder, ("manage.py", "pyproject.toml", "requirements.txt", "uv.lock")))
    web = [p for p in folder.glob("*.csproj") if "Microsoft.NET.Sdk.Web" in discovery.read(p)]
    if len(web) == 1:
        return Recipe(workspace.executable("dotnet"), ("run", "--no-restore", "--project", str(web[0])),
                      "dotnet run without restore", _revision(folder, (web[0].name, "Properties/launchSettings.json")))
    return None


def recipe_for(folder):
    try:
        return discover(folder)
    except OSError as exc:
        raise workspace.Unavailable("I couldn't read the project's startup files.") from exc


def listening(process):
    """Check a listening TCP endpoint owned by this process tree, never an arbitrary URL."""
    try:
        tree = [process, *process.children(recursive=True)]
    except psutil.Error:
        return None
    for child in tree:
        try:
            for conn in child.net_connections(kind="tcp"):
                if conn.status != psutil.CONN_LISTEN:
                    continue
                addr = {"0.0.0.0": "127.0.0.1", "127.0.0.1": "127.0.0.1",
                        "::": "::1", "::1": "::1"}.get(conn.laddr.ip)
                if not addr:
                    continue
                try:
                    with socket.create_connection((addr, conn.laddr.port), timeout=.25):
                        if process.is_running() and child.is_running():
                            return conn.laddr.port
                except OSError:
                    continue
        except psutil.Error:
            continue
    return None


class Server:
    def __init__(self, project, process):
        self.project, self.process = project, process
        self.job = None
        self.stopping = False

    @property
    def live(self):
        return self.process.poll() is None

    def watch(self):
        self.job = jobs.start("server", "server startup", self._verify)

    def _verify(self, cancelled):
        deadline = time.monotonic() + 30
        while not cancelled.wait(.35):
            if self.stopping:
                return None
            if not self.live:
                return f"The server process in {self.project.name} exited before I could verify a listener."
            port = listening(self.process)
            if port:
                return f"The server process in {self.project.name} is listening on port {port}."
            if time.monotonic() > deadline:
                return f"The process in {self.project.name} is running, but I couldn't verify a listening port."
        return None

    def stop(self):
        self.stopping = True
        if self.job:
            self.job.cancel()
        try:
            return console.end(self.process) and not self.live
        except (OSError, psutil.Error):
            return False
