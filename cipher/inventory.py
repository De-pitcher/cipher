"""Persistent workspace inventory. Readers always see the last complete snapshot."""
import ctypes
import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from . import discovery, metadata, projects

VERSION = 4
LEGACY_FIELDS = {"languages", "frameworks", "roles", "keywords", "package", "origin", "dependencies"}


@dataclass(frozen=True)
class Record:
    root: Path
    source: str
    marker: str
    stamp: str
    changed: float
    workspace: str
    info: metadata.Metadata


class Inventory:
    def __init__(self, db: Path, settings: dict, retrieval=None):
        self.db = db
        self.settings = settings
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.worker = None
        self.ready = threading.Event()
        self.reparsed = 0
        self.error = ""
        self.indexer = None
        if settings.get("metadata", True) and retrieval and retrieval.get("enabled", False):
            from .retrieval import Indexer
            self.indexer = Indexer(retrieval)
        db.parent.mkdir(parents=True, exist_ok=True)
        locations = discovery.roots(settings)
        records = {}
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS embeddings(path TEXT PRIMARY KEY, stamp TEXT, vector BLOB)")
            if not settings.get("metadata", True) or (retrieval is not None and not self.indexer):
                conn.execute("DELETE FROM embeddings")
            conn.execute("""CREATE TABLE IF NOT EXISTS inventory(
                path TEXT PRIMARY KEY, root TEXT, source TEXT, marker TEXT, stamp TEXT,
                changed REAL, workspace TEXT, info TEXT)""")
            for row in conn.execute("SELECT * FROM inventory ORDER BY path"):
                path, root = Path(row[0]), Path(row[1])
                if locations.get(root) != row[2] or not discovery.allowed(path, root, settings):
                    continue
                # Preserve search terms across upgrades, including mixed snapshots
                # while an older instance still updates individual rows. Retaining
                # the old stamp forces a full profile rebuild on the next refresh.
                version, _, rest = row[4].partition(":")
                if version not in {"2", "3", str(VERSION)} or not rest.startswith(f"{settings.get('metadata', True)}:"):
                    continue
                try:
                    fields = json.loads(row[7])
                    if version != str(VERSION):
                        fields = {k: v for k, v in fields.items() if k in LEGACY_FIELDS}
                    info = metadata.Metadata(**{k: tuple(v) if isinstance(v, list) else v for k, v in fields.items()})
                    records[path] = Record(root, *row[2:7], info)
                except (ValueError, TypeError, AttributeError):
                    continue  # a damaged cache entry is rebuilt on the next pass
        self.catalog = projects.Catalog(records, settings)

    def refresh(self):
        """Reconcile additions, moves and deletions. Parse only changed metadata."""
        with self.lock:
            locations = discovery.roots(self.settings)
            before = self.catalog.records
            records, changed = {}, []
            self.reparsed = 0
            rich = self.settings.get("metadata", True)
            for item in discovery.discover(self.settings, locations, self.stop.is_set):
                old = before.get(item.path)
                stamp = f"{VERSION}:{rich}:{item.marker}:{item.stamp}"
                if old and old.stamp == stamp:
                    info = old.info
                elif rich:
                    info = metadata.extract(item)
                    self.reparsed += 1
                else:
                    info = metadata.Metadata()
                row = Record(item.root, item.source, item.marker, stamp, item.changed, item.workspace, info)
                records[item.path] = row
                if row != old:
                    changed.append((str(item.path), str(row.root), row.source, row.marker, stamp,
                                    row.changed, row.workspace, json.dumps(asdict(info))))
            if self.stop.is_set():
                return
            # Only publish after the transaction succeeds. A caller never sees half a scan.
            with closing(sqlite3.connect(self.db)) as conn, conn:
                paths = {str(p) for p in records}
                removed = [(p,) for p, in conn.execute("SELECT path FROM inventory") if p not in paths]
                if removed:
                    conn.executemany("DELETE FROM inventory WHERE path=?", removed)
                    conn.executemany("DELETE FROM embeddings WHERE path=?", removed)
                if changed:
                    conn.executemany("INSERT OR REPLACE INTO inventory VALUES (?,?,?,?,?,?,?,?)", changed)
            if records != before:
                self.catalog = projects.Catalog(records, self.settings)
            self.error = ""
            self.ready.set()

    def available(self, path: Path) -> bool:
        """Cached paths are hints. Verify the selected target again before launching."""
        record = self.catalog.records.get(path)
        if not record or not discovery.allowed(path, record.root, self.settings):
            return False
        cursor = path
        while discovery.plain(cursor, True):
            if cursor == record.root:
                name = record.marker
                if name != ".git" and (not discovery.marker(name.lower()) or Path(name).name != name):
                    return False
                return discovery.plain(path / name, name == ".git")
            cursor = cursor.parent
        return False

    def start(self):
        self.worker = threading.Thread(target=self._loop, name="project-inventory", daemon=True)
        self.worker.start()

    def clear(self):
        with self.lock, closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("DELETE FROM inventory")
            conn.execute("DELETE FROM embeddings")
            self.catalog = projects.Catalog({}, self.settings)

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join(timeout=3)

    def _loop(self):
        interval = max(2, int(self.settings.get("refresh_seconds", 90)))
        watch = _Notifications()
        try:
            while not self.stop.is_set():
                try:
                    watch.update(discovery.roots(self.settings))
                    self.refresh()
                    if self.indexer:
                        self.indexer.prepare(self)
                except (OSError, ValueError, sqlite3.Error) as exc:
                    self.error = str(exc)
                    print(f"[inventory] Keeping last snapshot: {exc}")
                deadline = time.monotonic() + interval
                while not self.stop.wait(0.5):
                    if time.monotonic() >= deadline:
                        break
                    if watch.changed():
                        self.stop.wait(2)  # coalesce bursts of checkout and build activity
                        break
        finally:
            watch.close()


class _Notifications:
    """Windows directory notifications, with periodic reconciliation on every platform."""
    def __init__(self):
        self.handles = {}
        if os.name == "nt":
            from ctypes import wintypes as w
            self.api = ctypes.WinDLL("kernel32")
            self.api.FindFirstChangeNotificationW.argtypes = (w.LPCWSTR, w.BOOL, w.DWORD)
            self.api.FindFirstChangeNotificationW.restype = w.HANDLE
            self.api.FindNextChangeNotification.argtypes = (w.HANDLE,)
            self.api.FindCloseChangeNotification.argtypes = (w.HANDLE,)
            self.api.WaitForSingleObject.argtypes = (w.HANDLE, w.DWORD)

    def update(self, locations):
        if os.name != "nt":
            return
        for path in list(self.handles):
            if path not in locations or not discovery.plain(path, True):
                self.api.FindCloseChangeNotification(self.handles.pop(path))
        for path in locations:
            if path in self.handles or not discovery.plain(path, True):
                continue
            # File names, directory names and writes. Refreshes only write actual changes.
            handle = self.api.FindFirstChangeNotificationW(str(path), True, 0x13)
            if handle and handle != ctypes.c_void_p(-1).value:
                self.handles[path] = handle

    def changed(self):
        dirty = False
        for path, handle in list(self.handles.items()):
            result = self.api.WaitForSingleObject(handle, 0)
            if result != 258:  # WAIT_TIMEOUT
                dirty = True
                if result != 0 or not self.api.FindNextChangeNotification(handle):
                    self.api.FindCloseChangeNotification(self.handles.pop(path))
        return dirty

    def close(self):
        for handle in self.handles.values():
            self.api.FindCloseChangeNotification(handle)
        self.handles.clear()
