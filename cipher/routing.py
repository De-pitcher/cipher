"""Local operation retrieval. Shadow results never enter the conversation or dispatch path."""

import asyncio
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import ollama

from .config import ROOT
from .inference import interruptible
from .retrieval import OFFLINE, unit

MODEL = "all-minilm:22m"
EXAMPLES = Path(__file__).with_name("route_examples.json")


class Router:
    def __init__(self, cache=ROOT / ".cipher"):
        self.cache = cache
        self.labels = ()
        self.centers = None
        self.retry = 0

    async def _prepare(self, client):
        raw = EXAMPLES.read_bytes()
        examples = json.loads(raw)
        installed = await client.list()
        local = next((m for m in installed.models if m.model == MODEL and m.size > 1_000_000), None)
        if local is None:
            raise ValueError("MiniLM is not installed")
        revision = hashlib.sha256(raw + local.digest.encode()).hexdigest()[:20]
        filename = self.cache / f"routes-{revision}.npy"
        self.labels = tuple(examples)
        try:
            saved = np.load(filename, allow_pickle=False)
            if saved.shape == (len(examples), 384) and np.isfinite(saved).all():
                self.centers = saved
                return
        except (OSError, ValueError, EOFError):
            pass

        # Only the bundled examples go into preparation. Never persist queries.
        utterances = [s for group in examples.values() for s in group]
        batches = []
        for i in range(0, len(utterances), 16):
            batches.append(await self._embed(client, utterances[i : i + 16]))
        matrix = np.vstack(batches)
        offsets = np.cumsum([len(g) for g in examples.values()])[:-1]
        if len(matrix) != len(utterances):
            raise ValueError("Incomplete embedding response")
        self.centers = unit([part.mean(axis=0) for part in np.split(matrix, offsets)])
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            np.save(filename, self.centers, allow_pickle=False)
        except OSError:
            pass  # Keep the in-memory index when the cache is read-only.

    @staticmethod
    async def _embed(client, texts):
        result = await client.embed(model=MODEL, input=texts, keep_alive="15m", options={"num_thread": 2})
        vectors = unit(result.embeddings)
        if vectors.shape != (len(texts), 384) or not np.all(vectors.any(axis=1)):
            raise ValueError("Unexpected MiniLM response")
        return vectors

    def rank(self, vector):
        scores = self.centers @ vector
        return [(self.labels[i], float(scores[i])) for i in np.argsort(-scores, kind="stable")[:3]]

    async def _observe(self, words):
        client = ollama.AsyncClient(host="http://127.0.0.1:11434", trust_env=False)
        try:
            if self.centers is None:
                await self._prepare(client)
            start = time.perf_counter()
            (vector,) = await self._embed(client, [words])
            ranked = self.rank(vector)
            return ranked, (time.perf_counter() - start) * 1000
        finally:
            await client.close()

    def observe(self, words, cancel):
        if not words or len(words) > 240 or time.monotonic() < self.retry or cancel.is_set():
            return None
        try:
            return asyncio.run(
                interruptible(lambda: self._observe(words), cancel, 0.35 if self.centers is not None else 30)
            )
        except OFFLINE:
            self.retry = time.monotonic() + 60
            return None
