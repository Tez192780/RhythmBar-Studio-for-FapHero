"""Run work outside the GUI thread, deliver (or discard) results on the owner thread."""
from __future__ import annotations

import threading
import traceback
import time
from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot, Qt


class Task(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, float)
    _completed = Signal(object, str)

    def __init__(self, fn: Callable, *args, parent=None, cancellable=False, **kwargs):
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._thread: threading.Thread | None = None
        self._cancelled = threading.Event()
        if cancellable:
            self._kwargs['is_cancelled'] = self._cancelled.is_set
        self._completed.connect(self._deliver, Qt.QueuedConnection)

    def cancel(self):
        self._cancelled.set()

    def wait(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    @Slot(object, str)
    def _deliver(self, result, error):
        try:
            if not self._cancelled.is_set():
                if error:
                    self.failed.emit(error)
                else:
                    self.done.emit(result)
        finally:
            self.deleteLater()

    def start(self) -> 'Task':
        def runner():
            result, error = None, ''
            try:
                result = self._fn(*self._args, **self._kwargs)
            except Exception as exc:
                error = f'{exc}\n\n{traceback.format_exc(limit=3)}'
            finally:
                self._fn, self._args, self._kwargs = None, (), {}
            try:
                self._completed.emit(result, error)
            except RuntimeError:
                # The parent window was destroyed while this worker was finishing.
                return

        self._thread = threading.Thread(target=runner, daemon=True)
        self._thread.start()
        return self


class PipeWatch:
    """Interrupt a stalled pipe read/write; Popen.wait(timeout=...) alone cannot do that."""

    def __init__(self, proc, is_cancelled=None, timeout=120.0):
        self._proc = proc
        self._timeout = timeout
        self._stop = threading.Event()
        # Only Event.is_set is known to be safe on an extra thread. Other callbacks
        # are invoked by the frame loop, with their original call count/affinity.
        event = getattr(is_cancelled, "__self__", None)
        self._event = event if isinstance(event, threading.Event) else None
        self.timed_out = False
        self.touch()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def touch(self):
        self._deadline = time.monotonic() + self._timeout

    def _watch(self):
        while not self._stop.wait(0.25):
            self.timed_out = time.monotonic() > self._deadline
            if self.timed_out or (self._event and self._event.is_set()):
                if self._proc.poll() is None:
                    self._proc.kill()
                return

    def close(self):
        self._stop.set()
        self._thread.join()
