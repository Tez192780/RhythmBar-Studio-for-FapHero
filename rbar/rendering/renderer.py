"""预览与导出复用的离屏渲染入口；逻辑尺寸由调用方提供。"""

from __future__ import annotations

import os
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QImage
from ..model import Project
from .geometry import BarGeometry
from .background import BackgroundLayer
from .overlays import OverlayLayer
from .effects import EffectLayer
from .judge import JudgeLayer
from .feedback import HitFeedback
from .notes import NoteLayer


class BarRenderer(
    BarGeometry, BackgroundLayer, HitFeedback, JudgeLayer, NoteLayer, OverlayLayer, EffectLayer,
):
    """一个渲染实例持有项目和缓存，所有图层共享同一坐标系和绘制顺序。"""

    def __init__(self, project: Project):
        self.p = project
        self.frame_ms = 0.0
        self._stat_source = None
        self._stat_order = []
        self._plate_key: tuple | None = None
        self._plate_pm = None
        self._style_cache: dict = {}      # 键：音符类型/残影类型 + 描边宽度
        self._style_sig: tuple | None = None
        self._image_cache: dict[tuple[str, float], QImage | None] = {}

    def _pixmap(self, path: str) -> QImage | None:
        """加载并缓存用户皮肤图；支持文件路径和 data URI（工程文件嵌入的 base64）。
        文件缺失或解码失败时返回 None，调用方回退到形状渲染。
        """
        if not path:
            return None
        if path.startswith("data:"):
            # data URI：格式 "data:<mime>;base64,<data>"
            key = (path, 0.0)  # 同尺寸皮肤可能有相同的 PNG 头和长度
            if key in self._image_cache:
                return self._image_cache[key]
            try:
                _header, b64 = path.split(",", 1)
                import base64
                raw = base64.b64decode(b64)
                pm = QImage()
                pm.loadFromData(raw)
                if pm.isNull():
                    pm = None
            except Exception:
                pm = None
            self._image_cache[key] = pm
            return pm
        try:
            ap = os.path.abspath(path)
            mtime = os.path.getmtime(ap)
        except OSError:
            return None
        key = (ap, mtime)
        if key in self._image_cache:
            return self._image_cache[key]
        pm = QImage(ap)
        if pm.isNull():
            pm = None
        self._image_cache[key] = pm
        return pm

    def _image_rect(self, x: float, y: float, box: float, pm: QImage) -> QRectF:
        """在 box×box 的框内按原始比例居中放置图片。"""
        iw, ih = max(1, pm.width()), max(1, pm.height())
        scale = min(box / iw, box / ih)
        w, h = iw * scale, ih * scale
        return QRectF(x - w / 2.0, y - h / 2.0, w, h)

    # --------------------------------------------------------------- 主入口
    def render(self, p: QPainter, w: float, h: float, t_ms: float, *,
               solid_bg: QColor | None = None, clear: bool = True) -> None:
        self.frame_ms = t_ms
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        rect = QRectF(0, 0, w, h)
        if solid_bg is not None:
            p.fillRect(rect, solid_bg)
        elif clear:
            # Source 模式的透明填充 = 快速清零，比 SourceOver 混合便宜得多
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(rect, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        # 画面震动：清屏之后再位移，保证边缘不会留下未擦除的残像
        effects = self._active_effects(t_ms)
        sx, sy = self._shake_offset(t_ms, effects)
        if sx or sy:
            p.translate(sx * w, sy * h)
        if self.th.plate.mode == "plate":
            self._draw_plate(p, w, h)
        dip = self.fade_dip(t_ms)
        fd = getattr(self.th, "fade", None)
        scope = str(getattr(fd, "scope", "judge") or "judge") if fd is not None else "judge"
        axis_alpha = dip if scope in ("judge_axes", "all") else 1.0
        # 判定菱形勾了「置于中轴线图层之下」时，中轴线改到菱形之后画，
        # 于是中轴线盖在菱形上方；其余情况仍画在最底层。
        defer_axis = bool(getattr(self.th.judge, "dia_below", False))
        if not defer_axis:
            self._draw_axis(p, w, h, alpha_scale=axis_alpha)
        if self.rs.ticks != "off":
            self._draw_ticks(p, w, h, t_ms)
        # 分段：菱形层画在音符下面，哑铃层画在音符上面；过渡时两层交叉淡化
        layers = self.judge_layers(t_ms)

        def is_dumbbell(style) -> bool:
            return str(getattr(style, "mode", "diamond")) == "dumbbell"

        pre = [(s, o) for s, o in layers if not is_dumbbell(s)]
        post = [(s, o) for s, o in layers if is_dumbbell(s)]
        self._draw_judge_layers(p, w, h, t_ms, pre, draw_mini=not defer_axis)
        if defer_axis:
            self._draw_axis(p, w, h, alpha_scale=axis_alpha,
                            skip=self._axis_blockers(t_ms, w, h))
            # 中轴线只压大菱形：小菱形补画在轴线之上
            orig_judge = self.th.judge
            try:
                for style, op in pre:
                    if op <= 0.002:
                        continue
                    self.th.judge = style
                    p.setOpacity(max(0.0, min(1.0, op)))
                    self._draw_judge_mini(p, w, h, t_ms)
            finally:
                self.th.judge = orig_judge
                p.setOpacity(1.0)
        self._draw_effects(p, w, h, t_ms, effects, behind_notes=True)
        note_alpha = dip if scope == "all" else 1.0
        if note_alpha < 0.999:
            p.setOpacity(max(0.0, note_alpha))
        self._draw_notes(p, w, h, t_ms)
        if note_alpha < 0.999:
            p.setOpacity(1.0)
        self._draw_judge_layers(p, w, h, t_ms, post)
        self._draw_overlays(p, w, h, t_ms)
        self._draw_effects(p, w, h, t_ms, effects)
