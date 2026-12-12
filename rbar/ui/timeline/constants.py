"""时间轴轨道尺寸、颜色、吸附选项与时间格式。"""

from __future__ import annotations

from PySide6.QtGui import QColor


GUTTER = 108
BPM_H = 22
RULER_H = 20
ROW_H = 26
WAVE_MIN = 46
FILM_H = 58
SPEC_MIN = 76
VIDEO_H = 58
AUDIO_WAVE_H = 52
AUDIO_SPEC_H = 58
FX_H = 30
NOTE_W = 9
CLIP_SNAP_PX = 8.0

BG = QColor("#191b1f")
BG_ROW = QColor("#212429")
BG_ROW_ALT = QColor("#1d2025")
BG_ROW_ACTIVE = QColor("#2a3038")
GRID = QColor("#2f343c")
GRID_BAR = QColor("#464e59")
GRID_SUB = QColor("#262b32")
WAVE = QColor("#3f5f7a")
WAVE_EDGE = QColor("#5f8cb0")
RULER_BG = QColor("#14161a")
RULER_FG = QColor("#8b949e")
PLAYHEAD = QColor("#ff3b5c")
SEL = QColor("#ffffff")
LOOP = QColor("#3fd2ea")
RANGE_C = QColor("#7ec8ff")
BPM_BG = QColor("#1b1e23")

# 吸附网格选项：显示名 -> 每拍切几格
SNAP_CHOICES = [
    ("四分音符", 1.0),
    ("八分音符", 2.0),
    ("八分三连", 3.0),
    ("十六分", 4.0),
    ("十六三连", 6.0),
    ("三十二分", 8.0),
    ("六十四分", 16.0),
    ("不吸附", 0.0),
]


def fmt_time(ms: float) -> str:
    if ms < 0:
        ms = 0.0
    total = ms / 1000.0
    m = int(total // 60)
    s = total - m * 60
    return f"{m}:{s:06.3f}"
