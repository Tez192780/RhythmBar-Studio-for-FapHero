r"""撤销 / 重做：音符增删、外观改动、判定区与统计分段。

用法：
    .\.venv\Scripts\python.exe devtools\test_undo.py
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
from rbar.doc import Doc  # noqa: E402
from rbar.model import Note  # noqa: E402
from rbar.settings import AppSettings  # noqa: E402
from rbar.ui.mainwindow import MainWindow  # noqa: E402

failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Microsoft YaHei UI", 10))

    # ---------------------------------------------------------- 1) 音符增删
    doc = Doc(make_demo_project(bpm=128.0, bars=8))
    n0 = len(doc.project.chart.notes)
    doc.edit("加一颗", lambda: doc.project.chart.add(Note(t=500.0, lane=0, type="cyan")))
    n1 = len(doc.project.chart.notes)
    check("编辑后可撤销", doc.can_undo(), f"{n0} → {n1}")
    doc.undo()
    check("撤销恢复音符数", len(doc.project.chart.notes) == n0, str(len(doc.project.chart.notes)))
    doc.redo()
    check("重做恢复编辑", len(doc.project.chart.notes) == n1, str(len(doc.project.chart.notes)))
    doc.undo()

    sel = list(doc.project.chart.notes[:2])
    doc.edit("删两颗", lambda: doc.project.chart.remove_many(sel))
    check("删除后可撤销", len(doc.project.chart.notes) == n0 - 2)
    doc.undo()
    check("撤销恢复被删音符", len(doc.project.chart.notes) == n0)

    # ---------------------------------------------------------- 2) 外观不带撤销
    doc.undo_stack.clear()
    doc.touch("外观")               # 非撤销式
    check("外观改动不进撤销栈", not doc.can_undo())

    doc.edit("改外观", lambda: setattr(doc.project.theme.judge, "glow", 0.9),
             include_theme=True)
    check("显式 include_theme 的改动可撤销", doc.can_undo())
    doc.undo()
    check("撤销后外观回退", abs(float(doc.project.theme.judge.glow) - 0.55) < 1e-6,
          str(doc.project.theme.judge.glow))

    # ---------------------------------------------------------- 3) 渲染设置快照
    doc.undo_stack.clear()
    from rbar.model import StatSegment

    doc.edit("加分统计段", lambda: setattr(doc.project.render, "stat_segments",
                                          [StatSegment(0, 1000)]), include_render=True)
    check("统计分段可撤销", doc.can_undo() and len(doc.project.render.stat_segments) == 1)
    doc.undo()
    check("撤销后统计分段清空", len(doc.project.render.stat_segments) == 0,
          str(doc.project.render.stat_segments))

    # ---------------------------------------------------------- 4) 面板里的分段操作
    win = MainWindow(AppSettings())
    win.show()
    win.doc.project = make_demo_project(bpm=128.0, bars=16)
    win.doc.undo_stack.clear()

    p = win.panel_style
    p.refresh()
    p.sp_segtime.setValue(3000.0)
    p.seg_split()
    check("判定区分段切分进撤销栈", win.doc.can_undo())
    check("切分后有两段", len(win.doc.project.theme.segments) == 2,
          str(len(win.doc.project.theme.segments)))
    win.doc.undo()
    check("撤销后段落清空", len(win.doc.project.theme.segments) == 0,
          str(len(win.doc.project.theme.segments)))
    win.doc.redo()
    check("重做后段落回来", len(win.doc.project.theme.segments) == 2,
          str(len(win.doc.project.theme.segments)))
    p.list_seg.setCurrentRow(0)
    p.seg_delete()
    check("删除段落进撤销栈", len(win.doc.project.theme.segments) == 1)
    win.doc.undo()
    check("撤销删除段落", len(win.doc.project.theme.segments) == 2,
          str(len(win.doc.project.theme.segments)))

    s = win.panel_stats
    s.refresh()
    s.sp_stat_time.setValue(4000.0)
    s.stat_split()
    check("统计分段切分进撤销栈", win.doc.can_undo()
          and len(win.doc.project.render.stat_segments) == 2)
    win.doc.undo()
    check("撤销统计分段", len(win.doc.project.render.stat_segments) == 0,
          str(len(win.doc.project.render.stat_segments)))

    # 撤销栈不会无限增长
    win.doc.undo_stack.clear()
    for i in range(200):
        win.doc.edit(f"批量{i}", lambda i=i: win.doc.project.chart.add(
            Note(t=100.0 + i * 10, lane=0, type="cyan")))
    check("撤销栈有上限", len(win.doc.undo_stack._undo) <= win.doc.undo_stack.limit,
          str(len(win.doc.undo_stack._undo)))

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
