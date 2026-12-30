"""Exercise the real shell bridge with one disposable offline npm project on Windows."""
import http.client
import argparse
import json
from pathlib import Path
import sys
import tempfile
from threading import Event
import time
from unittest.mock import patch

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cipher import console, jobs, projects, resources, servers
from cipher.brain import Brain
from cipher.config import CONFIG
from cipher.inventory import Inventory
from research.architecture import pty_probe
from research.architecture.execution import SERVER


class Host:
    """Replace only CREATE_NEW_CONSOLE with a private ConPTY, preserving the bootstrap."""
    pid = 0

    def __init__(self, brain, command, folder, env):
        self.brain, self.command, self.folder, self.env = brain, command, folder, env
        self.env.update(npm_config_offline="true", npm_config_update_notifier="false",
                        npm_config_audit="false", npm_config_cache=str(folder.parent / "cache"),
                        npm_config_userconfig=str(folder.parent / "empty.npmrc"))
        self.env.pop("NODE_OPTIONS", None)

    def poll(self):
        return None if not self.pid or psutil.pid_exists(self.pid) else 0

    def check(self, pid, send, until):
        self.pid = self.start_server.__self__.shell_pid = pid

        def say(text):
            response = " ".join(self.brain.reply(text, Event()))
            print(response, flush=True)
            return response

        if self.fresh:
            assert not resources.registry.running()
        else:
            def rejected():
                assert "npm run dev" in say("Run the server in the most recent terminal.")
                assert "couldn't verify" in say("Yes.")
                shell, = resources.registry.running()
                assert not shell.server and shell.process is self
            # The draft is a harmless expression. Check its exact result after
            # the refused handoff, then move to the fixture's parent and back.
            send(b"'DRAFT'+'-OK'")
            time.sleep(.35)
            rejected()
            send(b"\r")
            until(b"DRAFT-OK")
            send(b"Push-Location ..; 'MOVED'+'-OK'\r")
            until(b"MOVED-OK")
            rejected()
            send(b"Pop-Location; 'RESTORED'+'-OK'\r")
            until(b"RESTORED-OK")
            assert "npm run dev" in say("Run the server in the most recent terminal.")
        start = time.perf_counter()
        with patch.object(console, "open_shell", return_value=self) as attach:
            result = say("Yes.")
            assert attach.call_count == int(self.fresh)
        target, = resources.registry.running()
        try:
            assert "started the process" in result
            spawned = time.perf_counter()
            server = target.server
            notice = jobs.announcements.get(timeout=32)
            print(notice, flush=True)
            verified = time.perf_counter()
            port = servers.listening(server.process)
            assert port and f"port {port}" in notice
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                conn.request("GET", "/")
                body = conn.getresponse().read(100).decode()
                assert body in {f"fixture-{p.pid}" for p in server.process.children(recursive=True)}
            finally:
                conn.close()
            assert f"port {port}" in say("Is the server running?")
            assert "Terminate" in say("Stop the server.")
            assert "PowerShell is still open" in say("Yes.")
            assert not server.live and not psutil.pid_exists(int(body.split("-")[1]))
            time.sleep(.5)
            return {"launch_ms": round(1000*(spawned-start), 1),
                    "busy_and_changed_path_refused": None if self.fresh else True,
                    "listener_ms_from_yes": round(1000*(verified-start), 1),
                    "http_child_verified": True, "child_exited": True}
        finally:
            if target.server and target.server.live:
                target.server.stop()


def run(root, fresh):
    folder = root / "work" / "Atlas-API"
    folder.mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps({"scripts": {"dev": "node server.js"}}))
    (folder / "server.js").write_text(SERVER)
    (root / "empty.npmrc").touch()
    index = Inventory(root / "inventory", {"folders": [str(folder.parent)]})
    index.refresh()
    brain = Brain(object())
    with patch.object(projects, "_inventory", index), patch.dict(CONFIG["agents"], program=""), \
            patch.object(console, "start", side_effect=lambda *args: Host(brain, *args)):
        if fresh:
            preview = " ".join(brain.reply("Open Atlas API and start the server.", Event()))
            assert "npm run dev" in preview and "new terminal" in preview
            host = console.open_shell(folder)
        else:
            result = " ".join(brain.reply("Open Atlas API in the terminal.", Event()))
            assert "Opening" in result, result
            entry, = resources.registry.running()
            host = entry.process
        host.fresh = fresh
        return pty_probe.test(host=host)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true", help="request startup before the first prompt")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="cipher shell ") as temp:
        print(json.dumps(run(Path(temp), args.fresh), indent=2))
