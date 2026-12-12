"""播放线程专属的 PCM 设备、音频输出与回报时钟。"""

from __future__ import annotations

import logging
import time
import numpy as np
from PySide6.QtCore import QIODevice, QObject, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices


# ------------------------------------------------------------------- 播放
class _PCMDevice(QIODevice):
    """把预渲染好的 int16 PCM 喂给 QAudioSink。

    注意：readData 的 maxlen 单位是**字节**，所以内部用扁平字节视图切片，
    否则会把「帧数」当「字节数」，一帧 4 字节 -> 实际吐出 4 倍数据。
    """

    def __init__(self, buf: np.ndarray, parent=None):
        super().__init__(parent)
        self._buf = np.ascontiguousarray(buf)
        self._data = memoryview(self._buf).cast("B")     # 扁平字节视图（零拷贝）
        self._nbytes = len(self._data)
        self._pos = 0

    def set_pos(self, byte_pos: int) -> None:
        self._pos = max(0, min(self._nbytes, int(byte_pos)))

    def readData(self, maxlen: int) -> bytes:
        maxlen = int(maxlen)
        if maxlen <= 0:
            return b""
        maxlen -= maxlen % 4
        end = min(self._nbytes, self._pos + maxlen)
        chunk = bytes(self._data[self._pos:end])
        self._pos = end
        return chunk

    def writeData(self, data) -> int:  # noqa: N802
        return 0

    def bytesAvailable(self) -> int:  # noqa: N802
        return self._nbytes - self._pos + super().bytesAvailable()

    def isSequential(self) -> bool:  # noqa: N802
        return True

    def atEnd(self) -> bool:  # noqa: N802
        return self._pos >= self._nbytes


def _sink_is_idle(sink) -> bool:
    """判断 QAudioSink 是否处于 Idle。

    坑：PySide6 6.11 里 `QAudio.State` 与 `QtAudio.State` 是两个**不同的枚举类**，
    值一样但 `QAudio.State.IdleState == sink.state()` 永远为 False
    （QAudioSink.state() 返回的是 QtAudio.State）。所以按枚举名比较。
    """
    try:
        st = sink.state()
    except Exception:
        return False
    name = getattr(st, "name", None)
    if name is not None:
        return name == "IdleState"
    return str(st).endswith("IdleState")


