"""BeatBar 难度评分（内置版）。

移植自独立工具 **BeatBar Difficulty Scorer v0.10**（MIT，作者见 ``NOTICE``）。
提供：

* :func:`score_project` —— 直接给内存里的工程打分（不落盘）
* :func:`score_file`    —— 给 ``.csv`` / ``.rbarproj`` 文件打分
* :func:`card_text`     —— 评分卡文本（三语）
* :func:`card_png`      —— 评分卡 PNG（Qt 绘制）

移植版本与独立工具**逐指标一致**，由 ``devtools/test_score.py`` 对拍保证。
"""
from __future__ import annotations

from . import card, data, i18n, model
from .data import from_project, load_csv, load_rbarproj, score_file, score_project
from .model import MODEL_VERSION, level_index, level_of

VERSION = MODEL_VERSION

__all__ = [
    "VERSION", "MODEL_VERSION", "card", "data", "i18n", "model",
    "score_project", "score_file", "load_csv", "load_rbarproj", "from_project",
    "card_text", "card_png", "level_index", "level_of", "table_text",
]


def card_text(m, name: str = "", lang: str = "zh", note: str = "") -> str:
    return card.render(m, name, lang, note)


def table_text(rows, lang: str = "zh") -> str:
    return card.table(rows, lang)


def lang_for(ui_lang: str) -> str:
    """把主程序语言映射到评分器语言。"""
    return ui_lang if ui_lang in i18n.T else "zh"


def card_png(path: str, m, name: str = "", lang: str = "zh") -> str:
    """把评分卡画成 PNG（深色卡片，等宽字体）。返回写入路径。"""
    from .png import render_card_png

    return render_card_png(path, m, name, lang)
