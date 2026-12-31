"""A cooperative handoff to an idle, Cipher-owned Windows PowerShell prompt.

Executable paths and arguments are bound when the terminal opens. The private
mapping carries an operation ID, optional hook token and child PID, never input
to the command line. The host rejects a changed directory or nonempty buffer.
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

from . import console, servers, workspace
from .config import CONFIG
from .agents import claude_code


BOOTSTRAP = r"""
$bridge = [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($env:CIPHER_MAP)
$global:CipherShellBridge = @{
    view = $bridge.CreateViewAccessor()
    guard = [Threading.Mutex]::OpenExisting($env:CIPHER_MAP + '-lock')
    folder = $env:CIPHER_FOLDER
    program = $env:CIPHER_PROGRAM
    settings = $env:CIPHER_SETTINGS
    server = $env:CIPHER_SERVER
    arguments = $env:CIPHER_ARGUMENTS
    clean = $env:CIPHER_CLEAN.Split(',')
}
$env:CIPHER_MAP = $env:CIPHER_PROGRAM = $env:CIPHER_SETTINGS = $env:CIPHER_CLEAN = $env:CIPHER_FOLDER = $null
$env:CIPHER_SERVER = $env:CIPHER_ARGUMENTS = $null
$null = Register-EngineEvent -SourceIdentifier PowerShell.OnIdle -Action {
    $s = $global:CipherShellBridge
    $v = $s.view
    if ($v.ReadInt32(0) -ne -1 -or !$s.guard.WaitOne(0)) { return }
    $child = $null
    $redraw = $false
    try {
        if ($v.ReadInt32(0) -ne -1) { return }
        $v.Write(0, [int]-2)
        $line = ''
        $cursor = 0
        [Microsoft.PowerShell.PSConsoleReadLine]::GetBufferState([ref]$line, [ref]$cursor)
        if ($line.Length -ne 0 -or $PWD.ProviderPath -ne $s.folder) { return }
        $start = [Diagnostics.ProcessStartInfo]::new()
        $start.UseShellExecute = $false
        $start.WorkingDirectory = $s.folder
        foreach ($name in $s.clean) { $start.EnvironmentVariables.Remove($name) }
        $operation = $v.ReadInt32(48)
        if ($operation -eq 1 -and $s.server) {
            $start.FileName = $s.server
            $start.Arguments = $s.arguments
        } elseif ($operation -eq 0 -and $s.program) {
            $key = [byte[]]::new(43)
            $null = $v.ReadArray(4, $key, 0, 43)
            $start.FileName = $s.program
            $start.Arguments = '--settings "' + $s.settings + '"'
            $start.EnvironmentVariables['CIPHER_TOKEN'] = [Text.Encoding]::ASCII.GetString($key)
        } else { return }
        # OnIdle is still inside PSReadLine, which owns the original input row.
        $title = [Console]::Title
        [Console]::WriteLine()
        $redraw = $true
        $child = [Diagnostics.Process]::Start($start)
        $v.Write(0, [int]$child.Id)
    } catch {
        $v.Write(0, [int]-3)
    } finally {
        $s.guard.ReleaseMutex()
    }
    if ($redraw) {
        try {
            if ($child) { $child.WaitForExit() }
        } finally {
            if ($child) { $child.Dispose() }
            if ($operation -eq 0 -and $Host.UI.SupportsVirtualTerminal) {
                # A terminated full-screen client can leave its alternate
                # buffer active with the cursor hidden and text styled.
                $esc = [char]27
                [Console]::Write("$esc[?1049l$esc[0m$esc[?25h")
            }
            try { [Console]::Title = $title } catch {}
            # A forced stop can leave a partial line. Choose the row after
            # output *and* scrolling, instead of PSReadLine's saved prompt row.
            if ([Console]::CursorLeft -ne 0) { [Console]::WriteLine() }
            [Microsoft.PowerShell.PSConsoleReadLine]::InvokePrompt($null, [int][Console]::CursorTop)
        }
    }
}
# Bootstrap completed. The idle callback still has to verify the prompt.
$global:CipherShellBridge.view.Write(52, [int]1)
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
    def __init__(self, folder, program, recipe=None):
        self.folder, self.program = folder, program
        self.recipe = recipe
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
        return self._request(0, self.program, token, 1.6)

    def start_server(self, recipe):
        if not self.recipe or recipe != self.recipe:
            raise OSError("The startup recipe changed")
        return self._request(1, recipe.program, bytes(43), 2.0)

    def _request(self, operation, executable, token, timeout):
        # Profile loading and shell setup can take several seconds on a cold
        # Windows start. No operation is pending until registration completes.
        startup = time.monotonic() + 12
        while not self.memory[52]:
            if time.monotonic() >= startup or not psutil.pid_exists(self.shell_pid):
                raise OSError("The terminal did not finish initializing")
            time.sleep(.025)
        if operation == 1 and servers.recipe_for(self.folder) != self.recipe:
            raise OSError("The startup recipe changed during shell initialization")
        self.memory[4:47] = token
        struct.pack_into("<i", self.memory, 48, operation)
        struct.pack_into("<i", self.memory, 0, -1)
        deadline = time.monotonic() + timeout
        while self.memory[:4] == b"\xff" * 4 and time.monotonic() < deadline:
            time.sleep(.015)
        # Cancel unclaimed requests under the same lock as the idle callback.
        if self.api.WaitForSingleObject(self.guard, 2000) not in (0, 128):
            raise OSError("Could not verify shell handoff")
        try:
            pid, = struct.unpack_from("<i", self.memory)
            self.memory[:52] = bytes(52)
        finally:
            self.api.ReleaseMutex(self.guard)
        if pid <= 0:
            raise OSError("Terminal is busy, unavailable or in another folder")
        try:
            child = Child(pid)
            if child.ppid() != self.shell_pid or child.name().casefold() != os.path.basename(executable).casefold():
                raise OSError("Unrecognized child process")
            return child
        except psutil.Error as exc:
            raise OSError("Agent exited during launch") from exc


def open_shell(folder):
    import weakref
    config = CONFIG["agents"]
    program = shutil.which("claude.exe") if config.get("program") == "claude" and config.get("reuse_shell", True) else None
    if program and not os.path.isabs(program):
        program = None
    try:
        recipe = servers.recipe_for(folder)
    except workspace.Unavailable:
        recipe = None
    if not program and not recipe:
        return console.start(["powershell.exe", "-NoLogo"], folder)
    bridge = Bridge(folder, program, recipe)
    env = console.environment()
    env.update(CIPHER_PROGRAM=program or "", CIPHER_MAP=bridge.name, CIPHER_FOLDER=str(folder), CIPHER_SETTINGS=bridge.settings,
               CIPHER_SERVER=recipe.program if recipe else "",
               CIPHER_ARGUMENTS=subprocess.list2cmdline(recipe.arguments) if recipe else "",
               CIPHER_CLEAN=",".join(claude_code.INHERITED))
    try:
        process = console.start(["powershell.exe", "-NoLogo", "-NoExit", "-Command", BOOTSTRAP], folder, env)
        bridge.shell_pid = process.pid
        if program:
            process.start_agent = bridge.launch
        if recipe:
            process.server_recipe = recipe
            process.start_server = bridge.start_server
        weakref.finalize(process, bridge.close)
        return process
    except Exception:
        bridge.close()
        raise
