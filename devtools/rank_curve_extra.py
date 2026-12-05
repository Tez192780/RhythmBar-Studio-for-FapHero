"""补充标定：固定时长下达到各档所需的恒定速率 + S(t) 曲线图。"""

from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR",
                      os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from rbar.score import model  # noqa: E402


def s_at(rate: float, T: float) -> float:
    _g, raw = model.rate_from_intervals([(0.0, T, rate * T, None)])
    r = model.cap_rate(raw)
    E, _n, _t = model.simulate(r)
    return 100.0 * (E - model.E0) / (1.0 - model.E0)


def rate_for(S: float, T: float) -> float:
    lo, hi = 0.05, 8.0
    if s_at(hi, T) < S:
        return float("nan")
    for _ in range(50):
        mid = (lo + hi) * 0.5
        if s_at(mid, T) < S:
            lo = mid
        else:
            hi = mid
    return (lo + hi) * 0.5


def curve(T: float = 2400.0, rate: float = 2.15, step: float = 0.5):
    grid, raw = model.rate_from_intervals([(0.0, T, rate * T, None)])
    r = model.cap_rate(raw)
    E = model.E0
    out_t, out_s = [], []
    n_every = int(round(step / model.DT))
    for i, v in enumerate(r):
        th = max(0.0, model.RTH0 - model.BETA * (E - model.E0))
        if th <= 0 or v >= th:
            E += model.K * model.growth(v, th) * model.DT
        if (i + 1) % n_every == 0:
            out_t.append((i + 1) * model.DT)
            out_s.append(100.0 * (E - model.E0) / (1.0 - model.E0))
    return np.array(out_t), np.array(out_s)


def fmt_min(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def main() -> int:
    print("固定时长下，达到各档所需的恒定速率（Hz / BPM）")
    print(f"{'档位':<7}{'S起点':>6}{'3 分钟':>14}{'5 分钟':>14}{'10 分钟':>14}{'20 分钟':>14}")
    print("─" * 70)
    for th, name in model.RANKS:
        no = model.level_no(th)
        cells = []
        for T in (180.0, 300.0, 600.0, 1200.0):
            rr = rate_for(max(th, 0.1), T)
            cells.append("—" if rr != rr else f"{rr:.2f} / {rr * 60:.0f}")
        print(f"Lv.{no:<4}{th:>6.1f}" + "".join(f"{c:>14}" for c in cells))

    # 画图
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    W, H = 1100, 640
    L, R, T_, B = 92, 40, 46, 64
    t, s = curve()
    smax = 160.0
    img = QImage(W, H, QImage.Format_ARGB32)
    img.fill(QColor("#171a1f"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)

    def X(tt):
        return L + (tt / t[-1]) * (W - L - R)

    def Y(ss):
        return H - B - (min(ss, smax) / smax) * (H - T_ - B)

    # 档位色带
    colors = ["#243039", "#26343f", "#293945", "#2c3f4c", "#2f4553",
              "#324b5a", "#365262", "#3a596b", "#3e6074", "#43677c", "#4a6f86"]
    for i, (th, name) in enumerate(model.RANKS):
        y0 = Y(th)
        y1 = Y(model.RANKS[i + 1][0]) if i + 1 < len(model.RANKS) else Y(smax)
        p.fillRect(QRectF(L, y1, W - L - R, y0 - y1), QColor(colors[i]))
        p.setPen(QColor("#8b949e"))
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(12)
        p.setFont(f)
        if y0 - y1 > 16:
            p.drawText(QPointF(L + 8, (y0 + y1) / 2 + 4),
                       f"Lv.{model.level_no(th)}  {name}")

    # 曲线
    pen = QPen(QColor("#3fa7d6"), 2.6)
    p.setPen(pen)
    prev = None
    for tt, ss in zip(t, s):
        cur = QPointF(X(tt), Y(ss))
        if prev is not None:
            p.drawLine(prev, cur)
        prev = cur

    # 轴
    p.setPen(QPen(QColor("#4a525c"), 1))
    p.drawLine(QPointF(L, H - B), QPointF(W - R, H - B))
    p.drawLine(QPointF(L, T_), QPointF(L, H - B))
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(12)
    p.setFont(f)
    p.setPen(QColor("#9aa0a6"))
    for m in range(0, int(t[-1] // 60) + 1, 5):
        x = X(m * 60)
        p.drawLine(QPointF(x, H - B), QPointF(x, H - B + 5))
        p.drawText(QPointF(x - 12, H - B + 22), f"{m} 分")
    for sv in range(0, int(smax) + 1, 20):
        y = Y(sv)
        p.drawLine(QPointF(L - 5, y), QPointF(L, y))
        p.drawText(QPointF(38, y + 4), str(sv))
    p.setPen(QColor("#e8eaed"))
    f2 = QFont("Microsoft YaHei UI")
    f2.setPixelSize(14)
    f2.setBold(True)
    p.setFont(f2)
    p.drawText(QPointF(L, 30), "恒定 2.15 Hz（129 BPM）均匀条带：S 随播放时长增长")
    f3 = QFont("Microsoft YaHei UI")
    f3.setPixelSize(12)
    p.setFont(f3)
    p.setPen(QColor("#9aa0a6"))
    p.drawText(QPointF(W - 260, 30), "横轴：时长    纵轴：总负荷 S")
    p.end()
    out = os.path.join(os.path.dirname(ROOT), "_video_analysis", "rank_vs_time.png")
    img.save(out, "PNG")
    print("\n图已保存：", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
