"""导出：离屏渲染 -> BGRA 原始帧 -> ffmpeg 管道 -> 带透明通道的视频。

支持：
  * MOV / ProRes 4444      (yuva444p10le)  —— PR/AE/达芬奇
  * MOV / QuickTime RLE    (argb)          —— 剪映等，纯色图形体积很小
  * WebM / VP9 alpha       (yuva420p)
  * WebM / VP8 alpha       (yuva420p)
  * PNG 序列               (rgba)
  * MP4 / 黑底 H.264       (无透明，剪辑里用滤色模式)
"""

from __future__ import annotations

import logging
import os
import tempfile
import uuid
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from .audio import FFMPEG_NAME, find_ffmpeg
from .model import Project
from .tasks import PipeWatch
from .render import BarRenderer
from .rendering.colors import paint_brush

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ------------------------------------------------------------ 输出位置可写性
def check_output_writable(out_path: str, *, sequence: bool = False) -> str:
    """在开渲染之前先确认输出位置能写。

    返回空字符串 = 可以写；否则返回一句能直接给用户看的原因。
    （Windows 上「拒绝访问」常见于：目标在受保护目录、被 Windows「受控文件夹访问」
    拦截、文件被播放器占用、或目录只读。）
    """
    raw = str(out_path or "").strip()
    if not raw:
        return "没有指定输出文件"
    path = os.path.abspath(raw)
    folder = path if sequence else os.path.dirname(path) or "."
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as e:
        return f"无法创建目录 {folder}：{e.strerror or e}"
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".rbar-probe-") as f:
            f.write(b"0")
    except OSError as e:
        return f"目录不可写 {folder}：{e.strerror or e}"
    if not sequence and os.path.exists(path):
        try:
            with open(path, "ab"):
                pass
        except OSError as e:
            return f"目标文件被占用或只读 {path}：{e.strerror or e}"
    return ""


def _permission_hint(errors: list[str], out_path: str) -> str:
    """从 ffmpeg 的报错里认出权限类问题，给一句人话建议。"""
    blob = "\n".join(errors).lower()
    if "permission denied" in blob or "access is denied" in blob or "拒绝访问" in blob:
        return ("\n\n输出位置写不进去（Permission denied）。常见原因：\n"
                "· 目标文件夹是受保护目录（Program Files、系统盘根目录等）\n"
                "· 被 Windows「受控文件夹访问 / 勒索软件防护」拦住了\n"
                f"  （安全中心 → 病毒和威胁防护 → 管理勒索软件防护 → 允许应用通过）\n"
                "· 同名文件正在被播放器/剪辑软件占用\n"
                f"\n换个目录试试，例如「视频」或桌面：{out_path}")
    return ""



# ------------------------------------------------------------------ 命令构建
def _quality_preset(fmt: str, quality: str) -> list[str]:
    q = quality if quality in ("fast", "balanced", "high") else "high"
    if fmt == "mov_prores":
        qs = {"fast": 10, "balanced": 7, "high": 4}[q]
        return ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                "-alpha_bits", "8", "-vendor", "apl0", "-qscale:v", str(qs)]
    if fmt == "mov_qtrle":
        return ["-c:v", "qtrle", "-pix_fmt", "argb"]
    if fmt == "webm_vp9":
        cu = {"fast": 5, "balanced": 3, "high": 2}[q]
        crf = {"fast": 36, "balanced": 30, "high": 24}[q]
        return ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0",
                "-lag-in-frames", "0", "-b:v", "0", "-crf", str(crf), "-cpu-used", str(cu),
                "-row-mt", "1", "-tile-columns", "2", "-deadline", "good"]
    if fmt == "webm_vp8":
        cu = {"fast": 5, "balanced": 3, "high": 1}[q]
        crf = {"fast": 16, "balanced": 12, "high": 8}[q]
        return ["-c:v", "libvpx", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0",
                "-b:v", "0", "-crf", str(crf), "-qmin", "0", "-qmax", "50",
                "-cpu-used", str(cu), "-deadline", "good"]
    if fmt == "png_seq":
        lvl = {"fast": 1, "balanced": 4, "high": 6}[q]
        return ["-c:v", "png", "-pix_fmt", "rgba", "-compression_level", str(lvl)]
    if fmt == "mp4_black":
        preset = {"fast": "veryfast", "balanced": "medium", "high": "slow"}[q]
        crf = {"fast": 20, "balanced": 17, "high": 14}[q]
        return ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", preset, "-crf", str(crf),
                "-movflags", "+faststart"]
    raise ValueError(f"未知导出格式：{fmt}")


