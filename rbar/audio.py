"""音频：ffmpeg 解码 -> numpy；Qt 低延迟播放（含节拍器/变速/延迟校准）；BPM 与起音检测。"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import time
from typing import Callable

import numpy as np
from PySide6.QtCore import QIODevice, QObject, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices

DEFAULT_SR = 48000

# 可执行文件名（提示文案/选择对话框用）：Windows 带 .exe，macOS/Linux 不带。
FFMPEG_NAME = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"


# --------------------------------------------------------------------- ffmpeg
def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    exe = FFMPEG_NAME
    candidates = [
        r"C:\Program Files\FFmpeg\bin\ffmpeg.exe",
        r"C:\Program Files (x86)\FFmpeg\bin\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        os.path.join(os.path.dirname(sys.executable), exe),  # 打包版同目录
        # macOS：Homebrew / MacPorts 常见安装位置。从 Finder 启动 .app 时
        # PATH 里没有 brew，只能靠固定路径兜底。
        "/opt/homebrew/bin/ffmpeg",                 # brew（Apple Silicon 默认）
        "/usr/local/bin/ffmpeg",                    # brew（Intel 默认）
        "/opt/homebrew/opt/ffmpeg/bin/ffmpeg",
        "/usr/local/opt/ffmpeg/bin/ffmpeg",
        "/opt/local/bin/ffmpeg",                    # MacPorts
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return ""


def find_ffprobe(ffmpeg: str = "") -> str:
    """找 ffprobe：优先用与给定 ffmpeg 同目录的那个。

    调用方有 settings.ffmpeg（用户手动指定）时必须传进来 —— 否则在
    “ffmpeg 不在 PATH、只在设置里指定”的机器上，视频探测会静默失败。
    """
    ff = ffmpeg or find_ffmpeg()
    if ff:
        probe = "ffprobe.exe" if ff.lower().endswith(".exe") else "ffprobe"
        p = os.path.join(os.path.dirname(ff), probe)
        if os.path.isfile(p):
            return p
    return shutil.which("ffprobe") or ""


def decode_audio(path: str, sr: int = DEFAULT_SR, ffmpeg: str | None = None, *, is_cancelled=None) -> tuple[np.ndarray, int]:
    """解码成 float32。返回 (samples, sr)，samples 形状 (n,) 单声道或 (n,2) 立体声。"""
    ff = ffmpeg or find_ffmpeg()
    if not ff:
        raise RuntimeError(f"找不到 {FFMPEG_NAME}，请在「设置」里指定路径")
    cmd = [
        ff, "-v", "error", "-nostdin", "-i", path,
        "-vn", "-sn", "-dn",
        "-f", "f32le", "-acodec", "pcm_f32le", "-ac", "2", "-ar", str(sr), "-",
    ]
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags) as proc:
        deadline = time.monotonic() + 1800
        try:
            while True:
                if is_cancelled and is_cancelled():
                    raise RuntimeError("已取消")
                if time.monotonic() >= deadline:
                    raise TimeoutError("音频解码超时")
                try:
                    raw, stderr = proc.communicate(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    if proc.returncode != 0:
        msg = stderr.decode("utf-8", "ignore").strip().splitlines()
        raise RuntimeError("音频解码失败：" + (msg[-1] if msg else "未知错误"))
    data = np.frombuffer(raw, dtype=np.float32)
    if data.size % 2:
        data = data[:-1]
    return data.reshape(-1, 2), sr


def audio_duration_ms(path: str, ffprobe: str | None = None) -> float:
    fp = ffprobe or find_ffprobe()
    if not fp:
        return 0.0
    try:
        out = subprocess.run(
            [fp, "-v", "error", "-show_entries", "format=duration", "-of",
             "default=nw=1:nk=1", path],
            capture_output=True, timeout=20, creationflags=0x08000000 if os.name == "nt" else 0,
        ).stdout.decode("utf-8", "ignore").strip()
        return float(out) * 1000.0
    except Exception:
        return 0.0


# ----------------------------------------------------------------- 波形峰值
def mono_view(samples: np.ndarray) -> np.ndarray:
    return samples.mean(axis=1) if samples.ndim > 1 else samples


def peaks(samples: np.ndarray, buckets: int) -> np.ndarray:
    """按桶取绝对值峰值，用于画波形。"""
    n = len(samples)
    buckets = max(1, int(buckets))
    if n == 0:
        return np.zeros(buckets, dtype=np.float32)
    buckets = min(n, buckets)
    edges = np.linspace(0, n, buckets + 1).astype(np.int64)
    out = np.empty(buckets, dtype=np.float32)
    step = max(1, 262144 * buckets // n)
    for i in range(0, buckets, step):
        stop = min(i + step, buckets)
        data = np.abs(mono_view(samples[edges[i]:edges[stop]]))
        out[i:stop] = np.maximum.reduceat(data, edges[i:stop] - edges[i])
    return out


def mix_clips(inputs, size, cache, buckets, *, is_cancelled):
    """Inputs are immutable source slices, never live project/Qt objects."""
    if not inputs:
        return None, None, {}
    _, offset, seg = inputs[0]
    reuse = len(inputs) == 1 and offset == 0 and len(seg) == size
    mix = seg if reuse else np.zeros((size, 2), dtype=np.float32)
    used = {}
    for key, pos, samples in inputs:
        if is_cancelled():
            raise RuntimeError("已取消")
        if not reuse:
            start, end = max(0, pos), min(size, pos + len(samples))
            if end > start:
                mix[start:end] += samples[start - pos:end - pos]
        if key not in used:
            used[key] = cache[key] if key in cache else peaks(samples, 3000)
    if not reuse:
        np.clip(mix, -1.0, 1.0, out=mix)
    return mix, peaks(mix, buckets), used


def rms(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


# ------------------------------------------------------------------ 频谱图
def _spectrum_colormap() -> list[int]:
    """深蓝 -> 青 -> 绿 -> 黄 -> 白的调色板（256 级，ARGB）。"""
    stops = [
        (0.00, (8, 10, 24)),
        (0.22, (24, 44, 120)),
        (0.42, (16, 130, 160)),
        (0.62, (40, 190, 120)),
        (0.80, (240, 210, 70)),
        (1.00, (255, 255, 245)),
    ]
    out: list[int] = []
    for i in range(256):
        t = i / 255.0
        for k in range(len(stops) - 1):
            t0, c0 = stops[k]
            t1, c1 = stops[k + 1]
            if t <= t1 or k == len(stops) - 2:
                f = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
                f = max(0.0, min(1.0, f))
                r = int(c0[0] + (c1[0] - c0[0]) * f)
                g = int(c0[1] + (c1[1] - c0[1]) * f)
                b = int(c0[2] + (c1[2] - c0[2]) * f)
                out.append(0xFF000000 | (r << 16) | (g << 8) | b)
                break
    return out


class Spectrogram:
    """整首歌的频谱图（行=频率，列=时间），用来对音/找音头。

    行序：第 0 行是最高频，直接贴到画面上就是「低频在下」。
    """

    def __init__(self, data: np.ndarray, frame_ms: float, f_min: float, f_max: float):
        self.data = data               # (bins, frames) uint8
        self.frame_ms = float(frame_ms)
        self.bins = int(data.shape[0])
        self.frames = int(data.shape[1])
        self.f_min = float(f_min)
        self.f_max = float(f_max)
        self._img = None
        self._ct = _spectrum_colormap()

    @property
    def duration_ms(self) -> float:
        return self.frames * self.frame_ms

    def image(self):
        """带调色板的 QImage（缓存，一次构建）。"""
        if self._img is None:
            d = np.ascontiguousarray(self.data)
            img = QImage(d.data, self.frames, self.bins, self.frames, QImage.Format_Indexed8)
            img.setColorTable(self._ct)
            self._img = (img, d)       # 保住 numpy 内存
        return self._img[0]

    def freq_labels(self) -> list[tuple[float, int]]:
        """给界面画刻度用：[(频率, 行号), ...]"""
        out = []
        f = 100.0
        while f < self.f_max:
            k = math.log(self.f_max / f) / math.log(self.f_max / self.f_min)
            row = int(round(k * (self.bins - 1)))
            if 0 <= row < self.bins:
                out.append((f, row))
            f *= 10 if f < 1000 else 10
        return out


def spectrogram(
    samples: np.ndarray,
    sr: int = DEFAULT_SR,
    n_fft: int = 2048,
    hop: int = 512,
    bins: int = 192,
    f_min: float = 35.0,
    f_max: float = 16000.0,
    dynamic_db: float = 72.0,
    progress: Callable[[int, int], None] | None = None,
) -> Spectrogram:
    """算整首歌的频谱图（对数频率轴）。大文件要一两秒，放到后台线程跑。"""
    mono = mono_view(samples).astype(np.float32, copy=False)
    if mono.size < n_fft:
        return Spectrogram(np.zeros((bins, 1), dtype=np.uint8), hop * 1000.0 / sr, f_min, f_max)
    win = np.hanning(n_fft).astype(np.float32)
    n_frames = 1 + (mono.size - n_fft) // hop
    nyq = sr / 2.0
    f_max = min(float(f_max), nyq * 0.98)
    f_min = max(5.0, min(float(f_min), f_max * 0.5))
    # 每个输出行覆盖的 FFT bin 区间（对数分布）
    k = np.arange(bins, dtype=np.float64)
    freqs = f_max * np.power(f_min / f_max, k / max(1, bins - 1))    # 行 0 = 最高频
    idx = np.clip(np.round(freqs / nyq * (n_fft // 2)).astype(np.int64), 0, n_fft // 2)
    order = np.argsort(idx)          # reduceat 需要递增索引，排序后记得放回原行序
    edges = idx[order]
    frames_db: list[np.ndarray] = []
    peak = 1e-9
    chunk = 2048
    offs = np.arange(n_fft)[None, :]
    for s in range(0, n_frames, chunk):
        e = min(n_frames, s + chunk)
        base = np.arange(s, e) * hop
        frames = mono[base[:, None] + offs] * win
        spec = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)
        np.maximum(spec, 1e-9, out=spec)
        vals = np.maximum.reduceat(spec, edges, axis=1)      # (frames, bins)
        agg = np.empty_like(vals)
        agg[:, order] = vals                                 # 还原成「行 0 = 高频」
        db = 20.0 * np.log10(agg)
        frames_db.append(db)
        peak = max(peak, float(db.max()))
        if progress is not None:
            progress(e, n_frames)
    all_db = np.concatenate(frames_db, axis=0).T      # (frames,bins) -> (bins,frames)
    all_db -= (peak - dynamic_db)
    np.clip(all_db, 0.0, dynamic_db, out=all_db)
    all_db *= (255.0 / dynamic_db)
    return Spectrogram(np.ascontiguousarray(all_db.astype(np.uint8)),
                       hop * 1000.0 / sr, f_min, f_max)


# --------------------------------------------------------------- 起音 / BPM
def onset_envelope(samples: np.ndarray, sr: int = DEFAULT_SR, hop: int = 512, n_fft: int = 1024) -> np.ndarray:
    """谱通量起音包络（每 hop 一个值）。"""
    mono = mono_view(samples).astype(np.float32, copy=False)
    if mono.size < n_fft:
        return np.zeros(1, dtype=np.float32)
    win = np.hanning(n_fft).astype(np.float32)
    n_frames = 1 + (mono.size - n_fft) // hop
    idx = np.arange(n_frames) * hop
    flux = np.zeros(n_frames, dtype=np.float32)
    prev = None
    chunk = 4096
    offset = np.arange(n_fft)[None, :]
    for s in range(0, n_frames, chunk):
        e = min(n_frames, s + chunk)
        frames = mono[idx[s:e, None] + offset] * win
        spec = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)
        if prev is None:
            # 第一帧没有前一帧可比，通量记 0
            d = np.diff(spec, axis=0)
            if d.size:
                flux[s + 1: e] = d.sum(axis=1)
        else:
            spec = np.vstack([prev[None, :], spec])
            d = np.diff(spec, axis=0)
            np.maximum(d, 0, out=d)
            flux[s:e] = d.sum(axis=1)
        prev = spec[-1]
    if flux.size:
        flux -= flux.min()
        m = flux.max()
        if m > 0:
            flux /= m
    return flux


def envelope_times(flux: np.ndarray, sr: int, hop: int) -> np.ndarray:
    return np.arange(flux.size, dtype=np.float64) * hop * 1000.0 / sr


def estimate_bpm(samples: np.ndarray, sr: int = DEFAULT_SR, hop: int = 512) -> tuple[float, float]:
    """返回 (bpm, 置信度 0..1)。自相关 + 梳状加权。"""
    flux = onset_envelope(samples, sr, hop)
    if flux.size < 16:
        return 0.0, 0.0
    x = flux - flux.mean()
    ac = np.correlate(x, x, mode="full")[x.size - 1:]
    if ac[0] <= 0:
        return 0.0, 0.0
    ac = ac / ac[0]
    fps = sr / hop
    best_bpm, best_score = 0.0, -1.0
    for bpm in np.arange(60.0, 200.01, 0.1):
        lag = 60.0 / bpm * fps
        if lag >= ac.size - 1:
            continue
        i = int(round(lag))
        frac = lag - i
        v = ac[i] * (1 - frac) + ac[min(i + 1, ac.size - 1)] * frac
        # 梳状：把 2、3、4 倍周期的自相关也加权进来，抑制倍速歧义
        comb = v
        for mult in (2, 3, 4):
            j = int(round(lag * mult))
            if j < ac.size:
                comb += ac[j] / mult
        if comb > best_score:
            best_score, best_bpm = comb, bpm
    conf = max(0.0, min(1.0, best_score / 1.6))
    return float(best_bpm), float(conf)


def estimate_offset(samples: np.ndarray, bpm: float, sr: int = DEFAULT_SR, hop: int = 512) -> float:
    """给定期望 BPM，找一个让网格最贴合起音的相位偏移（毫秒）。"""
    flux = onset_envelope(samples, sr, hop)
    if flux.size < 16 or bpm <= 0:
        return 0.0
    t = envelope_times(flux, sr, hop)
    period = 60000.0 / bpm
    best_off, best = 0.0, -1.0
    for off in np.arange(0.0, period, max(1.0, period / 200.0)):
        phase = np.mod(t - off, period)
        w = np.exp(-np.square(phase / (period * 0.10)))
        score = float((flux * w).sum())
        if score > best:
            best, best_off = score, off
    return float(best_off)


def detect_onsets(
    samples: np.ndarray,
    sr: int = DEFAULT_SR,
    hop: int = 256,
    sensitivity: float = 1.0,
    min_gap_ms: float = 60.0,
) -> list[float]:
    """起音点（毫秒）列表；保留给自动 BPM / 开发自检使用。"""
    flux = onset_envelope(samples, sr, hop)
    if flux.size < 8:
        return []
    times = envelope_times(flux, sr, hop)
    # 自适应阈值：局部均值 + k*标准差
    win = max(4, int(0.15 * sr / hop))
    kernel = np.ones(win, dtype=np.float32) / win
    local_mean = np.convolve(flux, kernel, mode="same")
    local_sq = np.convolve(flux * flux, kernel, mode="same")
    local_std = np.sqrt(np.maximum(local_sq - local_mean * local_mean, 0.0))
    k = max(0.6, 2.2 - 1.4 * float(sensitivity))
    thresh = local_mean + k * local_std + 0.02

    out: list[float] = []
    last = -1e9
    for i in range(1, flux.size - 1):
        if flux[i] < thresh[i]:
            continue
        if flux[i] < flux[i - 1] or flux[i] < flux[i + 1]:
            continue
        t = float(times[i])
        if t - last < min_gap_ms:
            if out and flux[i] > flux[max(0, i - 1)]:
                out[-1] = t
                last = t
            continue
        out.append(t)
        last = t
    return out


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


def resample_pcm(src, rate, is_cancelled=None, block=131072):
    """Bound interpolation temporaries to one block, preserving global sample positions."""
    normal = abs(rate - 1.0) < 1e-6
    size = len(src) if normal else int(len(src) / rate)
    pcm = np.empty((size, 2), dtype=np.int16)
    for start in range(0, size, block):
        if is_cancelled and is_cancelled():
            raise RuntimeError("已取消")
        end = min(size, start + block)
        if normal:
            out = src[start:end]
        else:
            idx = np.arange(start, end, dtype=np.float64) * rate
            i0 = idx.astype(np.int64)
            i1 = np.minimum(i0 + 1, len(src) - 1)
            frac = (idx - i0)[:, None]
            out = (src[i0] * (1 - frac) + src[i1] * frac).astype(np.float32)
        pcm[start:end] = np.clip(out * 32767.0, -32768, 32767)
    return pcm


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
        from .tasks import Task
        src, rate, sr = self.samples, self._rate, self.sr
        beats = tuple(self._beats_ms) if self._metronome else ()
        if self._playing:
            self.pause()
            self._resume = True

        def prepare(is_cancelled):
            pcm = resample_pcm(src, rate, is_cancelled)
            if beats and not is_cancelled():
                AudioEngine._mix_metronome(pcm, sr, rate, beats)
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

    @staticmethod
    def _mix_metronome(pcm, sr, rate, beats) -> None:
        sr = sr / max(0.01, rate)
        dur = int(sr * 0.012)
        t = np.arange(dur, dtype=np.float32) / sr
        env = np.exp(-t * 320.0).astype(np.float32)
        click_hi = (np.sin(2 * np.pi * 1600.0 * t) * env * 0.5 * 32767).astype(np.int16)
        click_lo = (np.sin(2 * np.pi * 1000.0 * t) * env * 0.34 * 32767).astype(np.int16)
        n = pcm.shape[0]
        for i, ms in enumerate(beats):
            pos = int(ms / 1000.0 * sr)
            if pos < 0 or pos >= n:
                continue
            end = min(n, pos + dur)
            click = click_hi if i % 4 == 0 else click_lo
            seg = pcm[pos:end].astype(np.int32)
            seg += click[: end - pos, None]
            pcm[pos:end] = np.clip(seg, -32768, 32767).astype(np.int16)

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
        except Exception:
            pass
        try:
            th.quit()
            if not th.wait(2000):
                th.terminate()
                th.wait(500)
        except Exception:
            pass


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
        except Exception:
            self._teardown()
            self.stateChanged.emit(False, self._play_id)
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
            except Exception:
                pass
        if self._device is not None:
            try:
                self._device.close()
            except Exception:
                pass
            self._device.deleteLater()
            self._device = None

    def _drop_sink(self) -> None:
        if self._sink is not None:
            try:
                self._sink.stop()
            except Exception:
                pass
            self._sink.deleteLater()
            self._sink = None
