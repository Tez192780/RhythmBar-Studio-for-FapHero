"""Shared paint descriptions for the editor, timeline, preview and exported frames.

Solid colors keep the original Qt hex format. More complex fills live in the
same string fields so project, preset, undo and style-pack copies stay lossless.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import math

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QBrush, QColor, QGradient, QLinearGradient, QRadialGradient

from .primitives import mix, qc

PREFIX = 'bb1:'
MAX_STOPS = 12


def hex_color(color: QColor) -> str:
    return color.name(QColor.HexArgb if color.alpha() != 255 else QColor.HexRgb)


@dataclass(frozen=True)
class Paint:
    kind: str
    stops: tuple[tuple[int, str], ...]
    angle: int = 0
    seconds: float = 0.0
    reverse: bool = False
    phase: int = 0
    span: int = 360

    def encode(self) -> str:
        if self.kind == 'solid':
            return self.stops[0][1]
        return PREFIX + json.dumps(vars(self), separators=(',', ':'))

    def progress(self, t_ms: float) -> float:
        cycles = t_ms / (self.seconds * 1000) if self.seconds else 0.0
        return (self.phase / 360 + (-cycles if self.reverse else cycles)) % 1

    def sample(self, pos: float, t_ms: float) -> QColor:
        if self.kind == 'rgb':
            base = qc(self.stops[0][1])
            hue = (max(0, base.hueF()) + self.progress(t_ms) + pos * self.span / 360) % 1
            return QColor.fromHsvF(hue, base.saturationF(), base.valueF(), base.alphaF())
        if self.seconds:
            pos = 1 - abs((pos + self.progress(t_ms) * 2) % 2 - 1)
        left, start = self.stops[0]
        for right, end in self.stops[1:]:
            if pos * 1000 <= right:
                return mix(qc(start), qc(end), (pos * 1000 - left) / (right - left))
            left, start = right, end
        return qc(start)


@lru_cache(maxsize=512)
def parse_paint(value: str) -> Paint:
    if isinstance(value, str) and len(value) <= 1024:
        if not value.startswith(PREFIX):
            color = QColor(value)
            if color.isValid():
                return Paint('solid', ((0, hex_color(color)),))
        else:
            try:
                data = json.loads(value[len(PREFIX):])
                stops = tuple((int(pos), hex_color(QColor(code))) for pos, code in data['stops']
                              if isinstance(code, str) and QColor(code).isValid())
                paint = Paint(**{**data, 'stops': stops})
                if len(stops) != len(data['stops']) or not 1 <= len(stops) <= MAX_STOPS:
                    raise ValueError('Invalid stop count')
                if paint.kind == 'rgb':
                    if len(stops) != 1 or stops[0][0] != 0:
                        raise ValueError('Invalid RGB base')
                elif paint.kind in ('linear', 'radial'):
                    positions = [pos for pos, _ in stops]
                    if positions[0] != 0 or positions[-1] != 1000 or positions != sorted(set(positions)):
                        raise ValueError('Invalid gradient stops')
                else:
                    raise ValueError('Invalid paint kind')
                if not all(type(v) is int and 0 <= v <= 360 for v in (paint.angle, paint.phase, paint.span)):
                    raise ValueError('Invalid angle')
                if (type(paint.reverse) is not bool or type(paint.seconds) not in (int, float)
                        or not (paint.seconds == 0 or 0.1 <= paint.seconds <= 120)):
                    raise ValueError('Invalid timing')
                return paint
            except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
                pass
    return Paint('solid', ((0, '#ffffff'),))


def sample_color(value: str, t_ms: float = 0, pos: float = 0.5) -> QColor:
    return parse_paint(value).sample(pos, t_ms)


@lru_cache(maxsize=64)
def _rgb_stops(paint: Paint, t_ms: float) -> tuple[tuple[float, QColor], ...]:
    # Reuse the same samples for every note and glow pass in a frame.
    return tuple((i / 24, paint.sample(i / 24, t_ms)) for i in range(25))


def paint_brush(value: str, rect: QRectF, t_ms: float = 0, opacity: float = 1,
                tint: QColor | None = None, amount: float = 0, *, object_bounds: bool = False) -> QBrush:
    """Create a local-space fill. Motion depends only on timeline time."""
    paint = parse_paint(value)

    def adjusted(color: QColor) -> QColor:
        if opacity == 1 and not amount:
            return color
        alpha = color.alphaF() * opacity
        if tint is not None and amount > 0:
            color = mix(color, tint, amount)
        else:
            color = QColor(color)
        color.setAlphaF(max(0.0, min(1.0, alpha)))
        return color

    if paint.kind == 'solid' or (paint.kind == 'rgb' and paint.span == 0):
        return QBrush(adjusted(paint.sample(0, t_ms)))
    center = rect.center()
    if paint.kind == 'radial':
        radius = max(0.5, math.hypot(rect.width(), rect.height()) * 0.5)
        gradient = QRadialGradient(center, radius)
    else:
        radians = math.radians(paint.angle)
        dx, dy = math.cos(radians), math.sin(radians)
        length = abs(dx) * rect.width() + abs(dy) * rect.height()
        delta = QPointF(dx * length, dy * length)
        start = center - delta * 0.5
        if paint.kind == 'linear' and paint.seconds:
            start -= delta * (paint.progress(t_ms) * 2)
        gradient = QLinearGradient(start, start + delta)
    if paint.kind == 'rgb':
        for pos, color in _rgb_stops(paint, t_ms if paint.seconds else 0):
            gradient.setColorAt(pos, adjusted(color))
    else:
        if paint.seconds:
            gradient.setSpread(QGradient.ReflectSpread)
        if paint.kind == 'radial' and paint.seconds:
            # A translated radial gradient would move its center. Move the stops instead.
            offset = paint.progress(t_ms) * 2
            points = {0.0, 1.0}
            for pos, _ in paint.stops:
                for distance in (pos / 1000, -pos / 1000):
                    point = (distance - offset) % 2
                    if point < 1:
                        points.add(point)
            for point in sorted(points):
                gradient.setColorAt(point, adjusted(paint.sample(point, t_ms)))
        else:
            for pos, code in paint.stops:
                gradient.setColorAt(pos / 1000, adjusted(qc(code)))
    if object_bounds:
        gradient.setCoordinateMode(QGradient.ObjectBoundingMode)
    return QBrush(gradient)
