"""A cooperative handoff to an idle, Cipher-owned Windows PowerShell prompt.

Only an interactive, prompt-free Claude launch is supported. The executable and
settings location are fixed when the terminal opens. A private mapping carries
one short-lived hook token and the child PID, never shell input or a command.
"""
import ctypes
import mmap
import os
import secrets
import shutil
import struct
import subprocess
import time
from ctypes import wintypes

import psutil

from . import console
from .agents import claude_code


BOOTSTRAP = r"""
$bridge = [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($env:CIPHER_MAP)
$global:CipherShellBridge = @{
    view = $bridge.CreateViewAccessor()
    guard = [Threading.Mutex]::OpenExisting($env:CIPHER_MAP + '-lock')
    folder = $env:CIPHER_FOLDER
    program = $env:CIPHER_PROGRAM
    settings = $env:CIPHER_SETTINGS
    clean = $env:CIPHER_CLEAN.Split(',')
}
$env:CIPHER_MAP = $env:CIPHER_PROGRAM = $env:CIPHER_SETTINGS = $env:CIPHER_CLEAN = $env:CIPHER_FOLDER = $null
$null = Register-EngineEvent -SourceIdentifier PowerShell.OnIdle -Action {
    $s = $global:CipherShellBridge
    $v = $s.view
    if ($v.ReadInt32(0) -ne -1 -or !$s.guard.WaitOne(0)) { return }
    $child = $null
    try {
        if ($v.ReadInt32(0) -ne -1) { return }
        $v.Write(0, [int]-2)
        $line = ''
        $cursor = 0
        [Microsoft.PowerShell.PSConsoleReadLine]::GetBufferState([ref]$line, [ref]$cursor)
        if ($line.Length -ne 0 -or $PWD.ProviderPath -ne $s.folder) { return }
        $key = [byte[]]::new(43)
        $null = $v.ReadArray(4, $key, 0, 43)
        $start = [Diagnostics.ProcessStartInfo]::new()
        $start.UseShellExecute = $false
        $start.FileName = $s.program
        $start.WorkingDirectory = $s.folder
        $start.Arguments = '--settings "' + $s.settings + '"'
        foreach ($name in $s.clean) { $start.EnvironmentVariables.Remove($name) }
        $start.EnvironmentVariables['CIPHER_TOKEN'] = [Text.Encoding]::ASCII.GetString($key)
        $child = [Diagnostics.Process]::Start($start)
        $v.Write(0, [int]$child.Id)
    } catch {
        $v.Write(0, [int]-3)
    } finally {
        $s.guard.ReleaseMutex()
    }
    if ($child) {
        $child.WaitForExit()
        $child.Dispose()
        [Microsoft.PowerShell.PSConsoleReadLine]::InvokePrompt()
    }
}
"""


class Child(psutil.Process):
    """A process launched by PowerShell, with a Popen-compatible lifetime check."""
    def poll(self):
        return None if self.is_running() else 0

    def wait(self, timeout=None):
        try:
            return super().wait(timeout)
        except psutil.TimeoutExpired as exc:
            raise subprocess.TimeoutExpired("interactive agent", timeout) from exc


class Bridge:
    def __init__(self, folder, program):
        self.folder, self.program = folder, program
        self.settings = str(claude_code.settings_path())
        self.name = "Local\\Cipher-" + secrets.token_hex(24)
        self.memory = mmap.mmap(-1, 64, tagname=self.name)
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.api.CreateMutexW.restype = wintypes.HANDLE
        self.api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.api.ReleaseMutex.argtypes = self.api.CloseHandle.argtypes = [wintypes.HANDLE]
        self.guard = self.api.CreateMutexW(None, False, self.name + "-lock")
        if not self.guard:
            raise OSError("Couldn't create terminal handoff")

    def close(self):
        if self.guard:
            self.api.CloseHandle(self.guard)
            self.guard = None
        self.memory.close()

    def launch(self, command, env, folder):
        if command != [self.program, "--settings", self.settings] or folder != self.folder:
            raise OSError("Agent or directory changed")
        token = env["CIPHER_TOKEN"].encode("ascii")
        if len(token) != 43:
            raise ValueError("Invalid token size")
        self.memory[4:47] = token
        struct.pack_into("<i", self.memory, 0, -1)
        deadline = time.monotonic() + 1.6
        while self.memory[:4] == b"\xff" * 4 and time.monotonic() < deadline:
            time.sleep(.015)
        # Cancel unclaimed requests under the same lock as the idle callback.
        if self.api.WaitForSingleObject(self.guard, 2000) not in (0, 128):
            raise OSError("Could not verify shell handoff")
        try:
            pid, = struct.unpack_from("<i", self.memory)
            self.memory[:] = bytes(len(self.memory))
        finally:
            self.api.ReleaseMutex(self.guard)
        if pid <= 0:
            raise OSError("Terminal is busy, unavailable or in another folder")
        try:
            child = Child(pid)
            if child.ppid() != self.shell_pid or child.name().casefold() != os.path.basename(self.program).casefold():
                raise OSError("Unrecognized child process")
            return child
        except psutil.Error as exc:
            raise OSError("Agent exited during launch") from exc


def open_shell(folder):
    import weakref
    program = shutil.which("claude.exe")
    if not program or not os.path.isabs(program):
        return console.start(["powershell.exe", "-NoLogo"], folder)
    bridge = Bridge(folder, program)
    env = console.environment()
    env.update(CIPHER_PROGRAM=program, CIPHER_MAP=bridge.name, CIPHER_FOLDER=str(folder), CIPHER_SETTINGS=bridge.settings,
               CIPHER_CLEAN=",".join(claude_code.INHERITED))
    try:
        process = console.start(["powershell.exe", "-NoLogo", "-NoExit", "-Command", BOOTSTRAP], folder, env)
        bridge.shell_pid = process.pid
        process.start_agent = bridge.launch
        weakref.finalize(process, bridge.close)
        return process
    except Exception:
        bridge.close()
        raise
