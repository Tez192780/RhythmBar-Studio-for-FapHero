r"""菱形判定点的可调控件：光晕半径、描边、透明度、小菱形；灰块描边。

用法：
    .\.venv\Scripts\python.exe devtools\test_diamond_extras.py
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

from PySide6.QtGui import QFont, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rbar.demo import make_demo_project  # noqa: E402
from rbar.exporter import render_frame_image  # noqa: E402
from rbar.model import Note  # noqa: E402
from rbar.model import Note  # noqa: E402
from rbar.render import BarRenderer  # noqa: E402
from rbar.theme import GhostStyle, NoteStyle  # noqa: E402

W, H = 1920, 200
JX = int(W * 0.30)
failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def build(notes: bool = False, post_speed: float = 6.0, **js_kw):
    p = make_demo_project(bpm=128.0, bars=8)
    p.render.width, p.render.height = W, H
    p.render.judge_ratio = 0.30
    p.render.post_speed = post_speed
    p.render.ticks = "off"
    p.theme.plate.mode = "none"
    p.theme.axis.enabled = False
    js = p.theme.judge
    js.mode = "diamond"
    js.idle = True
    js.glow = 0.0
    js.ring = False
    js.flash = False
    js.idle_color = "#e9edf0"
    js.line_alpha = 0.0          # 判定竖线会干扰中心像素/纵向范围的测量
    js.dia_outline_w = 0.0
    for k, v in js_kw.items():
        setattr(js, k, v)
    if not notes:
        p.chart.notes = []
        p.chart.sort()
    return p


def rgb(img: QImage, x: int, y: int):
    c = img.pixelColor(x, y)
    return (c.red(), c.green(), c.blue(), c.alpha())


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Arial", 10))

    # ---------------------------------------------------------- 1) 小菱形
    p = build(mini=True, mini_color="#ffcc33", mini_size=0.5, mini_alpha=1.0)
    img = render_frame_image(p, 5000.0, W, H, 1)
    c = rgb(img, JX, H // 2)
    check("小菱形中心是它自己的颜色（黄）", c[0] > 200 and c[1] > 150 and c[2] < 120, str(c))

    p0 = build(mini=True, mini_color="#ffcc33", mini_size=0.0)
    c0 = rgb(render_frame_image(p0, 5000.0, W, H, 1), JX, H // 2)
    check("小菱形大小为 0 时不绘制（中心是判定菱形颜色）",
          not (c0[0] > 200 and c0[1] > 150 and c0[2] < 120), str(c0))

    p_off = build(mini=False, mini_color="#ffcc33", mini_size=0.5)
    off = rgb(render_frame_image(p_off, 5000.0, W, H, 1), JX, H // 2)
    check("关闭小菱形后中心不是黄色", not (off[0] > 200 and off[1] > 150 and off[2] < 120), str(off))

    # 小菱形必须在音符之下：让一颗音符正好压在判定点上
    p2 = build(notes=True, mini=True, mini_color="#ffcc33", mini_size=0.55, mini_alpha=1.0)
    note = min(p2.chart.notes, key=lambda n: abs(n.t - p2.chart.timemap.ms(5.0)))
    p2.chart.notes = [note]
    p2.chart.sort()
    under = rgb(render_frame_image(p2, note.t, W, H, 1), JX, H // 2)
    check("音符压在小菱形上时显示音符色（小菱形在音符下方）",
          not (under[0] > 200 and under[1] > 150 and under[2] < 120), str(under))

    # ---------------------------------------------------------- 2) 判定菱形描边
    def dark_pixels(p_):
        img_ = render_frame_image(p_, 5000.0, W, H, 1)
        n = 0
        for x in range(JX - 60, JX + 61):
            for y in range(H // 2 - 60, H // 2 + 61):
                r, g, b, a = rgb(img_, x, y)
                if a > 60 and r < 70 and g < 70 and b < 70:
                    n += 1
        return n

    n_bold = dark_pixels(build(dia_outline_w=0.35, dia_outline_color="", dia_outline_alpha=1.0))
    n_none = dark_pixels(build(dia_outline_w=0.0))
    check("描边宽度 0 时几乎无描边像素", n_none < 200, f"{n_none}px")
    check("描边宽度调大后描边明显变粗", n_bold > n_none + 400, f"{n_bold}px vs {n_none}px")

    img_c = render_frame_image(build(dia_outline_w=0.35, dia_outline_color="#ff00ff",
                                     dia_outline_alpha=1.0), 5000.0, W, H, 1)
    found = False
    for x in range(JX - 60, JX + 61):
        for y in range(H // 2 - 60, H // 2 + 61):
            r, g, b, a = rgb(img_c, x, y)
            if a > 60 and r > 200 and g < 90 and b > 200:
                found = True
                break
        if found:
            break
    check("自定义描边颜色生效（洋红）", found)

    # ---------------------------------------------------------- 3) 透明度 / 大小
    r0 = rgb(render_frame_image(build(idle_alpha=0.0), 5000.0, W, H, 1), JX, H // 2)
    check("判定菱形透明度 0 时不可见", r0[3] < 20, str(r0))

    def extent(p_):
        img_ = render_frame_image(p_, 5000.0, W, H, 1)
        ys = [y for x in range(JX - 70, JX + 71) for y in range(H)
              if img_.pixelColor(x, y).alpha() > 60]
        return (max(ys) - min(ys) + 1) if ys else 0

    small = extent(build(idle_scale=0.6))
    big = extent(build(idle_scale=1.6))
    check("判定菱形大小可调", big > small + 20, f"{small}px → {big}px")

    # ---------------------------------------------------------- 4) 光晕半径
    def glow_span(radius: float) -> tuple[int, int]:
        """(横向宽度, 纵向高度)：命中瞬间光晕的覆盖范围。"""
        p_ = build(notes=True, glow=1.0, glow_radius=radius, flash=True, flash_ms=400,
                   post_speed=40.0)
        note = min(p_.chart.notes, key=lambda n: abs(n.t - 7600.0))
        p_.chart.notes = [note]
        p_.chart.sort()
        img_ = render_frame_image(p_, note.t + 20.0, W, H, 1)
        xs = [x for x in range(max(0, JX - 400), min(W, JX + 401))
              if img_.pixelColor(x, H // 2).alpha() > 8]
        ys = [y for y in range(H) if img_.pixelColor(JX, y).alpha() > 8]
        return ((max(xs) - min(xs) + 1) if xs else 0, (max(ys) - min(ys) + 1) if ys else 0)

    w1, h1 = glow_span(1.2)
    w2, h2 = glow_span(3.5)
    check("光晕半径倍率生效（横向）", w2 > w1 + 30, f"{w1}px → {w2}px")
    check("光晕半径倍率生效（纵向）", h2 > h1 + 15, f"{h1}px → {h2}px")

    # ---------------------------------------------------------- 5) 灰块描边
    p3 = make_demo_project(bpm=128.0, bars=8)
    p3.theme.ghost = GhostStyle(mode="square", outline_w=0.0)
    r = BarRenderer(p3)
    st = NoteStyle(key="cyan", shape="diamond", outline_w=1.0)
    gst0 = r._ghost_style(p3.theme.ghost, st)
    p3.theme.ghost.outline_w = 2.0
    r._style_cache.clear()
    gst2 = r._ghost_style(p3.theme.ghost, st)
    check("灰块描边宽度倍率 0 → 无描边", abs(float(gst0.outline_w)) < 1e-9, f"{gst0.outline_w}")
    check("灰块描边宽度倍率 2 → 描边加粗一倍", abs(float(gst2.outline_w) - 2.0) < 1e-9,
          f"{gst2.outline_w}")

    # ---------------------------------------------------------- 6) 大菱形下移
    # 直接画判定点：把轨道固定在 y=60（中轴线上方），验证镜像到 y=140
    from PySide6.QtGui import QColor, QImage, QPainter

    def judge_span(below: bool):
        p_ = build(notes=True, dia_below=below, window_ms=1200.0)
        p_.chart.notes = [Note(t=5300.0, lane=0, type="cyan")]
        p_.chart.sort()
        canvas = QImage(W, H, QImage.Format_ARGB32)
        canvas.fill(QColor(0, 0, 0, 0))
        painter = QPainter(canvas)
        rend = BarRenderer(p_)
        rend.lane_y = lambda lane, h: 60.0        # 固定轨道位置
        rend._draw_judge_diamond(painter, W, H, 5000.0)
        painter.end()
        ys = [y for y in range(H) for x in range(JX - 40, JX + 41)
              if canvas.pixelColor(x, y).alpha() > 200]
        return (min(ys), max(ys)) if ys else None

    off_s = judge_span(False)
    on_s = judge_span(True)
    check("默认判定菱形在轨道位置（中轴线上方）",
          off_s is not None and off_s[1] < 100, str(off_s))
    check("开启后镜像到横向中轴线下方", on_s is not None and on_s[0] > 100, str(on_s))
    check("镜像前后距离一致",
          bool(off_s and on_s) and abs((100 - (off_s[0] + off_s[1]) / 2)
                                       - ((on_s[0] + on_s[1]) / 2 - 100)) < 4,
          f"{off_s} → {on_s}")

    # ---------------------------------------------------------- 7) 灰块描边真正生效
    def ghost_dark(ow: float) -> int:
        p_ = build(notes=False, post_speed=1.0)
        p_.theme.judge.idle = False
        gs = p_.theme.ghost
        gs.mode = "square"
        gs.shape = "square"
        gs.size = 0.82
        gs.fade_s = 10.0
        gs.delay_ms = 0.0
        gs.outline_w = ow
        p_.chart.notes = [Note(t=4000.0, lane=0, type="cyan")]
        p_.chart.sort()
        img_ = render_frame_image(p_, 4400.0, W, H, 1)
        n = 0
        for y in range(H):
            for x in range(0, JX - 20):
                r, g, b, a = rgb(img_, x, y)
                if a > 150 and r < 90 and g < 90 and b < 110:
                    n += 1
        return n

    g0, g1, g3 = ghost_dark(0.0), ghost_dark(1.0), ghost_dark(3.0)
    check("灰块描边宽度 0 → 完全没有描边", g0 == 0, f"{g0}px")
    check("灰块描边宽度 1 → 有描边", g1 > 200, f"{g1}px")
    check("灰块描边宽度 3 → 明显更粗", g3 > g1 * 2.2, f"{g1}px → {g3}px")

    print()
    if failures:
        print(f"结果: {len(failures)} 项失败 -> {', '.join(failures)}")
        return 1
    print("结果: 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
