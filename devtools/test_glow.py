r"""菱形判定点：命中光晕不能溢出到 Beat 行之外、也不能糊成一整块纯色。

用法：
    .\.venv\Scripts\python.exe devtools\test_glow.py
"""

from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR",
                          os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtGui import QFont, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rbar.demo import make_demo_project  # noqa: E402
from rbar.exporter import render_frame_image  # noqa: E402

W, H = 1920, 200
JX = int(W * 0.30)
failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def build(glow: float, ring: bool = True):
    p = make_demo_project(bpm=128.0, bars=8)
    p.render.width, p.render.height = W, H
    p.render.judge_ratio = 0.30
    p.render.post_speed = 8.0      # 命中后音符迅速飞走，避免音符自身的光晕混进测量
    p.render.ticks = "off"
    p.theme.plate.mode = "none"
    p.theme.axis.enabled = False
    js = p.theme.judge
    js.mode = "diamond"
    js.glow = glow
    js.ring = ring
    js.flash = True
    js.tint = 0.92
    js.flash_ms = 260.0
    js.idle_color = "#e9edf0"
    return p


def colorful_extent(img: QImage, jx: int = JX, outside_r: float = 0.0):
    """判定点附近「有明显颜色」的像素纵向范围与数量（排除黑色描边）。

    outside_r > 0 时只统计距离判定点超过该半径的像素，用来把菱形本体排除掉。
    """
    im = img.convertToFormat(QImage.Format_RGB32)
    h, w = im.height(), im.width()
    arr = np.frombuffer(im.constBits(), dtype=np.uint8).reshape(
        h, im.bytesPerLine() // 4, 4)[:, :w, :3].astype(np.int16)
    reg = arr[:, jx - 160: jx + 160]
    sat = reg.max(axis=2) - reg.min(axis=2)
    mask = (sat > 25) & (reg.max(axis=2) > 30)
    if outside_r > 0:
        yy, xx = np.mgrid[0:h, 0:reg.shape[1]]
        dist = np.hypot(xx - 160, yy - h / 2.0)
        mask &= dist > outside_r
    ys = np.nonzero(mask.any(axis=1))[0]
    if not ys.size:
        return None, 0
    return (int(ys.min()), int(ys.max())), int(mask.sum())


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Arial", 10))

    # ------------------------------------------------- 1) 光晕纵向范围
    p = build(1.0)
    hit = p.chart.timemap.ms(2.0)
    img = render_frame_image(p, hit + 90.0, W, H, 1)
    rng, n = colorful_extent(img)
    check("能测到命中时的着色区域", rng is not None, str(rng))
    if rng:
        top, bot = rng
        height = bot - top + 1
        # 音符本体（半径 ≈ 29px）纵向约 75..124；光晕最多再向外各留 40px
        check("光晕没有溢出 Beat 行（总高 ≤ 100px）", height <= 100, f"{height}px ({top}..{bot})")
        check("光晕上下大致对称",
              abs((top + bot) - H) <= 8, f"中心 {(top + bot) / 2:.0f}（应为 {H / 2}）")
        check("着色面积没有大到糊成整块（< 9000px）", n < 9000, f"{n}px")

    # ------------------------------------------------- 2) 关掉光晕就应该没有
    p2 = build(0.0, ring=False)
    img2 = render_frame_image(p2, p2.chart.timemap.ms(2.0) + 90.0, W, H, 1)
    # 半径 34 ≈ 菱形外接圆（r≈29）再留一点，之外不应再有明显着色
    _rng2, n2 = colorful_extent(img2, outside_r=34.0)
    check("glow=0 且关掉扩散圈时，菱形之外没有额外着色", n2 < 400, f"{n2}px {_rng2}")
    _rng3, n3 = colorful_extent(img, outside_r=34.0)
    check("glow=1 时菱形之外确实有光晕（对照组）", n3 > n2 + 600, f"{n3}px vs {n2}px")

    # ------------------------------------------------- 3) 外圈不能是发白的硬边
    # 取光晕边缘几个点，颜色应偏向音符色（青：B > R），而不是接近白色（R≈G≈B）
    p3 = build(1.0)
    img3 = render_frame_image(p3, p3.chart.timemap.ms(2.0) + 90.0, W, H, 1)
    edge = img3.pixelColor(JX + 38, int(H * 0.5) - 26)
    check("光晕边缘偏青、不是发白的硬边",
          edge.blue() > edge.red(), f"R={edge.red()} G={edge.green()} B={edge.blue()}")

    print()
    if failures:
        print(f"结果: {len(failures)} 项失败 -> {', '.join(failures)}")
        return 1
    print("结果: 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
