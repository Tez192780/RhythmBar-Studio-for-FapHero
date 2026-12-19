"""一次导出独占一份工程快照与取消标志，不读取可变的编辑器状态。"""
from __future__ import annotations

import copy
import threading

from ..exporter import export_video
from ..model import Project, UndoStack
from .tasks import Task


class ExportJob(Task):
    def __init__(self, project: Project, ffmpeg: str, duration_ms: float, parent=None):
        snapshot = copy.deepcopy(project, {id(project.undo_stack): UndoStack()})
        stop = threading.Event()

        def encode():
            return export_video(snapshot, snapshot.export.output, ffmpeg=ffmpeg,
                                progress=self.progress.emit, is_cancelled=stop.is_set,
                                audio_duration_ms=duration_ms)

        super().__init__(encode, parent=parent)
        self._stop = stop
        self.open_after = snapshot.export.open_after

    def request_stop(self) -> None:
        # 用户取消仍需投递 cancelled 结果，让窗口释放进度框和光标。
        self._stop.set()

    def cancel(self) -> None:
        # 退出应用时同时停止编码并禁止再投递界面回调。
        self.request_stop()
        super().cancel()
