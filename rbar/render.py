"""保留 rbar.render 的渲染器、颜色与形状入口。"""

from .rendering import BarRenderer
from .rendering.primitives import qc, mix, WHITE, BLACK, SHAPE_SQUEEZE, shape_path, shape_radius

__all__ = [
    "BarRenderer", "qc", "mix", "WHITE", "BLACK", "SHAPE_SQUEEZE", "shape_path",
    "shape_radius",
]
