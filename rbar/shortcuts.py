"""可自定义快捷键：命令表、按键字符串解析、用户覆盖存档。"""

from __future__ import annotations

from PySide6.QtCore import Qt

# (命令 id, 显示名, 默认按键)
# 这些命令由 MainWindow.keyPressEvent 分发（不走 QAction），因此可自由改键。
KEY_COMMANDS: list[tuple[str, str, str]] = [
    ("play",         "播放 / 暂停",          "Space"),
    ("tap",          "打点",                 "F"),
    ("tool_select",  "选择 / 拖拽模式",       "V"),
    ("tool_draw",    "放置音符模式",          "B"),
    ("tool_range",   "框选区间模式",          "R"),
    ("cycle_tool",   "切换鼠标模式",          "Tab"),
    ("delete",       "删除选中音符 / 片段",    "Del"),
    ("split_clip",   "切分片段",              "Ctrl+K"),
    ("loop",         "设置循环 A / B",        "L"),
    ("metronome",    "节拍器",                "M"),
    ("snap",         "吸附开关",              "S"),
    ("home",         "回到开头",              "Home"),
    ("lane_prev",    "上一行",                "Q"),
    ("lane_next",    "下一行",                "W"),
    ("seek_left",    "后退",                  "Left"),
    ("seek_right",   "前进",                  "Right"),
    ("nudge_left",   "选中音符向左微调",       "Ctrl+Left"),
    ("nudge_right",  "选中音符向右微调",       "Ctrl+Right"),
    ("note_up",      "选中音符上移一行",       "Up"),
    ("note_down",    "选中音符下移一行",       "Down"),
]

# 这些命令绑定在 QAction 上（菜单里显示快捷键），改键时改 QAction 的 shortcut。
ACTION_COMMANDS: list[tuple[str, str, str]] = [
    ("a_new",        "新建工程",              "Ctrl+N"),
    ("a_open",       "打开工程",              "Ctrl+O"),
    ("a_audio",      "打开音频",              "Ctrl+Shift+O"),
    ("a_video",      "导入参考视频",           "Ctrl+Shift+V"),
    ("a_save",       "保存",                  "Ctrl+S"),
    ("a_saveas",     "另存为",                "Ctrl+Shift+S"),
    ("a_undo",       "撤销（菜单项）",          "Ctrl+Z"),
    ("a_redo",       "重做（菜单项）",          "Ctrl+Y"),
    ("a_export",     "导出视频",              "Ctrl+E"),
    ("a_still",      "导出当前帧 PNG",         "Ctrl+Shift+E"),
    ("a_selall",     "全选音符",              "Ctrl+A"),
    ("a_copy",       "复制音符",              "Ctrl+C"),
    ("a_paste",      "粘贴音符",              "Ctrl+V"),
    ("a_dup",        "向后复制一份",          "Ctrl+D"),
    ("a_quant",      "量化到网格",            "Ctrl+Q"),
    ("a_mirror",     "镜像选中区间",          "Ctrl+M"),
    ("a_zin",        "放大",                  "Ctrl+="),
    ("a_zout",       "缩小",                  "Ctrl+-"),
    ("a_quit",       "退出",                  ""),
    ("a_fit",        "缩放适应",              "Ctrl+0"),
    ("a_check",      "检查更新",              "Ctrl+U"),
]

ALL_COMMANDS = KEY_COMMANDS + ACTION_COMMANDS
DEFAULTS: dict[str, str] = {cid: key for cid, _label, key in ALL_COMMANDS}
LABELS: dict[str, str] = {cid: label for cid, label, _key in ALL_COMMANDS}


def _qv(v) -> int:
    """Qt 的 flag 枚举转 int（PySide6 的 int() 对组合 flag 会报错）。"""
    return int(getattr(v, "value", v))


MOD_CTRL = _qv(Qt.ControlModifier)
MOD_ALT = _qv(Qt.AltModifier)
MOD_SHIFT = _qv(Qt.ShiftModifier)
MOD_META = _qv(Qt.MetaModifier)
MOD_MASK = MOD_CTRL | MOD_ALT | MOD_SHIFT | MOD_META


def mods_value(m) -> int:
    """QKeyEvent.modifiers() / 组合 flag → int。"""
    return _qv(m) if m is not None else 0

