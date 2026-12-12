"""音频控制器：准备 PCM，协调播放线程和主线程时钟。"""

from __future__ import annotations

import logging
import time
import numpy as np
from PySide6.QtCore import QObject, QThread, Signal
from .decoder import DEFAULT_SR, decode_audio
from .mixer import resample_pcm, mix_metronome
from .device import _PlaybackWorker


class AudioEngine(QObject):
    """音频播放：位置精确、可变速、可加节拍器、可校准延迟。

    真正的 QAudioSink 跑在独立线程（_PlaybackWorker）里 —— Windows 音频后端
    会周期性占用「创建 sink 的那条线程」，留在主线程会让界面每隔几秒卡一下。
    """

    stateChanged = Signal(bool)     # 是否正在播放
    finished = Signal()
    # 投给 worker 线程的命令（跨线程自动排队）
    _cmdPlay = Signal(object, float, float, float, int, float, int)
    error = Signal(str)
    _cmdStop = Signal()
    _cmdVolume = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sr = DEFAULT_SR
        self.samples: np.ndarray | None = None      # float32 (n,2)
        self.path = ""
        self.duration_ms = 0.0
        self._pcm = np.zeros((0, 2), dtype=np.int16)   # 预渲染（含变速/节拍器）
        self._play_id = 0
        self._pcm_task = None
        self._resume = False
        self._rate = 1.0
        self._metronome = False
        self._beats_ms: list[float] = []
        self._volume = 0.85
        self._playing = False
        self._seek_ms = 0.0
        self._latency_ms = 0.0
        self._pos_at = 0.0
        self._pos_clock = 0.0

        # ---- 播放放到独立线程：Windows 音频后端会占用「创建 sink 的那条线程」，
        #      放在主线程里界面每隔几秒就会卡一下（实测 30~180ms）。
        self._thread = QThread(self)
        self._worker = _PlaybackWorker()
        self._worker.moveToThread(self._thread)
        self._thread.start()
        self._cmdPlay.connect(self._worker.start_play)
        self._cmdStop.connect(self._worker.stop_play)
        self._cmdVolume.connect(self._worker.set_volume)
        self._worker.tick.connect(self._on_worker_tick)
        self._worker.stateChanged.connect(self._on_worker_state)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.failed.connect(self._on_worker_failed)

    @property
    def underruns(self) -> int:
        """音频欠载次数（worker 线程统计，只读）。"""
        return getattr(self._worker, "underruns", 0)

    # ------------------------------------------------------------- 载入
    def load(self, path: str, ffmpeg: str = "") -> None:
        self.stop()
        samples, sr = decode_audio(path, DEFAULT_SR, ffmpeg or None)
        self.samples = samples
        self.sr = sr
        self.path = path
        self.duration_ms = samples.shape[0] * 1000.0 / sr
        self._rebuild()

    @property
    def seek_position_ms(self) -> float:
        return self._seek_ms

    def begin_mix(self, path: str, size: int, sr: int, position_ms: float) -> None:
        """立即发布新时间范围；旧 PCM 不可在异步混音期间继续播放。"""
        self.clear()
        self.seek(position_ms)
        self.duration_ms = size * 1000.0 / sr
        self.sr = sr
        self.path = path

    def install_mix(self, samples: np.ndarray) -> None:
        self.samples = samples
        self._rebuild()

    def clear(self) -> None:
        self._play_id += 1
        if self._pcm_task is not None:
            self._pcm_task.cancel()
            self._pcm_task = None
        self.stop()
        self.samples = None
        self.path = ""
        self.duration_ms = 0.0
        self._pcm = np.zeros((0, 2), dtype=np.int16)
        # 换工程时位置必须回到 0：否则新工程会沿用旧工程的当前时间
        self._seek_ms = 0.0
        self._pos_at = 0.0
        self._pos_clock = 0.0

    # ------------------------------------------------------------- 预渲染
    def _resample(self) -> np.ndarray:
        return resample_pcm(self.samples, self._rate)

    def _rebuild(self) -> None:
        if self._pcm_task is not None:
            self._pcm_task.cancel()
            self._pcm_task = None
        self._pcm = np.empty((0, 2), dtype=np.int16)
        if self.samples is None:
            return
        from ..tasks import Task
        src, rate, sr = self.samples, self._rate, self.sr
        beats = tuple(self._beats_ms) if self._metronome else ()
        if self._playing:
            self.pause()
            self._resume = True

        def prepare(is_cancelled):
            pcm = resample_pcm(src, rate, is_cancelled)
            if beats and not is_cancelled():
                mix_metronome(pcm, sr, rate, beats)
            return pcm

        def ready(pcm):
            self._pcm_task = None
            self._pcm = pcm
            if self._resume:
                self._resume = False
                self.play(self._seek_ms)

        def failed(message):
            self._pcm_task = None
            self._resume = False
            self.error.emit(message)

        self._pcm_task = Task(prepare, parent=self, cancellable=True)
        self._pcm_task.done.connect(ready)
        self._pcm_task.failed.connect(failed)
        self._pcm_task.start()

    # ------------------------------------------------------------- 设置
    def set_beats(self, beats_ms: list[float]) -> None:
        beats = list(beats_ms)
        if beats == self._beats_ms:      # 音符编辑通常不改节拍，避免每次全量重建 PCM
            return
        self._beats_ms = beats
        if self._metronome:
            self._rebuild()

    def set_metronome(self, on: bool) -> None:
        if on == self._metronome:
            return
        self._metronome = bool(on)
        was = self._playing
        pos = self.position_ms()
        self._rebuild()
        if was:
            self.play(pos)

    def set_rate(self, rate: float) -> None:
        rate = max(0.25, min(2.0, float(rate)))
        if abs(rate - self._rate) < 1e-6:
            return
        was = self._playing
        pos = self.position_ms()
        self._rate = rate
        self._rebuild()
        if was:
            self.play(pos)

    @property
    def rate(self) -> float:
        return self._rate

    def set_volume(self, v: float) -> None:
        self._volume = max(0.0, min(1.0, float(v)))
        self._cmdVolume.emit(self._volume)

    def set_latency_ms(self, ms: float) -> None:
        self._latency_ms = float(ms)

    @property
    def latency_ms(self) -> float:
        """用户手动校准量（毫秒）；主窗口在播放位置换算时使用。"""
        return self._latency_ms

    # ------------------------------------------------------------- 传输
    @property
    def play_pending(self) -> bool:
        return self._resume

    @property
    def playing(self) -> bool:
        return self._playing

    def play(self, start_ms: float | None = None) -> None:
        """开始播放。

        真正持有 QAudioSink 的是一根独立线程里的 worker ——
        Windows 音频后端会周期性占用「创建它的那条线程」，放在主线程里
        界面每隔几秒就会被它顶一下（实测 30~180ms），所以必须挪出去。
        """
        if start_ms is not None:
            self._seek_ms = max(0.0, min(self.duration_ms, float(start_ms)))
        if self._pcm.shape[0] == 0:
            self._resume = self._pcm_task is not None
            return
        self._playing = True
        self._pos_at = self._seek_ms
        self._pos_clock = time.perf_counter()
        self._play_id += 1
        self._cmdPlay.emit(self._pcm, float(self._seek_ms), float(self._rate),
                            float(self.duration_ms), int(self.sr), float(self._volume), self._play_id)
        self.stateChanged.emit(True)

    def pause(self) -> None:
        self._resume = False
        if not self._playing:
            return
        self._seek_ms = self.position_ms()
        self._stop_playback(emit=True)

    def stop(self, emit: bool = True) -> None:
        self._resume = False
        if not self._playing:
            if emit:
                pass
            return
        self._seek_ms = self.position_ms()
        self._stop_playback(emit=emit)

    def _stop_playback(self, emit: bool) -> None:
        self._playing = False
        self._play_id += 1
        self._cmdStop.emit()
        if emit:
            self.stateChanged.emit(False)

    def seek(self, ms: float) -> None:
        ms = max(0.0, float(ms))
        if self._playing:
            self.play(ms)
        else:
            self._seek_ms = ms

    def position_ms(self) -> float:
        """主线程自己推算位置（不跨线程问 sink），worker 每次 tick 再校准一次。"""
        if not self._playing:
            return self._seek_ms
        pos = self._pos_at + (time.perf_counter() - self._pos_clock) * 1000.0 * self._rate
        if pos >= self.duration_ms:
            return self.duration_ms
        return max(0.0, pos)

    # ------------------------------------------------------- worker 回调
    def _on_worker_tick(self, pos_ms: float, clock: float, play_id: int) -> None:
        if play_id != self._play_id:
            return
        self._pos_at = float(pos_ms)
        self._pos_clock = float(clock)

    def _on_worker_state(self, playing: bool, play_id: int) -> None:
        if play_id != self._play_id:
            return
        if not playing and self._playing:
            self._playing = False
            self.stateChanged.emit(False)

    def _on_worker_failed(self, message: str, play_id: int) -> None:
        if play_id == self._play_id:
            self.error.emit(message)

    def _on_worker_finished(self, play_id: int) -> None:
        if play_id != self._play_id:
            return
        self._seek_ms = self.duration_ms
        self._playing = False
        self.stateChanged.emit(False)
        self.finished.emit()

    def shutdown(self) -> None:
        """退出程序时收线程。

        坑：QThread 还在跑就被销毁，Qt 会直接 qFatal（Windows 上是 0xC0000409），
        表现是「关窗口时弹崩溃框」。所以退出前一定要 quit + wait。
        """
        if self._pcm_task is not None:
            self._pcm_task.cancel()
            self._pcm_task = None
        th, self._thread = getattr(self, "_thread", None), None
        if th is None:
            return
        try:
            self._cmdStop.emit()
        except Exception as exc:
            logging.warning("停止播放线程失败：%s", exc)
        try:
            th.quit()
            if not th.wait(2000):
                th.terminate()
                th.wait(500)
        except Exception as exc:
            logging.warning("回收播放线程失败：%s", exc)
