"""Optional two-thread test on a temporary loopback-only Ollama instance."""
import socket
import subprocess
import shutil
import lab
from lab import os, ollama, time, psutil
import schedules

def two():
    # Changing settings on the resident runner caused long scheduling stalls.
    # Isolate the process. No model pull or access to the user's live sessions.
    binary=shutil.which("ollama")
    assert binary
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        addr="127.0.0.1:"+str(sock.getsockname()[1])
    # Cold prompt processing exceeded the shared runner's 100 s limit.
    client=ollama.Client(host="http://"+addr,trust_env=False,timeout=240)
    env=dict(os.environ,OLLAMA_HOST=addr,OLLAMA_NO_CLOUD="1",OLLAMA_KEEP_ALIVE="90s")
    proc=subprocess.Popen([binary,"serve"],env=env,stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    parent=psutil.Process(proc.pid)
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError("Temporary Ollama process quit during startup.")
            try:
                client.list()
                break
            except ConnectionError:
                time.sleep(.2)
        else:
            raise TimeoutError("Temporary Ollama instance unavailable.")
        if proc.poll() is not None:
            raise RuntimeError("Temporary runner unavailable.")
        lab.CLIENT=schedules.CLIENT=client
        lab.local(lab.DEFAULT)
        clips,decoder=schedules.speech.load()
        schedules.schedules(clips,decoder,2)
    finally:
        # Only this experiment's new process tree can be cleaned up.
        children=parent.children(recursive=True) if parent.is_running() else []
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        for item in children:
            try:
                item.terminate()
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(children,timeout=5)

if __name__=="__main__":
    two()
