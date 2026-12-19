"""ffmpeg 查找、音频解码与时长探测。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import numpy as np


DEFAULT_SR = 48000

# 可执行文件名（提示文案/选择对话框用）：Windows 带 .exe，macOS/Linux 不带。
FFMPEG_NAME = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"


# --------------------------------------------------------------------- ffmpeg
def bundled_ffmpeg() -> str:
    """Resolve again on each launch so a portable build can move between drives."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return ""
    folder = os.path.join(os.path.dirname(sys.executable), "ffmpeg", "bin")
    binary = os.path.join(folder, "ffmpeg.exe")
    return binary if os.path.isfile(binary) else ""


def find_ffmpeg() -> str:
    bundled = bundled_ffmpeg()
    if bundled:
        return bundled
    found = shutil.which("ffmpeg")
    if found:
        return found
    exe = FFMPEG_NAME
    candidates = [
        r"C:\Program Files\FFmpeg\bin\ffmpeg.exe",
        r"C:\Program Files (x86)\FFmpeg\bin\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        os.path.join(os.path.dirname(sys.executable), exe),  # 打包版同目录
        # macOS：Homebrew / MacPorts 常见安装位置。从 Finder 启动 .app 时
        # PATH 里没有 brew，只能靠固定路径兜底。
        "/opt/homebrew/bin/ffmpeg",                 # brew（Apple Silicon 默认）
        "/usr/local/bin/ffmpeg",                    # brew（Intel 默认）
        "/opt/homebrew/opt/ffmpeg/bin/ffmpeg",
        "/usr/local/opt/ffmpeg/bin/ffmpeg",
        "/opt/local/bin/ffmpeg",                    # MacPorts
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return ""


def find_ffprobe(ffmpeg: str = "") -> str:
    """找 ffprobe：优先用与给定 ffmpeg 同目录的那个。

    调用方有 settings.ffmpeg（用户手动指定）时必须传进来 —— 否则在
    “ffmpeg 不在 PATH、只在设置里指定”的机器上，视频探测会静默失败。
    """
    ff = ffmpeg or find_ffmpeg()
    if ff:
        probe = "ffprobe.exe" if ff.lower().endswith(".exe") else "ffprobe"
        p = os.path.join(os.path.dirname(ff), probe)
        if os.path.isfile(p):
            return p
    bundled = bundled_ffmpeg()
    if bundled:
        probe = os.path.join(os.path.dirname(bundled), "ffprobe.exe")
        if os.path.isfile(probe):
            return probe
    return shutil.which("ffprobe") or ""


def decode_audio(path: str, sr: int = DEFAULT_SR, ffmpeg: str | None = None, *, is_cancelled=None) -> tuple[np.ndarray, int]:
    """解码成 float32。返回 (samples, sr)，samples 形状 (n,) 单声道或 (n,2) 立体声。"""
    ff = ffmpeg or find_ffmpeg()
    if not ff:
        raise RuntimeError(f"找不到 {FFMPEG_NAME}，请在「设置」里指定路径")
    cmd = [
        ff, "-v", "error", "-nostdin", "-i", path,
        "-vn", "-sn", "-dn",
        "-f", "f32le", "-acodec", "pcm_f32le", "-ac", "2", "-ar", str(sr), "-",
    ]
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags) as proc:
        deadline = time.monotonic() + 1800
        try:
            while True:
                if is_cancelled and is_cancelled():
                    raise RuntimeError("已取消")
                if time.monotonic() >= deadline:
                    raise TimeoutError("音频解码超时")
                try:
                    raw, stderr = proc.communicate(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    if proc.returncode != 0:
        msg = stderr.decode("utf-8", "ignore").strip().splitlines()
        raise RuntimeError("音频解码失败：" + (msg[-1] if msg else "未知错误"))
    data = np.frombuffer(raw, dtype=np.float32)
    if data.size % 2:
        data = data[:-1]
    return data.reshape(-1, 2), sr


def audio_duration_ms(path: str, ffprobe: str | None = None) -> float:
    fp = ffprobe or find_ffprobe()
    if not fp:
        return 0.0
    try:
        out = subprocess.run(
            [fp, "-v", "error", "-show_entries", "format=duration", "-of",
             "default=nw=1:nk=1", path],
            capture_output=True, timeout=20, creationflags=0x08000000 if os.name == "nt" else 0,
        ).stdout.decode("utf-8", "ignore").strip()
        return float(out) * 1000.0
    except Exception:
        return 0.0