def has_alpha(fmt: str) -> bool:
    return fmt != "mp4_black"


# 实测参考系数（字节 / 像素 / 帧）：1920×120 演示工程，透明条。
# 画面内容（渐变/噪点/长条）会明显影响实际体积，这里只用于给用户一个量级。
_SIZE_BYTES_PER_PIXEL = {
    "mov_prores": 0.245,
    "mov_qtrle": 0.110,
    "webm_vp9": 0.0052,
    "webm_vp8": 0.0090,
    "png_seq": 0.35,
    "mp4_black": 0.0030,
}


def estimate_size_mb(fmt: str, w: int, h: int, frames: int) -> float:
    """粗略估算导出体积（MB），用于界面提示；实际以文件为准。"""
    factor = _SIZE_BYTES_PER_PIXEL.get(fmt, 0.11)
    return max(0.0, float(w) * float(h) * max(0, int(frames)) * factor / 1048576.0)


def build_command(fmt: str, w: int, h: int, fps: int, quality: str, out_path: str, ffmpeg: str) -> list[str]:
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgra",
        "-s", f"{w}x{h}", "-r", str(int(fps)), "-i", "-",
        "-an",
    ]
    cmd += _quality_preset(fmt, quality)
    cmd += [out_path]
    return cmd


# ------------------------------------------------------------------ 时间范围
def compute_range(project: Project, audio_duration_ms: float = 0.0) -> tuple[float, float]:
    ex = project.export
    audio_duration_ms = audio_duration_ms or project.media_end_ms()
    if ex.range_mode == "custom" and ex.t_end > ex.t_start:
        return float(ex.t_start), float(ex.t_end)
    lo, hi = project.chart.bounds()
    lead = float(project.render.approach_s) * 1000.0 + 150.0
    if ex.range_mode == "song":
        end = audio_duration_ms or (hi + ex.padding_ms)
        return 0.0, max(100.0, end)
    if ex.range_mode == "notes":
        if len(project.chart) == 0:
            return 0.0, max(1000.0, audio_duration_ms)
        return max(0.0, lo - lead), min(audio_duration_ms or 1e12, hi + float(ex.padding_ms))
    return 0.0, max(1000.0, audio_duration_ms or hi + 1000.0)


# ------------------------------------------------------------------ 画布布局
def bar_rect(project: Project, w: float, h: float) -> tuple[float, float, float, float]:
    """把节奏条按它自己的宽高比放进导出画布（整帧导出时不会把音符拉成巨型）。

    返回 (x, y, 宽, 高)。
    """
    rs = project.render
    ar = max(0.2, float(rs.width) / max(1.0, float(rs.height)))
    bw = float(w)
    bh = bw / ar
    if bh > h:
        bh = float(h)
        bw = bh * ar
    x = (w - bw) * 0.5
    va = getattr(project.export, "bar_valign", "center")
    if va == "top":
        y = 0.0
    elif va == "bottom":
        y = h - bh
    else:
        y = (h - bh) * 0.5
    return (x, y, bw, bh)


