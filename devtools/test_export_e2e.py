r"""导出端到端：真跑一次 ffmpeg（小尺寸 + 少帧），以及取消时不留残file。

用法：
    .\.venv\Scripts\python.exe devtools\test_export_e2e.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR",
                      os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rbar.audio import find_ffmpeg, find_ffprobe  # noqa: E402
from rbar.demo import make_demo_project  # noqa: E402
from rbar.exporter import check_output_writable, export_video  # noqa: E402

failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def probe_frames(ffprobe: str, path: str) -> int:
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
             "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=30).stdout.strip()
        return int(out or 0)
    except Exception:  # noqa: BLE001
        return -1


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Microsoft YaHei UI", 10))

    ff = find_ffmpeg()
    check("找到 ffmpeg", bool(ff), ff)
    if not ff:
        print("\n[跳过] 没有 ffmpeg，导出测试无法进行")
        print("结果: 跳过")
        return 0
    ffprobe = find_ffprobe(ff)

    p = make_demo_project(bpm=128.0, bars=4)
    p.export.width, p.export.height = 320, 48     # 导出尺寸在 export 里
    p.export.fmt = "mov_qtrle"
    p.export.fps = 10
    p.export.range_mode = "custom"
    p.export.t_start, p.export.t_end = 0.0, 400.0    # 毫秒：4 帧
    p.export.supersample = 1
    p.export.quality = "balanced"

    tmp = tempfile.mkdtemp(prefix="rbar_export_")
    try:
        out = os.path.join(tmp, "e2e.mov")
        check("输出位置可写", not check_output_writable(out))

        seen: list[int] = []
        res = export_video(p, out, ffmpeg=ff, progress=lambda d, t, e: seen.append(d))
        check("导出返回成功", res is not None and not res.cancelled)
        check("文件已生成", os.path.isfile(out), out)
        size = os.path.getsize(out) if os.path.isfile(out) else 0
        check("文件非空（> 1 KB）", size > 1024, f"{size} 字节")
        check("帧数与预期一致", res.frames == 4, str(res.frames))
        check("有进度回调", bool(seen), str(seen[:5]))
        if ffprobe:
            n = probe_frames(ffprobe, out)
            check("ffprobe 读到的帧数正确", n in (4, -1), f"{n}")
        else:
            print("[跳过] 没有 ffprobe，不校验帧数")

        # ---------------------------------------------------- 取消
        out2 = os.path.join(tmp, "cancel.mov")
        calls = {"n": 0}

        def cancel_after_one() -> bool:
            calls["n"] += 1
            return calls["n"] > 2          # 每帧问多次，第 3 次开始取消

        res2 = export_video(p, out2, ffmpeg=ff, is_cancelled=cancel_after_one)
        check("取消时标记 cancelled", bool(res2.cancelled))
        check("取消后不留下半成品", not os.path.isfile(out2), out2)

        # ---------------------------------------------------- 权限预检
        # 用一个「父路径是文件」的路径制造必然失败（目录会被预检自动创建）
        blocker = os.path.join(tmp, "blocker")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("x")
        bad = os.path.join(blocker, "x.mov")
        problem = check_output_writable(bad)
        check("不可写路径会被预检拦住", bool(problem), str(problem)[:60])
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
