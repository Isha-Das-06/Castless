"""WebSocket hub: one ordered outgoing queue, broadcast to every client, everything logged.

Every outgoing JSON message gets ``{v:1, sid, seq}`` stamped and is appended to
``data/sessions/{sid}/ws_log.jsonl`` as ``{"t": seconds_since_log_start, "msg": {...}}``. Binary point
frames are written to ``ws_bin/{seq:06d}.bin`` and logged as ``{"t", "bin": "ws_bin/....bin"}``. Copying a
session folder into ``frontend/public/demo/<name>/`` turns the log into the frontend's replay fixture.

``send`` is safe to call from any thread; a single sender task drains the queue so order is kept.
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path

from fastapi import WebSocket
from pydantic import BaseModel

from castless.core import types as T


class Hub:
    MAX_CLIENTS = 8
    SEND_TIMEOUT_S = 2.0
    QUEUE_MAX = 512

    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue | None = None
        self._sender: asyncio.Task | None = None
        self._seq = 0
        self._lock = threading.Lock()
        self.sid = ""
        self.log_dir: Path | None = None
        self._t0 = time.monotonic()
        self.sent: list[dict] = []  # last messages, for tests and debugging
        self.keep_sent = 500

    # ------------------------------------------------------------ session log

    def set_session(self, sid: str, folder: Path) -> None:
        with self._lock:
            self.sid = sid
            self.log_dir = Path(folder)
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self._t0 = time.monotonic()

    def _log(self, entry: dict) -> None:
        if self.log_dir is None:
            return
        with open(self.log_dir / "ws_log.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    # ------------------------------------------------------------ sending

    def stamp(self, msg: BaseModel) -> dict:
        with self._lock:
            self._seq += 1
            seq = self._seq
            d = T.dump(msg.model_copy(update={"seq": seq, "sid": self.sid}))
            self._log({"t": round(time.monotonic() - self._t0, 3), "msg": d})
            self.sent.append(d)
            if len(self.sent) > self.keep_sent:
                del self.sent[: len(self.sent) - self.keep_sent]
        return d

    def send(self, msg: BaseModel) -> dict:
        d = self.stamp(msg)
        self._enqueue(("text", json.dumps(d)))
        return d

    def send_binary(self, data: bytes, log: bool = True) -> None:
        if log and self.log_dir is not None:
            with self._lock:
                self._seq += 1
                name = f"ws_bin/{self._seq:06d}.bin"
                p = self.log_dir / name
                p.parent.mkdir(exist_ok=True)
                p.write_bytes(data)
                self._log({"t": round(time.monotonic() - self._t0, 3), "bin": name})
        self._enqueue(("bytes", data))

    def _enqueue(self, item) -> None:
        loop, q = self.loop, self.queue
        if loop is None or q is None or not self.clients:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._put(item)
        else:
            try:
                loop.call_soon_threadsafe(self._put, item)
            except RuntimeError:  # loop closed
                pass

    def _put(self, item) -> None:
        """Bounded: when full, binary point frames are dropped first (they are snapshots)."""
        q = self.queue
        if q is None:
            return
        if q.full():
            if item[0] == "bytes":
                return
            kept = [x for x in list(q._queue) if x[0] != "bytes"]  # type: ignore[attr-defined]
            q._queue.clear()  # type: ignore[attr-defined]
            for x in kept[-(q.maxsize - 1):]:
                q._queue.append(x)  # type: ignore[attr-defined]
        q.put_nowait(item)

    async def _drain(self) -> None:
        assert self.queue is not None
        while True:
            kind, data = await self.queue.get()
            dead = []
            for ws in list(self.clients):
                try:  # a client that stops reading must not stall everyone else
                    if kind == "text":
                        await asyncio.wait_for(ws.send_text(data), self.SEND_TIMEOUT_S)
                    else:
                        await asyncio.wait_for(ws.send_bytes(data), self.SEND_TIMEOUT_S)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.clients.discard(ws)
                try:
                    await ws.close(code=1011)
                except Exception:
                    pass

    async def attach(self, ws: WebSocket) -> None:
        loop = asyncio.get_running_loop()
        if self.loop is not loop or self._sender is None or self._sender.done():
            self.loop = loop
            self.queue = asyncio.Queue(maxsize=self.QUEUE_MAX)
            self._sender = loop.create_task(self._drain())
        self.clients.add(ws)

    def detach(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    SNAPSHOT_TYPES = ("scan.status", "scan.coverage", "scan.done", "landmarks", "design.ready", "compare.result",
                      "timeline", "outputs.ready", "stickers.detected")

    def snapshot(self) -> list[dict]:
        """Latest state-bearing messages (per scan where it matters), for a client that (re)connects."""
        latest: dict[tuple, dict] = {}
        with self._lock:
            for d in self.sent:
                t = d.get("type")
                if t not in self.SNAPSHOT_TYPES:
                    continue
                if t == "design.ready":
                    # the newest splint, and the newest print-quality one (AR / Outputs use it); sorted
                    # by seq below, so the newest overall is always the one a reloaded page shows
                    key = (t, d.get("quality") == "final")
                else:
                    key = (t, d.get("scan_id", ""))
                latest[key] = d
        return sorted(latest.values(), key=lambda d: d["seq"])

    def last(self, type_: str) -> dict | None:
        for d in reversed(self.sent):
            if d.get("type") == type_:
                return d
        return None
