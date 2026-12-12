"""Project JSON writes use unique same-directory files. Only publish complete snapshots."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, SimpleQueue
from concurrent.futures import ThreadPoolExecutor


@contextmanager
def atomic_text(path):
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                      dir=os.path.dirname(os.path.abspath(path)), prefix=".rbar-")
    try:
        with tmp:
            yield tmp
        os.replace(tmp.name, path)
    finally:
        try:
            Path(tmp.name).unlink(missing_ok=True)
        except OSError as exc:
            logging.warning("清理临时文件失败 %s：%s", tmp.name, exc)


def write_json(path, data, *, indent=2):
    with atomic_text(path) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=indent, allow_nan=False)


class AutosaveWriter:
    """One queue per window. A save barrier drains earlier writes before manual cleanup."""

    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="autosave")
        self._last = None
        self._errors = SimpleQueue()

    def submit(self, path, data):
        self._last = self._pool.submit(self._write, path, data)

    def _write(self, path, data):
        try:
            write_json(path, data)
        except Exception as exc:
            logging.exception("自动保存失败: %s", path)
            self._errors.put(str(exc))

    def take_error(self):
        try:
            return self._errors.get_nowait()
        except Empty:
            return None

    def flush(self):
        if self._last is not None:
            self._last.result()

    def close(self):
        self._pool.shutdown(wait=True)
