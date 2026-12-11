"""Tiny thread-safe pub/sub for Server-Sent Events + recent-event buffer for polling."""
import asyncio
import itertools
import json
import threading
from collections import deque

from app.db import now_iso

_subs: set[asyncio.Queue] = set()
_loop: asyncio.AbstractEventLoop | None = None
_recent = deque(maxlen=200)
_ids = itertools.count(1)
_lock = threading.Lock()


def bind_loop(loop):
    global _loop
    _loop = loop


def publish(kind: str, title: str, data: dict | None = None, level: str = "info", roles: list[str] | None = None):
    ev = {"id": next(_ids), "ts": now_iso(), "kind": kind, "title": title, "level": level,
          "roles": roles or ["all"], "data": data or {}}
    with _lock:
        _recent.append(ev)
    if _loop is not None:
        for q in list(_subs):
            try:
                _loop.call_soon_threadsafe(q.put_nowait, ev)
            except RuntimeError:
                pass
    return ev


def recent(after: int = 0) -> list[dict]:
    with _lock:
        return [e for e in _recent if e["id"] > after]


async def stream():
    q: asyncio.Queue = asyncio.Queue()
    _subs.add(q)
    try:
        yield "retry: 3000\n\n"
        while True:
            try:
                ev = await asyncio.wait_for(q.get(), timeout=20)
                yield f"id: {ev['id']}\nevent: {ev['kind']}\ndata: {json.dumps(ev, default=str)}\n\n"
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
    finally:
        _subs.discard(q)
