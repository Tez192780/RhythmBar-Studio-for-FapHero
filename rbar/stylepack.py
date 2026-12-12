"""样式包（.rbarstyle）：把外观 + 节奏条参数存成独立文件，方便复用与分享。

样式包里包含 theme（含已嵌入的皮肤 base64）与 render（条带尺寸、流向、流速等），
不含谱面、媒体片段和导出设置，因此可以套到任何工程上。
"""

from __future__ import annotations

import json
import os

from .model import RenderSettings
from .theme import Theme

STYLE_EXT = ".rbarstyle"
STYLE_APP = "rbar-style"
STYLE_VERSION = 1


def build_pack(theme: Theme, render: RenderSettings, name: str = "") -> dict:
    return {
        "app": STYLE_APP,
        "version": STYLE_VERSION,
        "name": name or "样式包",
        "theme": theme.to_dict(),
        "render": render.to_dict(),
    }


def save_pack(theme: Theme, render: RenderSettings, path: str, name: str = "") -> str:
    path = os.path.abspath(path)
    if not path.lower().endswith(STYLE_EXT):
        path += STYLE_EXT
    data = build_pack(theme, render, name or os.path.splitext(os.path.basename(path))[0])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def load_pack(path: str) -> tuple[Theme, RenderSettings, str]:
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
    theme = Theme.from_dict(theme_d)
    render = RenderSettings.from_dict(render_d if isinstance(render_d, dict) else {})
    return theme, render, str(d.get("name") or os.path.basename(path))
