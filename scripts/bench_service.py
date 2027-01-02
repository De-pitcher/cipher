"""Exercise the real shell bridge with one disposable offline npm project on Windows."""
import http.client
import argparse
import json
import re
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
    """Run the shell in a private ConPTY with a disposable Node stand-in for the agent."""
    pid = 0

    def __init__(self, brain, command, folder, env):
        self.brain, self.command, self.folder, self.env = brain, command, folder, env
        self.env.update(npm_config_offline="true", npm_config_update_notifier="false",
                        npm_config_audit="false", npm_config_cache=str(folder.parent / "cache"),
                        npm_config_userconfig=str(folder.parent / "empty.npmrc"))
        self.env.pop("NODE_OPTIONS", None)
        # Keep both bridge operations. Substitute a local script for the agent's
        # settings file and switch so this test never opens a real coding agent.
        assert not self.env["CIPHER_PROGRAM"]
        self.env["CIPHER_PROGRAM"] = self.env["CIPHER_SERVER"]
        self.env["CIPHER_SETTINGS"] = str(folder / "fixture-agent.js")
        self.command[-1] = self.command[-1].replace("--settings ", "-- ")

    def check_agent(self, until, next_prompt):
        bridge = self.start_server.__self__
        child = bridge._request(0, self.env["CIPHER_PROGRAM"], b"x" * 43, 2)
        try:
            until(b"AGENT-SCREEN")
        finally:
            assert console.end(child)
        # ConPTY repaints old prompt text when it leaves the alternate screen.
        # Only a new invocation of the prompt function counts.
        output = until(b"LAB-PROMPT>", after=f"LAB-{next_prompt}-".encode())
        prompt = re.search(rb"ROW-(\d+)-TITLE-True LAB-PROMPT>", output)
        assert prompt, f"Agent didn't restore the prompt and title: {output[-120:]!r}"
        return int(prompt[1])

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
            # Test placement as well as liveness. A prompt repainted at row 0
            # can still accept input while visually overwriting the logs.
            output = until(b"LAB-PROMPT>", after=b"OUTPUT-END")
            prompt = re.search(rb"ROW-(\d+)-TITLE-(True|False) LAB-PROMPT>", output)
            assert prompt and int(prompt[1]) >= 13, f"Prompt overwrote child output: {output[-120:]!r}"
            assert prompt[2] == b"True", "Child title survived exit"
            number = int(re.search(rb"LAB-(\d+)-ROW", output)[1])
            agent_row = self.check_agent(until, number + 1)
            # The fixture has forty rows. Once it scrolls, the next prompt
            # should use the last row again.
            server_row = int(prompt[1])
            if self.scroll:
                assert server_row == 39, server_row
            assert agent_row == min(server_row + 1, 39), f"Agent stranded prompt on row {agent_row}"
            return {"launch_ms": round(1000*(spawned-start), 1),
                    "after_agent_row": agent_row,
                    "prompt_row": int(prompt[1]), "title_restored": True,
                    "busy_and_changed_path_refused": None if self.fresh else True,
                    "listener_ms_from_yes": round(1000*(verified-start), 1),
                    "http_child_verified": True, "child_exited": True}
        finally:
            if target.server and target.server.live:
                target.server.stop()


def run(root, fresh, scroll=False):
    folder = root / "work" / "Atlas-API"
    folder.mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps({"scripts": {"dev": "node server.js"}}))
    output = (
        "process.title = 'fixture-server';\n"
        f"for (let i=1; i<={80 if scroll else 12}; i++) console.log('Fixture line ' + i);\n"
    )
    (folder / "server.js").write_text(output + SERVER.replace(
        "console.log(server.address().port)", "process.stdout.write('OUTPUT-END')"))
    (root / "empty.npmrc").touch()
    (folder / "fixture-agent.js").write_text(r"""
process.title = 'fixture-agent';
process.stdout.write('\x1b[?1049h\x1b[2J\x1b[H\x1b[?25lAGENT-SCREEN');
setTimeout(() => process.exit(0), 15000);
""")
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
        host.scroll = scroll
        return pty_probe.test(host=host)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true", help="request startup before the first prompt")
    parser.add_argument("--scroll", action="store_true", help="print more output than fits in the console")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="cipher shell ") as temp:
        print(json.dumps(run(Path(temp), args.fresh, args.scroll), indent=2))