# 键盘事件的 key -> 名称（只列会用到的）
_KEY_NAMES = {
    int(Qt.Key_Left): "Left", int(Qt.Key_Right): "Right",
    int(Qt.Key_Up): "Up", int(Qt.Key_Down): "Down",
    int(Qt.Key_Home): "Home", int(Qt.Key_End): "End",
    int(Qt.Key_Space): "Space", int(Qt.Key_Tab): "Tab",
    int(Qt.Key_Return): "Return", int(Qt.Key_Enter): "Return",
    int(Qt.Key_Escape): "Esc", int(Qt.Key_Backspace): "Backspace",
    int(Qt.Key_Delete): "Del", int(Qt.Key_Insert): "Ins",
    int(Qt.Key_PageUp): "PgUp", int(Qt.Key_PageDown): "PgDn",
    int(Qt.Key_Plus): "Plus", int(Qt.Key_Minus): "Minus",
}
_NAME_KEYS = {v: k for k, v in _KEY_NAMES.items()}


def event_key_spec(ev) -> str:
    """把 QKeyEvent 转成 "Ctrl+Shift+X" 形式的规范字符串。"""
    mods = []
    m = ev.modifiers()
    if m & Qt.ControlModifier:
        mods.append("Ctrl")
    if m & Qt.AltModifier:
        mods.append("Alt")
    if m & Qt.ShiftModifier:
        mods.append("Shift")
    if m & Qt.MetaModifier:
        mods.append("Meta")

    k = int(ev.key())
    if 32 < k < 127 and k != ord("+"):
        name = chr(k).upper()
    elif int(Qt.Key_F1) <= k <= int(Qt.Key_F35):
        name = f"F{k - int(Qt.Key_F1) + 1}"
    elif k in _KEY_NAMES:
        name = _KEY_NAMES[k]
    else:
        text = ev.text()
        if text and text.strip():
            name = text.strip().upper()
        else:
            # 退回到 Qt 的键名（例如 F1..F12）
            seq = ev.key()
            name = Qt.keyToString(seq) if hasattr(Qt, "keyToString") else ""
            name = str(name or "").replace("Key_", "")
    if not name:
        return ""
    return "+".join(mods + [name]) if mods else name


def parse_spec(spec: str) -> tuple[int, int]:
    """把 "Ctrl+Shift+S" 解析成 (Qt.Key, 修饰键 int 掩码)。"""
    spec = (spec or "").strip()
    if not spec:
        return (0, 0)
    parts = spec.split("+")
    key_name = parts[-1].strip()
    mod = 0
    for p in parts[:-1]:
        p = p.strip().lower()
        if p == "ctrl":
            mod |= MOD_CTRL
        elif p == "alt":
            mod |= MOD_ALT
        elif p == "shift":
            mod |= MOD_SHIFT
        elif p == "meta":
            mod |= MOD_META
    if key_name in _NAME_KEYS:
        key = _NAME_KEYS[key_name]
    elif len(key_name) == 1:
        key = ord(key_name.upper())
    elif key_name.upper().startswith("F") and key_name[1:].isdigit():
        key = _qv(Qt.Key_F1) + int(key_name[1:]) - 1
    else:
        key = 0
    return (int(key), int(mod))


def resolve(overrides: dict | None) -> dict[str, str]:
    """合并用户覆盖与默认值，返回 {命令 id: 按键字符串}。"""
    out = dict(DEFAULTS)
    for cid, spec in (overrides or {}).items():
        if cid in out and isinstance(spec, str):
            out[cid] = spec.strip()
    return out


def build_lookup(mapping: dict[str, str]) -> dict[str, str]:
    """{按键字符串: 命令 id}，用于 keyPressEvent 分发。"""
    return {spec: cid for cid, spec in mapping.items() if spec}


def conflicts(mapping: dict[str, str]) -> dict[str, list[str]]:
    """找出重复绑定的按键：{按键: [命令 id, ...]}（只返回有冲突的）。"""
    seen: dict[str, list[str]] = {}
    for cid, spec in mapping.items():
        if spec:
            seen.setdefault(spec, []).append(cid)
    return {k: v for k, v in seen.items() if len(v) > 1}
