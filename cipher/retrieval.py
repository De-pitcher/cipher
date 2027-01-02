"""Optional local semantic recall. Never used to approve actions or resolve resource state."""
import sqlite3
import time
from contextlib import closing
from functools import lru_cache

import httpx
import numpy as np
import ollama

from . import metadata

VERSION = 2
OFFLINE = (OSError, httpx.HTTPError, ollama.ResponseError, ValueError, TypeError, AttributeError, IndexError)


def unit(vectors):
    array = np.asarray(vectors, dtype="<f4")
    if array.ndim != 2 or not np.isfinite(array).all():
        raise ValueError("Invalid local embedding")
    return array / np.maximum(np.linalg.norm(array, axis=1, keepdims=True), 1e-10)


class Search:
    def __init__(self, client, model, paths, matrix, threshold):
        self.client, self.model, self.paths = client, model, paths
        self.matrix, self.threshold = matrix, threshold
        self.retry = 0
        self.vector = lru_cache(maxsize=32)(self._query)

    def _query(self, text):
        if self.model.startswith("qwen3-embedding:"):
            text = "Instruct: Retrieve the software project matching this description.\nQuery: " + text
        return unit(self.client.embed(model=self.model, input=text, keep_alive="15m",
                                      options={"num_thread": 2}).embeddings)[0]

    def best(self, text):
        if time.monotonic() < self.retry or len(text) > 240:
            return None
        try:
            scores = self.matrix @ self.vector(text)
            i = int(scores.argmax())
            if scores[i] >= self.threshold:
                return self.paths[i]
        except OFFLINE:
            self.retry = time.monotonic() + 2
        return None


class Indexer:
    """Only derived vectors persist. Missing or slow models leave ordinary search available."""
    def __init__(self, config, client=None):
        self.model = config["model"]
        self.threshold = float(config.get("min_score", .28))
        self.client = client or ollama.Client(host="http://127.0.0.1:11434", timeout=12, trust_env=False)
        budget = .9 if self.model.startswith("qwen3-embedding:") else .35
        self.query = client or ollama.Client(host="http://127.0.0.1:11434", timeout=budget, trust_env=False)
        self.revision = ""
        self.status = "waiting"
        self.updated = 0
        self.retry = 0

    def prepare(self, inventory):
        catalog = inventory.catalog
        if not catalog.labels or time.monotonic() < self.retry:
            return
        try:
            if not self.revision:
                installed = self.client.list().models
                match = next((m for m in installed if m.model == self.model), None)
                if not match or "embedding" not in (self.client.show(self.model).capabilities or []):
                    raise ValueError(f"Local embedding model {self.model} unavailable")
                self.revision = f"{VERSION}:{match.digest}:"
            if catalog.semantic is None:
                self._build(inventory, catalog)
        except (sqlite3.Error, *OFFLINE) as exc:
            self.status = f"keyword search only ({type(exc).__name__})"
            self.retry = time.monotonic() + 60
            self.revision = ""

    def _build(self, inventory, catalog):
        paths = sorted(catalog.labels)
        vectors, missing = {}, []
        self.updated = 0
        with closing(sqlite3.connect(inventory.db)) as conn:
            stored = {k: (s, v) for k, s, v in conn.execute("SELECT path, stamp, vector FROM embeddings")}
            for p in paths:
                stamp = self.revision + catalog.records[p].stamp
                saved = stored.get(str(p))
                if saved and saved[0] == stamp and saved[1] and len(saved[1]) % 4 == 0:
                    vectors[p] = np.frombuffer(saved[1], dtype="<f4")
                else:
                    missing.append((p, stamp))
            for i in range(0, len(missing), 12):
                if inventory.stop.is_set() or inventory.catalog is not catalog:
                    return
                batch = missing[i:i+12]
                docs = []
                for p, _ in batch:
                    if not inventory.available(p):
                        return
                    info = catalog.records[p].info
                    prose = metadata.introduction(p) or info.purpose or " ".join(info.keywords)
                    docs.append(f"{catalog.labels[p].name}. {info.hint}. {info.variant} {info.kind}. {prose}"[:450])
                self.status = f"embedding {i} of {len(missing)}"
                result = self.client.embed(model=self.model, input=docs, keep_alive="15m", options={"num_thread": 2})
                rows = []
                for (p, stamp), v in zip(batch, unit(result.embeddings), strict=True):
                    vectors[p] = v
                    rows.append((str(p), stamp, v.tobytes()))
                with conn:
                    conn.executemany("INSERT OR REPLACE INTO embeddings VALUES (?,?,?)", rows)
                self.updated += len(rows)
        if not missing and self.query is not self.client:
            # A warm SQLite cache can outlive an unloaded Ollama model.
            # Pay cold-start latency on the indexing worker, not on a spoken query.
            self.client.embed(model=self.model, input="project", keep_alive="15m", options={"num_thread": 2})
        matrix = unit([vectors[p] for p in paths])
        catalog.semantic = Search(self.query, self.model, paths, matrix, self.threshold)
        self.status = f"{self.model} ready, {len(paths)} vectors, {self.updated} updated"
