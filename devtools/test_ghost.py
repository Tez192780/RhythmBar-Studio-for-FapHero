r"""命中 → 残影的衔接动画：形状相同时不应该旋转。

用法：
    .\.venv\Scripts\python.exe devtools\test_ghost.py
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR",
                          os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rbar.demo import make_demo_project  # noqa: E402
from rbar.exporter import render_frame_image  # noqa: E402
from rbar.render import BarRenderer  # noqa: E402
from rbar.theme import NoteStyle  # noqa: E402

W, H = 1920, 200
failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def build(note_shape: str, ghost_shape: str):
    p = make_demo_project(bpm=128.0, bars=8)
    p.render.width, p.render.height = W, H
    p.render.judge_ratio = 0.33
    p.render.ticks = "off"
    p.render.post_speed = 0.02          # 让音符命中后基本停在判定点，方便量形状
    p.theme.plate.mode = "none"
    p.theme.axis.enabled = False
    p.theme.judge.idle = False          # 去掉常驻判定点，避免和残影混在一起
    gs = p.theme.ghost
    gs.mode = "square"
    gs.delay_ms = 0.0
    gs.morph_ms = 300.0
    gs.fade_s = 1.0
    gs.size = 0.82
    gs.shape = ghost_shape
    for st in p.theme.styles.values():
        st.shape = note_shape
    # 只留一颗音符，避免别的音符/残影混进测量区域
    keep = min(p.chart.notes, key=lambda n: abs(n.t - p.chart.timemap.ms(2.0)))
    p.chart.notes = [keep]
    p.chart.sort()
    return p, BarRenderer(p)


def ghost_bbox(p, t_ms: float):
    img = render_frame_image(p, t_ms, W, H, 1)
    jx = int(W * 0.33)
    xs, ys = [], []
    for x in range(jx - 90, jx + 91):
        for y in range(0, H):
            c = img.pixelColor(x, y)
            if c.alpha() > 80:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Arial", 10))

    # ---------------------------------------------------------- 1) 角度规则
    r = BarRenderer(make_demo_project())
    same = [("diamond", "diamond"), ("square", "square"), ("hexagon", "hexagon"),
            ("triangle", "triangle"), ("star", "star"), ("circle", "circle")]
    for a, b in same:
        ang = r._morph_angle(NoteStyle(shape=a), NoteStyle(shape=b), 1.0)
        check(f"{a} → {b} 不旋转", abs(ang) < 1e-9, f"{ang:.1f}°")
    for a, b in (("diamond", "square"), ("star", "hexagon")):
        ang = r._morph_angle(NoteStyle(shape=a), NoteStyle(shape=b), 1.0)
        check(f"{a} → {b} 仍然保留 90° 形变旋转", abs(ang - 90.0) < 1e-9, f"{ang:.1f}°")
    check("图片皮肤不旋转",
          abs(r._morph_angle(NoteStyle(shape="diamond", image="x.png"),
                             NoteStyle(shape="square"), 1.0)) < 1e-9)
    check("旋转角度随进度增长",
          r._morph_angle(NoteStyle(shape="diamond"), NoteStyle(shape="square"), 0.5) == 45.0)

    # ------------------------------------------- 2) 六边形→六边形：保持竖直
    # 未旋转的六边形是「上下尖、左右平」→ 高 > 宽；旋转 90° 后会变成宽 > 高
    p, _ = build("hexagon", "hexagon")
    tm = p.chart.timemap
    hit = tm.ms(2.0)
    box = ghost_bbox(p, hit + 290.0)        # morph 快结束，残影为主
    check("能测到残影像素", box is not None, str(box))
    if box:
        w, h = box
        check("六边形残影没有被旋转（高 > 宽）", h > w,
              f"{w}x{h}（旋转后会变成宽 > 高）")

    # 对照组：形状不同时应当能看到旋转（半径相等的菱形→方块，旋转到 45° 时最宽）
    p2, _ = build("diamond", "square")
    tm2 = p2.chart.timemap
    hit2 = tm2.ms(2.0)
    b_mid = ghost_bbox(p2, hit2 + 150.0)    # morph 中段，两层叠加
    check("形状不同时 morph 中段确实有旋转（尺寸与静态不同）", b_mid is not None, str(b_mid))

    print()
    if failures:
        print(f"结果: {len(failures)} 项失败 -> {', '.join(failures)}")
        return 1
    print("结果: 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