def draw_canvas(p, project: Project, w: int, h: int, t_ms: float, ss: int,
                solid: QColor | str | None, renderer: BarRenderer | None = None) -> None:
    """在 w×h 逻辑画布上画一帧（ss 为超采样倍数）。

    renderer 可复用（导出循环里只建一次），否则底板位图缓存每帧都会失效。
    背景按输出画布计算一次，避免透明色被重复叠加。
    """
    p.save()
    canvas = QRectF(0, 0, float(w) * ss, float(h) * ss)
    p.setCompositionMode(QPainter.CompositionMode_Source)
    background = paint_brush(solid, canvas, t_ms) if isinstance(solid, str) else solid
    p.fillRect(canvas, background if background is not None else Qt.transparent)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    x, y, bw, bh = bar_rect(project, float(w), float(h))
    p.translate(x * ss, y * ss)
    r = renderer or BarRenderer(project)
    r.p = project
    r.render(p, bw * ss, bh * ss, t_ms, clear=False)
    p.restore()


def _solid_for(background: str, bg_color: str, fmt: str) -> QColor | str | None:
    if background == "color":
        return bg_color
    if background == "black":
        return QColor(0, 0, 0)
    if background == "white":
        return QColor(255, 255, 255)
    if not has_alpha(fmt):
        return QColor(0, 0, 0)
    return None


# ------------------------------------------------------------------ 单帧渲染
def render_frame_image(project: Project, t_ms: float, w: int, h: int, supersample: int = 1,
                       background: str = "transparent", bg_color: str = "#000000") -> QImage:
    ss = max(1, int(supersample))
    img = QImage(int(w) * ss, int(h) * ss, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    try:
        draw_canvas(p, project, int(w), int(h), t_ms, ss, _solid_for(background, bg_color, "still"))
    finally:
        p.end()
    if ss > 1:
        img = img.scaled(int(w), int(h), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return img.convertToFormat(QImage.Format_ARGB32)


def export_still(project: Project, t_ms: float, path: str, w: int | None = None, h: int | None = None,
                 supersample: int | None = None) -> str:
    ex = project.export
    img = render_frame_image(
        project, t_ms, w or ex.width, h or ex.height,
        supersample if supersample is not None else ex.supersample,
        ex.background, ex.bg_color,
    )
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(path))) as tmp:
        staged = os.path.join(tmp, "still.png")
        if not img.save(staged):
            raise RuntimeError(f"无法写入图片：{path}")
        os.replace(staged, path)
    return path


# ------------------------------------------------------------------ 主导出
@dataclass
class ExportResult:
    path: str
    frames: int
    seconds: float
    cancelled: bool = False


