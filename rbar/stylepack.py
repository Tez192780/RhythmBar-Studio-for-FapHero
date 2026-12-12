"""样式包（.rbarstyle）：把外观 + 节奏条参数存成独立文件，方便复用与分享。

样式包里包含 theme（含已嵌入的皮肤 base64）与 render（条带尺寸、流向、流速等），
精简样式包仅包含音符类型、判定点及判定分段；导入时保留其余外观与渲染参数。
"""

from __future__ import annotations

import copy
import json
import math
import os

from .model import Project, RenderSettings
from .storage import write_json
from .theme import Theme

STYLE_EXT = ".rbarstyle"
STYLE_APP = "rbar-style"
STYLE_VERSION = 1
NOTE_STYLE = "notes_and_judge"
NOTE_FIELDS = ("styles", "order", "judge", "segments", "fade")


def build_pack(theme: Theme, render: RenderSettings, name: str = "", *, notes_only=False) -> dict:
    data = {
        "app": STYLE_APP,
        "version": STYLE_VERSION,
        "name": name or "样式包",
        "theme": theme.to_dict(),
    }
    if notes_only:
        data["scope"] = NOTE_STYLE
        data["theme"] = {key: data["theme"][key] for key in NOTE_FIELDS}
        data["render"] = {"judge_ratio": render.judge_ratio}
    else:
        data["render"] = render.to_dict()
    return data


def save_pack(theme: Theme, render: RenderSettings, path: str, name: str = "", *, notes_only=False) -> str:
    path = os.path.abspath(path)
    if not path.lower().endswith(STYLE_EXT):
        path += STYLE_EXT
    data = build_pack(theme, render, name or os.path.splitext(os.path.basename(path))[0],
                      notes_only=notes_only)
    write_json(path, data)
    return path


def load_pack(path: str, *, target: Project | None = None) -> tuple[Theme, RenderSettings, str]:
    """读取样式包，返回 (theme, render, 名称)。格式不对时抛 ValueError。"""
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise ValueError("样式包格式不正确")
    if d.get("app") not in (STYLE_APP, None):
        raise ValueError("这不是样式包文件")
    theme_d = d.get("theme")
    if not isinstance(theme_d, dict):
        raise ValueError("样式包里没有外观数据")
    render_d = d.get("render")
    if d.get("scope") == NOTE_STYLE:
        if not all(key in theme_d for key in NOTE_FIELDS) or not isinstance(render_d, dict):
            raise ValueError("音符与判定样式包不完整")
        imported = Theme.from_dict({key: theme_d[key] for key in NOTE_FIELDS})
        theme = copy.copy(target.theme) if target else Theme()
        render = copy.copy(target.render) if target else RenderSettings()
        for key in NOTE_FIELDS:
            setattr(theme, key, getattr(imported, key))
        ratio = render_d.get("judge_ratio")
        if not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or not 0 <= ratio <= 1:
            raise ValueError("判定点位置无效")
        render.judge_ratio = float(ratio)
        # 不让原工程中仍被音符使用的自定义类型从编辑器消失。
        if target:
            for note in target.chart.notes:
                if note.type not in theme.styles and note.type in target.theme.styles:
                    theme.styles[note.type] = copy.deepcopy(target.theme.styles[note.type])
                    theme.order.append(note.type)
    elif d.get("scope") is None:
        theme = Theme.from_dict(theme_d)
        render = RenderSettings.from_dict(render_d if isinstance(render_d, dict) else {})
    else:
        raise ValueError("不支持的样式包类型")
    return theme, render, str(d.get("name") or os.path.basename(path))
