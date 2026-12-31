"""One cancellable local request per turn, including the wait for response headers."""

import asyncio
from contextlib import aclosing

import httpx
import ollama

from .config import CONFIG

UNAVAILABLE = (OSError, httpx.HTTPError, ollama.ResponseError)


async def _read(request):
    # A dedicated connection lets us close this request without interrupting
    # the inventory indexer, another turn or a separate Ollama client.
    client = ollama.AsyncClient(host="http://127.0.0.1:11434", trust_env=False)
    try:
        async with aclosing(await request(client)) as chunks:
            parts = []
            async for chunk in chunks:
                if chunk.done_reason == "length":
                    return ""
                parts.append(chunk.message.content or "")
            return "".join(parts)
    finally:
        await client.close()


async def interruptible(operation, cancel, budget):
    """Cancel even while waiting for HTTP headers or prompt processing."""
    if cancel.is_set():
        return None
    task = asyncio.create_task(operation())
    try:
        async with asyncio.timeout(budget):
            while not cancel.is_set():
                done, _ = await asyncio.wait([task], timeout=0.015)
                if done:
                    return task.result() if not cancel.is_set() else None
            return None
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def complete(client, request, cancel, *, budget=None):
    """Production uses async I/O. Preserve synchronous injected clients for offline replays."""
    if cancel.is_set():
        return ""
    if client is None:
        return (
            asyncio.run(
                interruptible(
                    lambda: _read(request), cancel, budget or CONFIG["llm"].get("timeout_seconds", 15)
                )
            )
            or ""
        )
    chunks = request(client)
    try:
        parts = []
        for chunk in chunks:
            if cancel.is_set() or getattr(chunk, "done_reason", None) == "length":
                return ""
            parts.append(chunk.message.content or "")
        return "".join(parts)
    finally:
        if hasattr(chunks, "close"):
            chunks.close()
