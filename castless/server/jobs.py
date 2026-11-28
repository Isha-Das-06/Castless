"""Background work. Threads, not processes (Open3D + spawn on Windows is a mess).

* ``LatestWinsWorker``: one geometry thread. At most one request runs and one waits; a new request
  replaces the waiting one (latest-wins coalescing, plan section 5.4).
* ``JobRunner``: a second thread for long jobs (scan processing, final exports), FIFO.
"""
from __future__ import annotations

import logging
import queue
import threading
import traceback
from typing import Any, Callable

log = logging.getLogger("castless.jobs")


class LatestWinsWorker:
    def __init__(self, handle: Callable[[Any], None], name: str = "geometry"):
        self._handle = handle
        self._pending: Any = None
        self._cv = threading.Condition()
        self._busy = False
        self._stop = False
        self.processed: list[Any] = []
        self.dropped = 0
        self._t = threading.Thread(target=self._run, name=name, daemon=True)
        self._t.start()

    def submit(self, item: Any) -> None:
        with self._cv:
            if self._pending is not None:
                self.dropped += 1
            self._pending = item
            self._cv.notify()

    def _run(self) -> None:
        while True:
            with self._cv:
                while self._pending is None and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                item, self._pending = self._pending, None
                self._busy = True
            try:
                self._handle(item)
                self.processed.append(item)
            except Exception:  # keep the worker alive
                log.error("geometry job failed:\n%s", traceback.format_exc())
            finally:
                with self._cv:
                    self._busy = False
                    self._cv.notify_all()

    def idle(self, timeout: float = 30.0) -> bool:
        with self._cv:
            return self._cv.wait_for(lambda: self._pending is None and not self._busy, timeout)

    def stop(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify_all()


class JobRunner:
    def __init__(self, name: str = "jobs"):
        self._q: queue.Queue = queue.Queue()
        self._active = 0
        self._lock = threading.Lock()
        self._t = threading.Thread(target=self._run, name=name, daemon=True)
        self._t.start()

    def submit(self, fn: Callable[[], None], on_error: Callable[[BaseException], None] | None = None) -> None:
        with self._lock:
            self._active += 1
        self._q.put((fn, on_error))

    def _run(self) -> None:
        while True:
            fn, on_error = self._q.get()
            try:
                fn()
            except Exception as e:
                log.error("job failed:\n%s", traceback.format_exc())
                if on_error:
                    try:
                        on_error(e)
                    except Exception:
                        log.error("error handler failed:\n%s", traceback.format_exc())
            finally:
                with self._lock:
                    self._active -= 1

    def idle(self) -> bool:
        with self._lock:
            return self._active == 0
