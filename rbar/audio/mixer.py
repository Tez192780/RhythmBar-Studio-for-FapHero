"""混音、按块重采样与节拍器；只处理数组，不访问 Qt 对象。"""

from __future__ import annotations

import numpy as np
from .waveform import peaks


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


def mix_metronome(pcm, sr, rate, beats) -> None:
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
