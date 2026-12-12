"""长期偏好写入 JSON；试听与编辑会话只保留在内存中。"""

from __future__ import annotations

import logging
import json
import os
import sys

from PySide6.QtCore import QSettings

from .audio import find_ffmpeg
from .storage import write_json

ORG = "rbar"
APP = "RhythmBarStudio"
CONFIG_NAME = "rbar_settings.json"


def _config_dir() -> str:
    """配置文件目录。

    使用系统标准的用户配置目录，不随启动路径变化：
      Windows  → %APPDATA%\\RhythmBarStudio\\
      macOS    → ~/Library/Application Support/RhythmBarStudio/
      Linux等  → ~/.config/RhythmBarStudio/

    兼容：若标准目录里没有配置文件，但当前目录有旧版 rbar_settings.json，
    则在首次读取时由调用方迁移（AppSettings._migrate_legacy_config 负责）。
    """
    if os.environ.get("RBAR_CONFIG_DIR"):
        d = os.path.abspath(os.environ["RBAR_CONFIG_DIR"])
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, APP)
    elif sys.platform == "darwin":
        d = os.path.join(os.path.expanduser("~"), "Library",
                         "Application Support", APP)
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config")
        d = os.path.join(xdg, APP)
    try:
        os.makedirs(d, exist_ok=True)
        return d
    except OSError:
        # 目录创建失败（极少见），回退到当前目录以保持可用性
        return os.getcwd()


def skins_dir() -> str:
    """用户导入的音符/判定点皮肤图片目录。"""
    d = os.path.join(_config_dir(), "skins")
    os.makedirs(d, exist_ok=True)
    return d


