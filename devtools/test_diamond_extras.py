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

    # ------------------------------------------------ 6) 中轴线压在大菱形之上
    def center_pixel(below: bool):
        p_ = build(notes=False, dia_below=below)
        ax = p_.theme.axis
        ax.enabled = True
        ax.width = 0.06
        ax.color = "#ff0000"
        ax.alpha = 1.0
        ax.outline_w = 0.0
        p_.theme.judge.idle_color = "#ffffff"
        img_ = render_frame_image(p_, 5000.0, W, H, 1)
        return rgb(img_, JX, H // 2)

    off_px = center_pixel(False)
    on_px = center_pixel(True)
    check("默认菱形盖在中轴线之上（中心是菱形白色）",
          off_px[0] > 200 and off_px[1] > 200 and off_px[2] > 200, str(off_px))
    check("勾选后中轴线盖在菱形之上（中心是轴线红色）",
          on_px[0] > 200 and on_px[1] < 80 and on_px[2] < 80, str(on_px))

    # 中轴线只压大菱形，不能把小菱形也盖住
    def mini_and_big_pixel(below: bool):
        p_ = build(notes=False, dia_below=below)
        ax = p_.theme.axis
        ax.enabled = True
        ax.width = 0.10
        ax.color = "#ff0000"
        ax.alpha = 1.0
        ax.outline_w = 0.0
        js_ = p_.theme.judge
        js_.idle_color = "#ffffff"
        js_.mini = True
        js_.mini_color = "#00ff00"
        js_.mini_size = 0.5
        js_.mini_alpha = 1.0
        img_ = render_frame_image(p_, 5000.0, W, H, 1)
        return (rgb(img_, JX, H // 2),          # 小菱形中心
                rgb(img_, JX + 25, H // 2))     # 大菱形内、小菱形外

    mini_px, big_px = mini_and_big_pixel(True)
    check("勾选后小菱形仍然盖在中轴线之上（中心还是小菱形绿色）",
          mini_px[1] > 200 and mini_px[0] < 90 and mini_px[2] < 90, str(mini_px))
    check("同一帧里大菱形确实被中轴线盖住（红）",
          big_px[0] > 200 and big_px[1] < 80 and big_px[2] < 80, str(big_px))

    # 中轴线不能在残影处「透」出来：残影内部不该出现红色
    def ghost_vs_axis():
        p_ = build(notes=False, dia_below=True, post_speed=1.0)
        ax = p_.theme.axis
        ax.enabled = True
        ax.width = 0.10
        ax.color = "#ff0000"
        ax.alpha = 1.0
        ax.outline_w = 0.0
        gs_ = p_.theme.ghost
        gs_.mode = "square"
        gs_.shape = "square"
        gs_.size = 0.9
        gs_.fade_s = 10.0
        gs_.delay_ms = 0.0
        gs_.outline_w = 1.0
        gs_.color = "#c9c9c9"
        gs_.alpha = 0.9
        note = Note(t=4000.0, lane=0, type="cyan")
        p_.chart.notes = [note]
        p_.chart.sort()
        t = 4140.0
        rend = BarRenderer(p_)
        gx = rend.note_x(note.t, t, W, rend.side_of(note))
        img_ = render_frame_image(p_, t, W, H, 1)
        return rgb(img_, int(gx), H // 2), rgb(img_, 200, H // 2), int(gx)

    ghost_px, plain_px, gx = ghost_vs_axis()
    check("能定位到屏幕内的残影", 0 < gx < JX, f"x={gx}")
    r_, g_, b_, _a = ghost_px
    check("残影内部没有轴线透出的红色（R≈G≈B）",
          abs(r_ - g_) < 30 and abs(r_ - b_) < 30, str(ghost_px))
    check("同一高度的非残影区域轴线仍在（纯红）",
          plain_px[0] > 200 and plain_px[1] < 60 and plain_px[2] < 60, str(plain_px))

    print()
    if failures:
        print(f"结果: {len(failures)} 项失败 -> {', '.join(failures)}")
        return 1
    print("结果: 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
