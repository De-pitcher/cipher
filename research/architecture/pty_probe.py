"""Windows-only lab test of a new ConPTY, never connects to an existing shell.
No arbitrary command interface. Only a marker, PID and in-memory integer are exchanged.
"""
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
import time

HERE = Path(__file__).resolve().parent
kernel = c.WinDLL("kernel32", use_last_error=True)
P, H, D, S = c.c_void_p, w.HANDLE, w.DWORD, c.c_size_t


class Startup(c.Structure):
    _fields_ = [("cb",D),("reserved",P),("desk",P),("title",P),("layout",D*8),
                ("show",w.WORD),("pad",w.WORD),("reserved2",P),("handles",H*3),("attrs",P)]


class Info(c.Structure):
    _fields_ = [("process",H),("thread",H),("pid",D),("tid",D)]


def api(name, ret, *args):
    f = getattr(kernel,name)
    f.restype, f.argtypes = ret, args
    return f


pipe = api("CreatePipe",w.BOOL,P,P,P,D)
create = api("CreatePseudoConsole",c.c_long,D,H,H,D,P)
end = api("ClosePseudoConsole",None,H)
init = api("InitializeProcThreadAttributeList",w.BOOL,P,D,D,P)
update = api("UpdateProcThreadAttribute",w.BOOL,P,D,S,P,S,P,P)
destroy = api("DeleteProcThreadAttributeList",None,P)
launch = api("CreateProcessW",w.BOOL,w.LPCWSTR,w.LPWSTR,P,P,w.BOOL,D,P,w.LPCWSTR,P,P)
close = api("CloseHandle",w.BOOL,H)
read = api("ReadFile",w.BOOL,H,P,D,P,P)
write = api("WriteFile",w.BOOL,H,P,D,P,P)
wait = api("WaitForSingleObject",D,H,D)
terminate = api("TerminateProcess",w.BOOL,H,D)


def check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


def test(*, host=None):
    handles, info, pty = [], Info(), H()
    messages = queue.Queue()
    def channel():
        a,b = H(),H()
        check(pipe(c.byref(a), c.byref(b), None, 0))
        handles.extend([a,b])
        return a,b
    def send(data):
        count = D()
        check(write(tx,data,len(data),c.byref(count),None))
        assert count.value == len(data)
    def pump():
        buf, count = c.create_string_buffer(8192), D()
        while read(rx,buf,len(buf),c.byref(count),None) and count.value:
            messages.put(buf.raw[:count.value])
        messages.put(None)
    def until(marker, after=b""):
        deadline = time.monotonic()+18
        all_bytes = b""
        while True:
            try:
                chunk = messages.get(timeout=max(0, deadline-time.monotonic()))
            except queue.Empty:
                raise TimeoutError(f"Missing fixture marker after {len(all_bytes)} bytes") from None
            if chunk is None:
                raise IOError("Unexpected EOF")
            if b"\x1b[6n" in chunk:
                send(b"\x1b[1;1R")
            all_bytes += chunk
            clean = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",all_bytes)
            if after:
                _, found, clean = clean.partition(after)
                if not found:
                    continue
            if marker in clean:
                return clean
    start = time.perf_counter()
    try:
        stdin,tx = channel()
        rx,stdout = channel()
        hr = create(180 + (40<<16),stdin,stdout,0,c.byref(pty))
        if hr:
            raise OSError(f"CreatePseudoConsole returned {hr & 0xffffffff:x}")
        t = threading.Thread(target=pump, daemon=True)
        t.start()
        size = S()
        init(None,1,0,c.byref(size))
        attrs = c.create_string_buffer(size.value)
        check(init(attrs,1,0,c.byref(size)))
        try:
            check(update(attrs,0,0x20016,pty,c.sizeof(H),None,None))
            boot = Startup(cb=c.sizeof(Startup),attrs=c.addressof(attrs))
            # STARTF_USESTDHANDLES + null handles avoids inheriting a redirected
            # stdout from the benchmark launcher (microsoft/terminal#11276).
            boot.layout[7] = 0x100
            exe = str(Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe")
            setup = ("if (Get-Module PSReadLine) { Set-PSReadLineOption -HistorySaveStyle SaveNothing }; "
                     "function global:prompt { 'LAB-PROMPT> ' }\n")
            folder, flags, env = str(HERE), 0x80000, None
            if host is not None:
                setup += """
$global:LabTitle = [Console]::Title
$global:LabPromptCount = 0
function global:prompt {
    $global:LabPromptCount++
    'LAB-' + $global:LabPromptCount + '-ROW-' + [Console]::CursorTop + '-TITLE-' + ([Console]::Title -eq $global:LabTitle) + ' LAB-PROMPT> '
}
"""
                setup += host.command[-1]
                folder, flags = str(host.folder), flags | 0x400
                pairs = sorted(host.env.items(), key=lambda p: p[0].upper())
                env = c.create_unicode_buffer("\0".join(f"{k}={v}" for k,v in pairs) + "\0\0")
            args = c.create_unicode_buffer(subprocess.list2cmdline(
                ["powershell.exe", "-NoLogo", "-NoProfile", "-NoExit", "-Command", setup]))
            check(launch(exe,args,None,None,False,flags,env,folder,c.byref(boot),c.byref(info)))
        finally:
            destroy(attrs)
        close(info.thread)
        for h in (stdin,stdout):
            close(h)
            handles.remove(h)
        report = {"round_trips_ms":[]}
        def prompt():
            until(b"LAB-PROMPT>")
            report["prompt_ms"] = round((time.perf_counter()-start)*1000,1)
        if host and host.fresh:
            reader = threading.Thread(target=prompt, daemon=True)
            reader.start()
        else:
            prompt()
        if host is not None:
            report["service"] = host.check(info.pid, send, until)
            if host.fresh:
                reader.join(timeout=18)
                assert "prompt_ms" in report
        for i in range(4):
            before = time.perf_counter()
            command = b"$n=0;" if not i else b"$n++;"
            send(command + b"[Console]::WriteLine(('TASK'+'-OK-'+$PID+'-'+$n))\r")
            until(f"TASK-OK-{info.pid}-{i}".encode())
            report["round_trips_ms"].append(round((time.perf_counter()-before)*1000,1))
        send(b"exit\r")
        assert wait(info.process,8000)==0
        report["same_pid_and_incrementing_value"] = True
        report["exited"] = True
        return report
    finally:
        if info.process:
            if wait(info.process,0)!=0:
                terminate(info.process,1)
                wait(info.process,3000)
            close(info.process)
        if pty.value:
            end(pty)
            t.join(timeout=3)
        for h in handles:
            close(h)


if __name__=="__main__":
    report = test()
    print(report)
    (HERE/"pty.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