def _as_float(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _as_bool(v, default: bool) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("true", "1", "yes", "on")


class AppSettings:
    def __init__(self):
        # QSettings 仅用于兼容旧版长期偏好。会话值不从任何存储后端恢复。
        isolated = bool(os.environ.get("RBAR_CONFIG_DIR"))
        self._s = (QSettings(os.path.join(_config_dir(), "settings.ini"), QSettings.IniFormat)
                   if isolated else QSettings(ORG, APP))
        g = self._s.value
        self.ffmpeg: str = str(g("ffmpeg", "") or "") or find_ffmpeg()
        self.latency_ms: float = _as_float(g("latency_ms", 0.0), 0.0)
        self.tap_min_ms: float = _as_float(g("tap_min_ms", 90.0), 90.0)
        self.language: str = str(g("language", "zh") or "zh")
        self.check_updates: bool = _as_bool(g("check_updates", "true"), True)
        # 更新检查状态：success/attempt 分开，失败不再算“已检查”。
        legacy = _as_float(g("last_update_check", 0.0), 0.0)
        self.update_last_success: float = _as_float(
            g("update_last_success", legacy), legacy)
        self.update_last_attempt: float = _as_float(
            g("update_last_attempt", legacy), legacy)
        self.update_fail_count: int = int(_as_float(g("update_fail_count", 0), 0))
        self.update_skip_version: str = str(g("update_skip_version", "") or "")
        self.update_snooze_until: float = _as_float(
            g("update_snooze_until", 0.0), 0.0)
        self.update_etag: str = str(g("update_etag", "") or "")
        self.update_tag: str = str(g("update_tag", "") or "")
        self.last_update_check: float = self.update_last_success   # 旧字段兼容
        # 会话状态：即使旧配置中存在同名字段，也从默认状态开始。
        self.volume = 0.85
        self.rate = 1.0
        self.show_safe = True
        self.last_dir = os.path.expanduser("~")
        self.recent: list[str] = []

        # 自定义快捷键：{命令 id: 按键字符串}，只存与默认值不同的项。
        self.shortcuts: dict[str, str] = {}

        self._error = None
        self.config_path = os.path.join(_config_dir(), CONFIG_NAME)
        if not isolated:
            self._migrate_legacy_config()
        self._load_file()
        if not os.path.isfile(self.config_path):
            self._save_file()

    def _migrate_legacy_config(self) -> None:
        """把旧版本放在启动目录里的 rbar_settings.json 迁移到标准配置目录。

        只在标准目录里还没有配置文件、且当前目录有旧配置时才迁移，迁移后原文件保留
        （不删除，避免同一份代码目录被多人/多机使用时误删他人的配置）。
        """
        if os.path.isfile(self.config_path):
            return                              # 标准位置已有配置，不覆盖
        legacy = os.path.join(os.getcwd(), CONFIG_NAME)
        if legacy == self.config_path:
            return                              # 两个路径相同（回退情况）
        if not os.path.isfile(legacy):
            return
        try:
            import shutil
            shutil.copy2(legacy, self.config_path)
        except OSError as exc:
            logging.warning("旧设置迁移失败：%s", exc)

    # ------------------------------------------------------------ 配置文件
    def _load_file(self) -> None:
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("设置文件应为 JSON 对象")
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError) as exc:
            self._report_error(exc)
            return
        if "ffmpeg" in d:
            self.ffmpeg = str(d.get("ffmpeg") or "")
        if "latency_ms" in d:
            self.latency_ms = _as_float(d.get("latency_ms"), self.latency_ms)
        if "tap_min_ms" in d:
            self.tap_min_ms = _as_float(d.get("tap_min_ms"), self.tap_min_ms)
        if "language" in d:
            self.language = str(d.get("language") or self.language)
        if "check_updates" in d:
            self.check_updates = _as_bool(d.get("check_updates"), self.check_updates)
        if "last_update_check" in d:
            self.update_last_success = _as_float(
                d.get("last_update_check"), self.update_last_success)
            self.update_last_attempt = self.update_last_success
            self.last_update_check = self.update_last_success
        if "update_last_success" in d:
            self.update_last_success = _as_float(
                d.get("update_last_success"), self.update_last_success)
        if "update_last_attempt" in d:
            self.update_last_attempt = _as_float(
                d.get("update_last_attempt"), self.update_last_attempt)
        if "update_fail_count" in d:
            try:
                self.update_fail_count = max(0, int(d.get("update_fail_count") or 0))
            except (TypeError, ValueError) as exc:
                logging.warning("无效的检查更新失败次数：%s", exc)
        if "update_skip_version" in d:
            self.update_skip_version = str(d.get("update_skip_version") or "")
        if "update_snooze_until" in d:
            self.update_snooze_until = _as_float(
                d.get("update_snooze_until"), self.update_snooze_until)
        if "update_etag" in d or "update_tag" in d:
            self.update_tag = str(d.get("update_tag") or "")
            self.update_etag = str(d.get("update_etag") or "")
        if isinstance(d.get("shortcuts"), dict):
            self.shortcuts = {str(k): str(v) for k, v in d["shortcuts"].items()
                              if isinstance(v, str)}

    def _save_file(self) -> bool:
        data = {
            "_comment": "节奏条工作室长期偏好。试听、预览与工程参数不会写入此文件。",
            "ffmpeg": self.ffmpeg,
            "latency_ms": self.latency_ms,
            "tap_min_ms": self.tap_min_ms,
            "language": self.language,
            "check_updates": bool(self.check_updates),
            "last_update_check": float(self.update_last_success),
            "update_last_success": float(self.update_last_success),
            "update_last_attempt": float(self.update_last_attempt),
            "update_fail_count": int(self.update_fail_count),
            "update_skip_version": self.update_skip_version,
            "update_snooze_until": float(self.update_snooze_until),
            "update_etag": self.update_etag,
            "update_tag": self.update_tag,
        }
        if self.shortcuts:
            data["shortcuts"] = dict(self.shortcuts)
        try:
            write_json(self.config_path, data)
        except (OSError, ValueError, TypeError) as exc:
            self._report_error(exc)
            return False
        return True

    def _report_error(self, exc) -> None:
        self._error = f"{self.config_path}: {exc}"
        logging.warning("设置读写失败：%s", self._error)

    def take_error(self) -> str | None:
        error, self._error = self._error, None
        return error

    def save(self) -> bool:
        if not self._save_file():
            return False
        # 清理旧版本在注册表/INI 中的会话值，尤其不能从这里回填旧工程参数。
        for key in ("rate", "volume", "show_safe", "geometry", "last_dir", "recent", "theme", "export"):
            if self._s.contains(key):
                self._s.remove(key)
        self._s.sync()
        return True

    def add_recent(self, path: str) -> None:
        path = os.path.abspath(path)
        self.recent = [p for p in self.recent if os.path.normcase(p) != os.path.normcase(path)]
        self.recent.insert(0, path)
        del self.recent[12:]

    def remember_dir(self, path: str) -> None:
        d = path if os.path.isdir(path) else os.path.dirname(path)
        if d:
            self.last_dir = d