class _PlaybackWorker(QObject):
    """独立线程里的播放器：只负责把 PCM 喂给 QAudioSink 并回报位置。"""

    tick = Signal(float, float, int)    # 位置、时钟、播放代次
    stateChanged = Signal(bool, int)
    finished = Signal(int)
    failed = Signal(str, int)

    def __init__(self):
        super().__init__()
        self._play_id = 0
        self._sink = None
        self._device = None
        self._timer = None
        self._pcm = None
        self._sr = 48000
        self._rate = 1.0
        self._duration_ms = 0.0
        self._seek_ms = 0.0
        self._volume = 0.85
        self._auto_latency_ms = 0.0
        self._playing = False
        self.underruns = 0

    # ------------------------------------------------------------- 控制
    def _ensure_sink(self) -> QAudioSink:
        """sink 复用：每次重新创建会让 Windows 音频后端重新初始化，
        实测第二次播放要多花 ~0.5 秒才出声（表现为开头半秒没声、进度不动）。"""
        if self._sink is not None:
            return self._sink
        dev = QMediaDevices.defaultAudioOutput()
        if dev is None or dev.isNull():
            raise RuntimeError("没有可用的音频输出设备")
        fmt = QAudioFormat()
        fmt.setSampleRate(self._sr)
        fmt.setChannelCount(2)
        fmt.setSampleFormat(QAudioFormat.Int16)
        sink = QAudioSink(dev, fmt)
        bytes_per_sec = self._sr * 4
        # 150ms 缓冲：界面偶尔卡半秒也不会让声卡饿死；延迟由 _auto_latency_ms 补掉
        buf_bytes = int(bytes_per_sec * 0.15)
        sink.setBufferSize(buf_bytes)
        self._auto_latency_ms = buf_bytes / bytes_per_sec * 1000.0
        self._sink = sink
        return sink

    @Slot(object, float, float, float, int, float, int)
    def start_play(self, pcm, seek_ms: float, rate: float, duration_ms: float,
                   sr: int, volume: float, play_id: int) -> None:
        self._teardown()
        self._play_id = play_id
        self._pcm = pcm
        self._rate = max(0.01, float(rate))
        self._duration_ms = float(duration_ms)
        self._seek_ms = float(seek_ms)
        self._volume = float(volume)
        if int(sr) != self._sr:                 # 采样率变了才需要重建
            self._sr = int(sr)
            self._drop_sink()
        try:
            sink = self._ensure_sink()
            sink.setVolume(self._volume)
            self._device = _PCMDevice(pcm)
            byte = int(self._seek_ms / 1000.0 * (self._sr / self._rate) * 4)
            byte -= byte % 4
            self._device.set_pos(byte)
            self._device.open(QIODevice.ReadOnly)
            sink.start(self._device)
        except Exception as exc:
            self._teardown()
            self.stateChanged.emit(False, self._play_id)
            self.failed.emit(str(exc), self._play_id)
            return
        self._playing = True
        if self._timer is None:
            self._timer = QTimer(self)          # 在本线程里创建
            self._timer.setInterval(30)
            self._timer.timeout.connect(self._on_tick)
        self._timer.start()
        self.stateChanged.emit(True, self._play_id)

    @Slot()
    def stop_play(self) -> None:
        if self._playing:
            self.tick.emit(self._position(), time.perf_counter(), self._play_id)
        self._teardown()
        self.stateChanged.emit(False, self._play_id)

    @Slot(float)
    def set_volume(self, v: float) -> None:
        self._volume = max(0.0, min(1.0, float(v)))
        if self._sink is not None:
            self._sink.setVolume(self._volume)

    # ------------------------------------------------------------- 内部
    def _position(self) -> float:
        if self._sink is None:
            return self._seek_ms
        elapsed = self._sink.processedUSecs() / 1000.0 - self._auto_latency_ms
        return self._seek_ms + max(0.0, elapsed) * self._rate

    def _on_tick(self) -> None:
        if not self._playing or self._sink is None:
            return
        # 结束判定必须看「设备是否喂完 + 缓冲是否放完」：
        # 位置里减掉了缓冲延迟，靠 pos >= duration 是永远到不了的（差一个缓冲时长）
        drained = False
        idle = False
        try:
            drained = self._device is not None and self._device.atEnd()
            idle = _sink_is_idle(self._sink)
        except Exception:
            drained, idle = False, False
        if drained and idle:
            self.tick.emit(self._duration_ms, time.perf_counter(), self._play_id)
            self._teardown()
            self.stateChanged.emit(False, self._play_id)
            self.finished.emit(self._play_id)
            return
        if idle and not drained:
            self.underruns += 1            # 还没喂完就 Idle = 声卡被饿到了
        self.tick.emit(self._position(), time.perf_counter(), self._play_id)

    def _teardown(self) -> None:
        self._playing = False
        if self._timer is not None:
            self._timer.stop()
        if self._sink is not None:
            try:
                self._sink.stop()               # 只停，不销毁：下次播放直接复用
            except Exception as exc:
                logging.warning("停止音频输出失败：%s", exc)
        if self._device is not None:
            try:
                self._device.close()
            except Exception as exc:
                logging.warning("关闭音频设备失败：%s", exc)
            self._device.deleteLater()
            self._device = None

    def _drop_sink(self) -> None:
        if self._sink is not None:
            try:
                self._sink.stop()
            except Exception as exc:
                logging.warning("释放旧音频输出失败：%s", exc)
            self._sink.deleteLater()
            self._sink = None
