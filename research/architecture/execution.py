"""Windows feasibility spike. Only generated files, a private PowerShell child and loopback.
No existing terminal, GitHub authentication, package manager, or project commands are used.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import queue
import re
import shutil
import statistics
import subprocess
import tempfile
import threading
import time

import psutil

HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1"
SERVER = """
const http = require('http');
if (process.argv[2] === 'fail') process.exit(17);
const tag = 'fixture-' + process.pid;
const server = http.createServer((req,res)=>res.end(tag));
server.listen(0,'127.0.0.1',()=>console.log(server.address().port));
setTimeout(()=>process.exit(0), 30000).unref();
"""
# One fixed worker fixture. No interpolated utterance, filesystem string or model command.
PS = r"""
$ErrorActionPreference = 'Stop'
$base = $pwd.Path
$p = $null
function Report-State($status, $childId=0, $port=0) {
    $data = @{status=$status; shell=$PID; child=$childId; port=$port}
    [Console]::WriteLine(($data | ConvertTo-Json -Compress))
}
try {
    Report-State 'idle'
    while ($null -ne ($op = [Console]::ReadLine())) {
        if ($op -eq 'quit') { break }
        if ($op -eq 'stop') {
            if ($p -and !$p.HasExited) { $p.Kill(); $p.WaitForExit() }
            Report-State 'stopped'
        } elseif ($op -eq 'move') {
            Set-Location -LiteralPath (Join-Path $base 'other')
            Report-State 'moved'
        } elseif ($op -eq 'status') {
            if ($p -and !$p.HasExited) { Report-State 'running' $p.Id } else { Report-State 'idle' }
        } elseif ($op -in 'start','fail') {
            if ($pwd.Path -ne $base) { Report-State 'changed'; continue }
            if ($p -and !$p.HasExited) { Report-State 'busy'; continue }
            $s = [Diagnostics.ProcessStartInfo]::new()
            $s.UseShellExecute = $false
            $s.FileName = $env:FIXTURE_NODE
            $s.Arguments = 'server.js'
            if ($op -eq 'fail') { $s.Arguments = 'server.js fail' }
            $s.RedirectStandardOutput = $true
            $s.WorkingDirectory = $base
            $s.CreateNoWindow = $true
            $p = [Diagnostics.Process]::Start($s)
            $result = $p.StandardOutput.ReadLineAsync()
            if (!$result.Wait(10000)) { throw "startup timeout" }
            if (!$result.Result) { $p.WaitForExit(); Report-State 'failed'; continue }
            Report-State 'spawned' $p.Id ([int]$result.Result)
        } else { Report-State 'rejected' }
    }
} finally {
    if ($p -and !$p.HasExited) { $p.Kill(); $p.WaitForExit() }
}
"""


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.PIPE)


def files(root):
    candidates = set(git(root,"ls-files","--cached","--others","--exclude-standard","-z").split(b"\0")) - {b""}
    return sorted(n.decode("utf8") for n in candidates if (root / n.decode("utf8")).is_file())


def latency(fn, n):
    samples = []
    for _ in range(n):
        start = time.perf_counter()
        fn()
        samples.append(1000*(time.perf_counter()-start))
    return {"median_ms":round(statistics.median(samples),2), "max_ms":round(max(samples),2), "n":n}


def snapshot(root):
    # Only a trusted generated fixture can reach execution. No package-manager lifecycle hooks.
    paths = [root / name for name in ("package.json","server.js")]
    return tuple(hashlib.sha256(p.read_bytes()).digest() for p in paths)


def terminal(root):
    replies = queue.Queue()
    node = shutil.which("node.exe")
    assert node and os.path.isabs(node)
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "PATH","WINDIR","SYSTEMROOT","TEMP","TMP","USERPROFILE","COMSPEC","PSMODULEPATH"}}
    start = time.perf_counter()
    process = subprocess.Popen(["powershell.exe","-NoLogo","-NoProfile","-NonInteractive","-Command",PS],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, cwd=root, env=dict(env, FIXTURE_NODE=node), creationflags=subprocess.CREATE_NO_WINDOW)

    def drain():
        for line in process.stdout:
            replies.put(line)
        replies.put(None)
    threading.Thread(target=drain,daemon=True).start()

    def request(op, expected):
        if op:
            process.stdin.write(op+"\n")
            process.stdin.flush()
        line = replies.get(timeout=20)
        if not line:
            raise RuntimeError("PowerShell exited")
        row = json.loads(line)
        assert row["shell"] == process.pid and row["status"] == expected, row
        return row

    try:
        request("", "idle")
        results = dict(shell_ready_ms=round(1000*(time.perf_counter()-start),2))
        results["status"] = latency(lambda: request("status","idle"),25)
        request("unsupported","rejected")
        request("fail","failed")
        request("status","idle")
        approved = snapshot(root)
        manifest = root / "package.json"
        scripts = json.loads(manifest.read_text())["scripts"]
        assert scripts == {"dev":"node server.js"}
        manifest.write_text(json.dumps({"scripts":dict(scripts,predev="unreviewed")}))
        assert snapshot(root) != approved
        manifest.write_text(json.dumps({"scripts":scripts}))
        samples = []
        for _ in range(3):
            before = time.perf_counter()
            assert snapshot(root) == approved
            info = request("start","spawned")
            child = psutil.Process(info["child"])
            assert child.ppid() == process.pid
            port = info["port"]
            conn = http.client.HTTPConnection(HOST,port,timeout=5)
            conn.request("GET","/")
            response = conn.getresponse()
            assert response.status == 200 and response.read() == f"fixture-{child.pid}".encode()
            conn.close()
            ready = time.perf_counter()
            request("start","busy")
            assert request("status","running")["child"] == child.pid
            stopping = time.perf_counter()
            request("stop","stopped")
            assert not child.is_running()
            request("status","idle")
            samples.append(dict(ready_ms=round(1000*(ready-before),2),
                                stop_ms=round(1000*(time.perf_counter()-stopping),2)))
        request("move","moved")
        request("start","changed")
        results.update(cycles=samples, checks=["unknown command rejected","early exit detected",
            "recipe drift detected before dispatch","child PID belongs to shell","loopback response matched",
            "busy refused","child exited","same shell survived","changed cwd refused"])
        return results
    finally:
        if process.poll() is None:
            try:
                process.stdin.write("quit\n")
                process.stdin.flush()
                process.wait(8)
            except (OSError,subprocess.TimeoutExpired):
                if process.poll() is None:
                    process.kill()
                    process.wait()


def main():
    results = {}
    with tempfile.TemporaryDirectory(prefix="cipher-study-") as folder:
        root = Path(folder)
        (root / "other").mkdir()
        git(root,"init","--quiet")
        (root / "package.json").write_text(json.dumps({"scripts":{"dev":"node server.js"}}))
        (root / "server.js").write_text(SERVER)
        (root / ".gitignore").write_text("ignored/\n")
        (root / "deleted.py").write_text("temporary fixture")
        git(root,"add","--","package.json","server.js",".gitignore","deleted.py")
        (root / "deleted.py").unlink()
        (root / "untracked file.py").write_text("fixture")
        (root / "ignored").mkdir()
        (root / "ignored/dependency.py").write_text("ignored fixture")
        expected = [".gitignore","package.json","server.js","untracked file.py"]
        assert files(root)==expected
        results["file_count"] = dict(active=len(expected), python=sum(p.endswith(".py") for p in expected),
                                     timing=latency(lambda:files(root),10))
        git(root,"remote","add","origin","git@github.com:example-team/demo.git")
        owner = re.fullmatch(rb"git@github.com:([^/]+)/[^/]+",git(root,"remote","get-url","origin").strip())[1]
        author = git(root,"-c","user.name=Fixture Author","-c","user.email=fixture@example.invalid",
                     "var","GIT_AUTHOR_IDENT").split(b" <")[0]
        assert owner == b"example-team" and author == b"Fixture Author"
        results["identity"] = dict(owner=owner.decode(), author=author.decode(), active_gh="not queried")
        results["powershell"] = terminal(root)
    print(json.dumps(results,indent=2))
    (HERE/"execution.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
