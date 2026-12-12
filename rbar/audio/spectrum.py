"""分块计算对数频率谱并缓存频谱图像。"""

from __future__ import annotations

import math
import numpy as np
from typing import Callable
from PySide6.QtGui import QImage
from .decoder import DEFAULT_SR
from .waveform import mono_view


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
