"""Work that outlives the request that started it. Any tool can use it:

    job = jobs.start("backup", "backup of my notes", work)

work(cancelled) runs on its own thread. The sentence it returns is announced once
Cipher is quiet; None means finish silently. Announcements are only ever spoken:
nothing in one can trigger an action. Jobs end when Cipher closes.
"""
import queue
import threading
from dataclasses import dataclass, field
from threading import Event
from typing import Callable

announcements: queue.Queue[str] = queue.Queue()
_running: list["Job"] = []
_lock = threading.Lock()


@dataclass(eq=False)
class Job:
    kind: str                # groups jobs of one tool, such as "timer"
    name: str                # spoken, such as "timer for 5 minutes"
    due: float | None = None  # time.monotonic() when it should finish, if known
    _cancelled: Event = field(default_factory=Event)

    def cancel(self) -> bool:
        """False if it had already finished. After True it will not announce anything."""
        if not _remove(self):
            return False
        self._cancelled.set()
        return True


def start(kind: str, name: str, work: Callable[[Event], str | None], due: float | None = None) -> Job:
    job = Job(kind, name, due)
    with _lock:
        _running.append(job)
    threading.Thread(target=_run, args=(job, work), name=name, daemon=True).start()
    return job


def running(kind: str) -> list[Job]:
    """Oldest first."""
    with _lock:
        return [job for job in _running if job.kind == kind]


def _run(job: Job, work: Callable[[Event], str | None]) -> None:
    try:
        message = work(job._cancelled)
    except Exception as e:
        print(f"[job error] {job.name}: {e!r}")
        message = f"The {job.name} failed."
    if _remove(job) and message:
        announcements.put(message)


def _remove(job: Job) -> bool:
    """Finishing and cancelling both come through here, so exactly one of them wins."""
    with _lock:
        if job not in _running:
            return False
        _running.remove(job)
        return True
