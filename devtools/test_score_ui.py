r"""难度评分标签页：界面行为与导出。

用法：
    .\.venv\Scripts\python.exe devtools\test_score_ui.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR",
                          os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtGui import QFont, QImage, QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rbar.demo import make_demo_project  # noqa: E402
from rbar.score import card  # noqa: E402
from rbar.settings import AppSettings  # noqa: E402
from rbar.ui.mainwindow import MainWindow  # noqa: E402
from rbar.ui.score_panel import ScorePanel  # noqa: E402

REFERENCE = os.environ.get("RBAR_SCORE_REFERENCE") or os.path.join(os.path.dirname(ROOT), "BeatBarScore")
ORIG = os.path.join(REFERENCE, "beatbar_score", "data")
failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Microsoft YaHei UI", 10))
    win = MainWindow(AppSettings())
    win.show()

    # ---------------------------------------------------------- 1) 标签页
    tabs = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    check("存在「难度评分」标签页", "难度评分" in tabs, str(tabs))
    check("面板类型正确", isinstance(win.panel_score, ScorePanel))
    idx = tabs.index("难度评分")
    check("位置在「文字与统计」之后", idx > 0 and tabs[idx - 1] == "文字与统计", str(tabs))

    p = win.panel_score

    # ---------------------------------------------------------- 2) 评当前工程
    win.doc.project = make_demo_project(bpm=128.0, bars=16)
    p.refresh()
    p.rb_project.setChecked(True)
    p.score_current()
    txt = p.txt.toPlainText()
    check("当前工程能出评分卡", "总负荷分 S" in txt and "S_peak" in txt,
          txt.splitlines()[0] if txt else "")
    check("状态栏显示模型版本", "v0.10" in p.lbl_state.text(), p.lbl_state.text())
    first_s = p._last_rows[0][1]["S"]
    check("分数合理（0~200）", 0 <= first_s <= 200, str(first_s))

    # ---------------------------------------------------------- 3) 批量对比
    files = [os.path.join(ORIG, f) for f in ("ref1.csv", "ref2.csv", "ref3.csv")]
    if all(os.path.isfile(f) for f in files):
        p._files = list(files)
        p.rb_files.setChecked(True)
        p._update_source_label()
        p.score_current()
        from PySide6.QtTest import QTest
        for _ in range(3000):
            if not p._busy:
                break
            QTest.qWait(10)
        check("批量任务已结束", not p._busy)
        table = p.txt.toPlainText()
        check("批量评分出对比表", table.count("\n") >= 4 and "R60" in table)
        check("三项都算出来了", len(p._last_rows) == 3, str(len(p._last_rows)))
        scores = [m["S"] for _n, m in p._last_rows]
        check("参考分数与独立工具一致（113.5/42.1/55.2）",
              [round(s, 1) for s in scores] == [113.5, 42.1, 55.2], str(scores))
        check("批量结果会自动切到表格视图", p._last_kind == "table", p._last_kind)

        # JSON 导出结构
        payload = p.json_payload()
        check("JSON 含 model 与 scores", "model" in payload and len(payload["scores"]) == 3)
        row = payload["scores"][0]
        for k in ("name", "S", "S_peak", "R60", "T_hi", "n_chal", "challenges"):
            if k not in row:
                check(f"JSON 含 {k}", False)
                break
        else:
            check("JSON 字段齐全", True)
        check("JSON 可序列化", bool(json.dumps(payload, ensure_ascii=False)))
    else:
        print("[跳过] 找不到 BeatBarScore 参考 CSV")

    # ---------------------------------------------------------- 4) 复制 / PNG
    p._copy()
    clip = QGuiApplication.clipboard().text()
    check("复制到剪贴板内容一致", clip == p.txt.toPlainText(), f"{len(clip)} 字符")

    tmp = tempfile.mkdtemp(prefix="rbar_score_ui_")
    try:
        png = os.path.join(tmp, "card.png")
        name, m = p._last_rows[0]
        from rbar.score import card_png

        card_png(png, m, name, "zh")
        check("PNG 文件已写出", os.path.isfile(png), png)
        img = QImage(png)
        check("PNG 能正常解码且尺寸合理",
              img.width() >= 600 and img.height() >= 400, f"{img.width()}x{img.height()}")

        en = card.render(m, name, "en")
        zh = card.render(m, name, "zh")
        check("中英评分卡都非空且不同", bool(en) and bool(zh) and en != zh)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------------------------------------------------- 5) 空工程提示
    win.doc.project.chart.notes = []
    win.doc.project.chart.sort()
    p.refresh()
    p.rb_project.setChecked(True)
    state_before = p.txt.toPlainText()
    check("刷新后仍显示上一次结果或提示",
          isinstance(state_before, str) and len(state_before) > 0, state_before[:20])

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