def export_video(
    project: Project,
    out_path: str,
    *,
    ffmpeg: str = "",
    progress: Callable[[int, int, float], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    audio_duration_ms: float = 0.0,
) -> ExportResult:
    """把工程导出成视频。progress(已完成帧, 总帧数, 预计剩余秒)。"""
    ex = project.export
    ff = ffmpeg or find_ffmpeg()
    if not ff:
        raise RuntimeError(f"找不到 {FFMPEG_NAME}，请在「设置」里指定路径")

    w = max(2, int(ex.width) - int(ex.width) % 2)
    h = max(2, int(ex.height) - int(ex.height) % 2)
    fps = max(1, int(ex.fps))
    t0, t1 = compute_range(project, audio_duration_ms)
    total = max(1, int(round((t1 - t0) / 1000.0 * fps)))

    sequence = ex.fmt == "png_seq"
    problem = check_output_writable(out_path, sequence=sequence)
    if problem:
        raise RuntimeError("无法写入输出文件：\n" + problem)
    dest = os.path.abspath(out_path)
    folder = dest if sequence else os.path.dirname(dest)
    # 同卷暂存，不让 ffmpeg 直接打开用户的文件。序列按次发布到全新子目录。
    with tempfile.TemporaryDirectory(dir=folder, prefix=".rbar-export-") as tmp:
        if sequence:
            staged = os.path.join(tmp, "frames")
            os.mkdir(staged)
            target = os.path.join(staged, "frame_%05d.png")
        else:
            target = os.path.join(tmp, "video" + os.path.splitext(dest)[1])
        result = _encode(project, target, ff, w, h, fps, t0, total, progress, is_cancelled)
        result.path = dest
        if result.cancelled or (is_cancelled and is_cancelled()):
            result.cancelled = True
            return result
        if sequence:
            if any(not os.path.getsize(os.path.join(staged, f"frame_{n:05d}.png"))
                   for n in range(1, total + 1)):
                raise RuntimeError("PNG 序列输出不完整")
            published = os.path.join(dest, "frames-" + uuid.uuid4().hex[:12])
            os.rename(staged, published)
            result.path = os.path.join(published, "frame_%05d.png")
        else:
            if not os.path.getsize(target):
                raise RuntimeError("编码器未生成有效文件")
            os.replace(target, dest)
        return result


def _encode(project, out_path, ff, w, h, fps, t0, total, progress, is_cancelled):
    ex = project.export
    cmd = build_command(ex.fmt, w, h, fps, ex.quality, out_path, ff)

    errors: list[str] = []

    def _read_stderr(pipe) -> None:
        try:
            for line in iter(pipe.readline, b""):
                if line:
                    errors.append(line.decode("utf-8", "ignore").rstrip())
                    del errors[:-12]
        except Exception as exc:
            logging.debug("读取编码器错误信息失败：%s", exc)

    ss = max(1, int(ex.supersample))
    img = QImage(w * ss, h * ss, QImage.Format_ARGB32_Premultiplied)
    solid = _solid_for(ex.background, ex.bg_color, ex.fmt)
    renderer = BarRenderer(project)
    frame_bytes = w * h * 4
    started = time.time()
    done = 0
    cancelled = False

    if img.isNull():
        raise MemoryError("导出画布过大，无法分配内存")
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        creationflags=CREATE_NO_WINDOW,
    )
    assert proc.stdin is not None and proc.stderr is not None
    th = threading.Thread(target=_read_stderr, args=(proc.stderr,), daemon=True)
    th.start()
    watch = PipeWatch(proc, is_cancelled)

    try:
        for i in range(total):
            if is_cancelled is not None and is_cancelled():
                cancelled = True
                break
            t_ms = t0 + i * 1000.0 / fps
            img.fill(Qt.transparent)
            p = QPainter(img)
            try:
                draw_canvas(p, project, w, h, t_ms, ss, solid, renderer)
            finally:
                p.end()
            if ss > 1:
                out = img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            else:
                out = img
            if out.format() != QImage.Format_ARGB32:
                out = out.convertToFormat(QImage.Format_ARGB32)
            buf = out.constBits()
            if len(buf) != frame_bytes:  # 有行对齐时按行裁剪
                stride = out.bytesPerLine()
                buf = b"".join(buf[y * stride: y * stride + w * 4] for y in range(h))
            proc.stdin.write(buf)
            watch.touch()
            done += 1
            if progress is not None and (done % 5 == 0 or done == total):
                elapsed = time.time() - started
                eta = (elapsed / done) * (total - done) if done else 0.0
                progress(done, total, eta)
        proc.stdin.close()
        code = proc.wait(timeout=120)
        th.join(timeout=1.0)
        if cancelled or (is_cancelled and is_cancelled()):
            return ExportResult(out_path, done, time.time() - started, True)
        if code != 0:
            tail = "\n".join(errors[-6:]) or f"ffmpeg 退出码 {code}"
            raise RuntimeError("导出失败：\n" + tail + _permission_hint(errors, out_path))
    except OSError as exc:
        if is_cancelled and is_cancelled():
            return ExportResult(out_path, done, time.time() - started, True)
        if watch.timed_out:
            raise TimeoutError("视频编码超时") from exc
        th.join(timeout=1.0)
        tail = "\n".join(errors[-6:])
        raise RuntimeError("ffmpeg 提前退出：\n" + tail + _permission_hint(errors, out_path))
    finally:
        watch.close()
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        try:
            proc.stdin.close()
        except OSError as exc:
            logging.debug("编码器管道已关闭：%s", exc)
        th.join(timeout=1.0)
        proc.stderr.close()

    if progress is not None:
        progress(done, total, 0.0)
    return ExportResult(out_path, done, time.time() - started, False)
