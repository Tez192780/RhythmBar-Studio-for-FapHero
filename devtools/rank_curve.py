"""标定：恒定 2.15 Hz（129 BPM）的均匀条带，跑到每个档位需要多长时间。

用法：
    .\.venv\Scripts\python.exe devtools\rank_curve.py
"""

from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from rbar.score import model  # noqa: E402

RATE = 2.15          # Hz（129 BPM）
MAXT = 4000.0        # 上限（秒）


def s_of_E(E: float) -> float:
    return 100.0 * (E - model.E0) / (1.0 - model.E0)


def flat_curve(T: float = MAXT):
    """恒定速率的 S(t)：一次模拟，按秒记录 E。"""
    grid, raw = model.rate_from_intervals([(0.0, T, RATE * T, None)])
    r = model.cap_rate(raw)
    E, n, total = model.E0, 0, 0.0
    started = in_rest = False
    rest = 0.0
    out_t, out_s = [], []
    step = int(round(1.0 / model.DT))
    for i, v in enumerate(r):
        th = max(0.0, model.RTH0 - model.BETA * (E - model.E0))
        if th <= 0 or v >= th:
            started = True
            if in_rest:
                if rest >= model.REST_MIN:
                    total += rest
                    n = model._brake_tier(total)
                in_rest, rest = False, 0.0
            E += model.K * model.growth(v, th) * model.DT
        elif started:
            in_rest = True
            rest += model.DT
            if E < 1.0:
                E = max(model.E0, E - 2.0 * model.K * model.RHO ** n
                        * (1 - v / th) * model.DT)
        if (i + 1) % step == 0:
            out_t.append((i + 1) * model.DT)
            out_s.append(s_of_E(E))
    return np.array(out_t), np.array(out_s)


def note_curve_time(target: float) -> float:
    """真实「均匀布点」走音符→KDE 流程，二分求时长。"""
    def S(T: float) -> float:
        times = np.arange(0.0, T, 1.0 / RATE)
        _g, raw = model.rate_from_notes(times, T)
        r = model.cap_rate(raw)
        E, _n, _t = model.simulate(r)
        return s_of_E(E)

    lo, hi = 0.0, MAXT
    if S(hi) < target:
        return float("nan")
    for _ in range(40):
        mid = (lo + hi) * 0.5
        if S(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) * 0.5


def fmt(t: float) -> str:
    if t != t:
        return "—"
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def main() -> int:
    t, s = flat_curve()
    print(f"恒定 {RATE} Hz 均匀条带：S 随时间增长")
    print("  S=1 →", fmt(np.interp(1.0, s, t)), " S=10 →", fmt(np.interp(10.0, s, t)),
          " S=50 →", fmt(np.interp(50.0, s, t)))
    print()

    rows = []
    prev = 0.0
    for i, (th, name) in enumerate(model.RANKS):
        no = model.level_no(th)
        tt = float(np.interp(th, s, t)) if th > 0 else 0.0
        rows.append((no, name, th, tt, tt - prev))
        prev = tt

    print(f"{'档位':<6}{'名称':<12}{'S起点':>7}{'到达时间':>10}{'本档时长':>10}{'音符数':>8}")
    print("─" * 60)
    for no, name, th, tt, dur in rows:
        print(f"Lv.{no:<4}{name:<12}{th:>7.0f}{fmt(tt):>10}{fmt(dur):>10}"
              f"{int(round(tt * RATE)):>8}")

    print()
    print("对照：真实「均匀布点」走音符→KDE 流程的到达时间")
    for no, name, th, tt, dur in rows[1:]:
        if th > 150:
            continue
        print(f"  Lv.{no:<4} S>={th:<4} 平直曲线 {fmt(tt):>6}   音符布点 "
              f"{fmt(note_curve_time(th)):>6}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
