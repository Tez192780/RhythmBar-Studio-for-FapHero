r"""外观面板：判定区选项按样式过滤 + 「显示全部选项」开关。

用法：
    .\.venv\Scripts\python.exe devtools\test_mode_ui.py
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
    win = MainWindow(AppSettings())
    win.show()
    p = win.panel_style

    def hidden_rows() -> int:
        return sum(1 for lw, fw in p._diamond_rows if fw.isHidden())

    total = len(p._diamond_rows)
    check("能收集到菱形专属选项行", total >= 15, f"{total} 行")

    p.cb_judge_mode.setCurrentIndex(p.cb_judge_mode.findData("diamond"))
    app.processEvents()
    check("菱形模式：菱形选项可见", hidden_rows() == 0, f"隐藏 {hidden_rows()}/{total}")
    check("菱形模式：哑铃参数组隐藏", p.box_db.isHidden())
    credit = p.lbl_judge_credit
    check("菱形模式：显示两个参考链接", credit.openExternalLinks()
          and 'href="https://x.com/lesmakerfh"' in credit.text()
          and 'href="https://x.com/FhPixel"' in credit.text()
          and "Fesutora" not in credit.text())

    p.cb_judge_mode.setCurrentIndex(p.cb_judge_mode.findData("dumbbell"))
    app.processEvents()
    check("哑铃模式：菱形选项全部隐藏", hidden_rows() == total, f"隐藏 {hidden_rows()}/{total}")
    check("哑铃模式：哑铃参数组显示", not p.box_db.isHidden())
    check("哑铃模式：只显示 Fesutora 链接", 'href="https://www.iwara.tv/profile/fesutora"' in credit.text()
          and credit.text().count("href=") == 1)
    check("哑铃模式：通用项仍然可见（判定窗口）", not p.sl_window.isHidden())
    check("哑铃模式：通用项仍然可见（染色强度）", not p.sl_tint.isHidden())

    p.chk_show_all.setChecked(True)
    app.processEvents()
    check("显示全部：菱形选项全部出现", hidden_rows() == 0, f"隐藏 {hidden_rows()}/{total}")
    check("显示全部：哑铃参数组也出现", not p.box_db.isHidden())

    p.chk_show_all.setChecked(False)
    app.processEvents()
    check("关掉显示全部后回到哑铃模式的过滤结果", hidden_rows() == total,
          f"隐藏 {hidden_rows()}/{total}")

    p.cb_judge_mode.setCurrentIndex(p.cb_judge_mode.findData("diamond"))
    app.processEvents()
    check("切回菱形模式后选项恢复可见", hidden_rows() == 0, f"隐藏 {hidden_rows()}/{total}")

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
