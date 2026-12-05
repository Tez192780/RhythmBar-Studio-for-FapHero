r"""工程存读往返 + 旧格式兼容。

用法：
    .\.venv\Scripts\python.exe devtools\test_project_io.py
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
os.environ.setdefault("QT_QPA_FONTDIR",
                      os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rbar.demo import make_demo_project  # noqa: E402
from rbar.model import Project, RenderSettings, StatSegment  # noqa: E402
from rbar.theme import FadeSettings, JudgeSegment  # noqa: E402

failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Microsoft YaHei UI", 10))

    p = make_demo_project(bpm=128.0, bars=16)
    # 造一份“全功能”工程：音符 + 判定区分段 + 统计分段 + 计数/进度条设置
    p.theme.segments = [JudgeSegment(0.0, 4000.0), JudgeSegment(4000.0, 0.0)]
    p.theme.fade = FadeSettings(enabled=True, ms=350.0, scope="judge_axes")
    p.render.stat_segments = [StatSegment(0.0, 3000.0), StatSegment(3000.0, 0.0)]
    p.render.beat_counter = True
    p.render.beat_counter_x, p.render.beat_counter_y = 0.2, 0.3
    p.render.beat_counter_show_phase = True
    p.render.progress_bar = True
    p.render.progress_mode = "seg_time"
    p.render.watermark_text = "水印测试"

    tmp = tempfile.mkdtemp(prefix="rbar_io_")
    try:
        path = os.path.join(tmp, "roundtrip.rbarproj")
        p.save(path)
        check("工程文件已写出", os.path.isfile(path), path)

        q = Project.load(path)
        check("音符数一致", len(q.chart.notes) == len(p.chart.notes),
              f"{len(q.chart.notes)} vs {len(p.chart.notes)}")
        check("音符时间一致",
              [round(n.t, 3) for n in q.chart.notes] == [round(n.t, 3) for n in p.chart.notes])
        check("判定区分段一致",
              [(s.start_ms, s.end_ms) for s in q.theme.segments]
              == [(s.start_ms, s.end_ms) for s in p.theme.segments])
        check("淡入淡出设置一致",
              q.theme.fade.enabled and abs(q.theme.fade.ms - 350.0) < 1e-9
              and q.theme.fade.scope == "judge_axes")
        check("统计分段一致",
              [(s.start_ms, s.end_ms) for s in q.render.stat_segments]
              == [(s.start_ms, s.end_ms) for s in p.render.stat_segments])
        check("计数与进度条设置一致",
              q.render.beat_counter and abs(q.render.beat_counter_x - 0.2) < 1e-9
              and q.render.beat_counter_show_phase and q.render.progress_bar
              and q.render.progress_mode == "seg_time")
        check("水印一致", q.render.watermark_text == "水印测试")

        # ---------------------------------------------------- 旧格式兼容
        old = {
            "beat_counter": True,
            "beat_counter_pos": "top_left",
            "beat_counter_size": 0.18,
            "post_speed": 2.0,
        }
        rs = RenderSettings.from_dict(old)
        check("旧工程四角位置换算成坐标",
              abs(rs.beat_counter_x - 0.04) < 1e-9 and abs(rs.beat_counter_y - 0.10) < 1e-9,
              f"({rs.beat_counter_x}, {rs.beat_counter_y})")
        check("旧工程其它字段保留", abs(rs.post_speed - 2.0) < 1e-9)

        explicit = RenderSettings.from_dict(
            {"beat_counter_pos": "top_left", "beat_counter_x": 0.7, "beat_counter_y": 0.6})
        check("显式 x/y 优先于四角位置",
              abs(explicit.beat_counter_x - 0.7) < 1e-9, str(explicit.beat_counter_x))

        # 1.1.1 时代没有 segments / fade / stat_segments 的工程
        legacy = {"app": "rbar", "version": 1, "chart": {"notes": [
            {"t": 0, "type": "cyan", "lane": 0},
            {"t": 500, "type": "magenta", "lane": 0}]}}
        legacy_path = os.path.join(tmp, "legacy.rbarproj")
        with open(legacy_path, "w", encoding="utf-8") as f:
            json.dump(legacy, f, ensure_ascii=False)
        lp = Project.load(legacy_path)
        check("缺字段的老工程能打开", len(lp.chart.notes) == 2)
        check("老工程补出默认分段", lp.theme.segments == [] and lp.render.stat_segments == [])

        # 旧哑铃参数迁移（db_top_y / db_bottom_y）
        legacy_theme = json.loads(json.dumps(p.theme.to_dict()))
        legacy_theme["judge"].pop("db_idle_in_ms", None)
        legacy_theme["judge"].pop("db_idle_out_ms", None)
        legacy_theme["judge"]["db_idle_glide_ms"] = 640.0
        from rbar.theme import Theme

        th = Theme.from_dict(legacy_theme)
        check("旧 db_idle_glide_ms 迁移成进/出两个时长",
              abs(th.judge.db_idle_in_ms - 640.0) < 1e-9
              and abs(th.judge.db_idle_out_ms - 640.0) < 1e-9,
              f"{th.judge.db_idle_in_ms}/{th.judge.db_idle_out_ms}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if failures:
        print(f"结果: {len(failures)} 项失败 -> {', '.join(failures)}")
        return 1
    print("结果: 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
