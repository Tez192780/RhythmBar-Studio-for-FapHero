r"""验证这一批新功能：特效轨、撤销历史面板、样式包、自定义快捷键、导出面板预设。

用法：
    python devtools\test_feature_batch.py

退出码：0 = 全通过，1 = 有失败项。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QImage, QKeyEvent, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rbar import shortcuts as sc  # noqa: E402
from rbar import stylepack  # noqa: E402
from rbar.demo import make_demo_project  # noqa: E402
from rbar.model import EffectCue, EffectSpec, Note, Project  # noqa: E402
from rbar.render import BarRenderer  # noqa: E402
from rbar.settings import AppSettings  # noqa: E402
from rbar.ui.mainwindow import MainWindow  # noqa: E402

failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""),
          flush=True)
    if not ok:
        failures.append(name)


def main() -> int:
    app = QApplication(sys.argv[:1])

    # ---------------------------------------------------------- 1. 数据模型
    cue = EffectCue(1200.0, [EffectSpec("burst", 420.0, 1.2, "#ffffff"),
                             EffectSpec("shake", 300.0, 0.8, "#ff0000")])
    back = EffectCue.from_dict(cue.to_dict())
    check("特效点可序列化往返", back.t == 1200.0 and len(back.specs) == 2,
          str(back.to_dict()))
    check("特效时长取最长的一条", abs(cue.dur_ms - 420.0) < 1e-6, str(cue.dur_ms))
    check("特效标签拼接", "扩散" in cue.label() and "震动" in cue.label(), cue.label())
    check("特效在时间窗内活跃", cue.active(1300.0) and not cue.active(1700.0))

    proj = make_demo_project()
    proj.effects = [cue, EffectCue(500.0, [EffectSpec("flash")])]
    proj.sort_effects()
    check("工程按时间排序特效", [c.t for c in proj.effects] == [500.0, 1200.0],
          str([c.t for c in proj.effects]))
    tmpdir = tempfile.mkdtemp(prefix="rbar_fx_")
    path = os.path.join(tmpdir, "fx.rbarproj")
    proj.save(path)
    loaded = Project.load(path)
    check("工程文件保存/加载保留特效", len(loaded.effects) == 2,
          str(len(loaded.effects)))
    check("特效参数原样恢复",
          abs(loaded.effects[1].specs[0].intensity - 1.2) < 1e-6,
          str(loaded.effects[1].specs[0].to_dict()))
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    check("工程版本号升到 4", int(raw.get("version", 0)) >= 4, str(raw.get("version")))

    # ---------------------------------------------------------- 2. 渲染
    rp = Project()
    rp.theme.plate.mode = "none"
    rp.render.judge_ratio = 0.35
    burst = EffectSpec("burst", 400.0, 0.3, "#ff6633")
    rp.effects = [EffectCue(500.0, [burst])]
    r = BarRenderer(rp)
    w, h = 960, 60
    center = int(r.judge_x(w))

    def frame(t_ms: float) -> QImage:
        image = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        with QPainter(image) as painter:
            r.render(painter, w, h, t_ms)
        return image

    early = frame(540)
    split = frame(700)
    end = frame(900)
    burst.intensity = 0.0
    muted = frame(700)
    rp.effects = []
    check("扩散结束和零强度均无残留", end == frame(900) and muted == frame(700))
    baseline = frame(540)
    check("扩散从偏置判定点向两侧展开", all(
        early.pixelColor(center + dx, 22).alpha() > baseline.pixelColor(center + dx, 22).alpha()
        for dx in (-60, 60)))
    check("扩散中段中心透出，两翼保持着色", split.pixelColor(center + 60, 22) == muted.pixelColor(center + 60, 22)
          and all(split.pixelColor(center + dx, 22).red() > split.pixelColor(center + dx, 22).blue()
                  for dx in (-250, 250)))

    # ---------------------------------------------------------- 3. 历史面板
    win = MainWindow(AppSettings())
    doc = win.doc
    doc.project = make_demo_project()
    doc.undo_stack.clear()
    doc.mark_clean()
    for i in range(3):
        doc.edit(f"步骤{i}", lambda i=i: doc.project.chart.add(
            Note(t=200.0 + i * 500, lane=0, type="cyan")))
    hist = doc.history()
    check("历史包含初始状态与 3 步", len(hist) == 4, str([x[0] for x in hist]))
    check("当前游标在最后", doc.history_index() == 3, str(doc.history_index()))
    doc.jump_to_history(1)
    check("跳到第 1 步", doc.history_index() == 1, str(doc.history_index()))
    check("历史面板高亮当前行", win.panel_history.lst.currentRow() == 1,
          str(win.panel_history.lst.currentRow()))
    doc.jump_to_history(3)
    check("再跳回第 3 步", doc.history_index() == 3, str(doc.history_index()))
    check("跳转后音符数回到 3",
          len(doc.project.chart) == len(make_demo_project().chart) + 3,
          str(len(doc.project.chart)))

    # ---------------------------------------------------------- 4. 特效面板
    doc.state.selected_effect = -1
    idx = win.panel_effect.create(2500.0)
    check("面板新建特效点", idx == 0 and len(doc.project.effects) == 1, str(idx))
    check("默认带一条「全屏闪白」", doc.project.effects[0].specs[0].kind == "flash"
          and doc.project.effects[0].specs[0].intensity == 0.3,
          doc.project.effects[0].label())
    n_before = len(doc.project.effects[0].specs)
    win.panel_effect.cb_kind.setCurrentIndex(2)          # 画面震动
    win.panel_effect.add_spec()
    check("可以再加一条特效", len(doc.project.effects[0].specs) == n_before + 1,
          str(len(doc.project.effects[0].specs)))
    doc.undo()
    check("加特效可撤销", len(doc.project.effects[0].specs) == n_before,
          str(len(doc.project.effects[0].specs)))
    win.panel_effect.delete_current()
    check("删除特效点", len(doc.project.effects) == 0, str(len(doc.project.effects)))
    doc.undo()
    check("删除特效点可撤销", len(doc.project.effects) == 1,
          str(len(doc.project.effects)))

    tl = win.timeline
    tl.resize(1200, 600)
    fx_mid = int(tl._fx_top() + tl._fx_h() / 2)
    check("特效轨在音符轨下方", tl.is_fx_row(fx_mid)
          and not tl.is_fx_row(tl._rows_top() + 2), f"y={fx_mid}")
    before_n = len(doc.project.effects)
    doc.state.selected_effect = -1
    tl.effectCreateRequested.emit(4000.0)
    check("时间轴请求新建特效点", len(doc.project.effects) == before_n + 1,
          str(len(doc.project.effects)))
    check("新建后选中它", doc.state.selected_effect == before_n,
          str(doc.state.selected_effect))

    # ---------------------------------------------------------- 5. 样式包
    sp = os.path.join(tmpdir, "pack.rbarstyle")
    out = stylepack.save_pack(doc.project.theme, doc.project.render, sp, "测试样式")
    check("样式包已写出", os.path.isfile(out), out)
    th2, _rd2, name2 = stylepack.load_pack(out)
    check("样式包能读回", name2 == "测试样式", name2)
    check("样式包含外观", th2.active_rows() == doc.project.theme.active_rows(),
          str(th2.active_rows()))
    bad = os.path.join(tmpdir, "bad.rbarstyle")
    with open(bad, "w", encoding="utf-8") as f:
        json.dump({"app": "other", "theme": {}}, f)
    try:
        stylepack.load_pack(bad)
        rejected = False
    except ValueError:
        rejected = True
    check("非样式包文件被拒绝", rejected)

    # ---------------------------------------------------------- 6. 快捷键
    m = sc.resolve({"play": "P", "tap": "Ctrl+F"})
    check("覆盖生效", m["play"] == "P" and m["tap"] == "Ctrl+F", str(m["play"]))
    key, mod = sc.parse_spec("Ctrl+Shift+S")
    check("parse_spec 解析组合键",
          key == ord("S") and mod == sc.MOD_CTRL | sc.MOD_SHIFT, f"{key} {mod}")
    k2, m2 = sc.parse_spec("Del")
    check("parse_spec 解析 Del", k2 == int(Qt.Key_Delete) and m2 == 0, f"{k2} {m2}")
    dup = sc.conflicts({"a": "X", "b": "X", "c": "Y"})
    check("能发现撞键", dup == {"X": ["a", "b"]}, str(dup))
    key_ev = QKeyEvent(QEvent.KeyPress, Qt.Key_S,
                       Qt.ControlModifier | Qt.ShiftModifier, "S")
    check("按键转字符串", sc.event_key_spec(key_ev) == "Ctrl+Shift+S",
          sc.event_key_spec(key_ev))
    win._apply_shortcuts()
    check("快捷键表已建立", bool(win._sc_lookup), str(len(win._sc_lookup)))
    win.settings.shortcuts = {"play": "P"}
    win._apply_shortcuts()
    check("改键后 P 绑到播放", win._sc_lookup.get((ord("P"), 0)) == "play",
          str(win._sc_lookup.get((ord("P"), 0))))
    win.settings.shortcuts = {}

    # ---------------------------------------------------------- 7. 导出面板
    ex = win.panel_export
    ex._apply_preset(1280, 80, 30)
    check("预设改尺寸与帧率",
          (doc.project.export.width, doc.project.export.height,
           doc.project.export.fps) == (1280, 80, 30),
          str((doc.project.export.width, doc.project.export.height,
               doc.project.export.fps)))
    check("预设同步到控件", ex.sp_w.value() == 1280 and ex.sp_fps.value() == 30,
          f"{ex.sp_w.value()} {ex.sp_fps.value()}")
    check("估算文字非空",
          "帧" in ex.lbl_estimate.text() and "MB" in ex.lbl_estimate.text(),
          ex.lbl_estimate.text())
    doc.project.export.fmt = "mp4_black"
    ex.refresh()
    check("无透明封装给出提示", "无透明" in ex.lbl_alpha.text(), ex.lbl_alpha.text())
    check("无透明时质量可选", ex.cb_quality.isEnabled())
    doc.project.export.fmt = "mov_qtrle"
    ex.refresh()
    check("有透明封装给出提示", "透明通道" in ex.lbl_alpha.text(), ex.lbl_alpha.text())
    check("条带尺寸禁用条带位置", not ex.cb_valign.isEnabled())
    ex.reset_defaults()
    check("恢复默认沿用默认参数",
          (doc.project.export.width, doc.project.export.height) == (1920, 120),
          str((doc.project.export.width, doc.project.export.height)))

    win.hide()
    win.shutdown()
    del win

    print()
    if failures:
        print(f"结果: {len(failures)} 项失败 -> {', '.join(failures)}")
        return 1
    print("结果: 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
