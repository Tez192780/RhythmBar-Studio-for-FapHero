"""声道转换、分桶波形与均方根。"""

from __future__ import annotations

import numpy as np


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


def rms(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
