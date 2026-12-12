"""工程读写与备份策略。所有保存操作共用一个队列屏障。"""
from __future__ import annotations

import logging
import os
import re
from typing import Callable

from ..model import PROJECT_EXT, Project
from ..storage import AutosaveWriter


class ProjectStore:
    def __init__(self):
        self._writer = AutosaveWriter()

    def flush(self) -> None:
        self._writer.flush()

    def take_error(self) -> str | None:
        return self._writer.take_error()

    def close(self) -> None:
        self._writer.close()

    def load(self, path: str, ask_recover: Callable[[str], bool]) -> tuple[Project, bool]:
        self.flush()
        path = os.path.abspath(path)
        project = Project.load(path)
        if self.canonical_path(path) == path:
            self.cleanup_autosaves(path)
            auto = self.autosave_path(path)
            if (os.path.isfile(auto) and os.path.getmtime(auto) > os.path.getmtime(path)
                    and ask_recover(auto)):
                recovered = Project.load(auto)
                recovered.path = path
                return recovered, True
        return project, False

    def save(self, project: Project, path: str) -> None:
        self.flush()
        project.save(path)
        self._remove_autosaves(project.path)

    def autosave(self, project: Project) -> None:
        if project.path:
            path = self.autosave_path(project.path)
            if self.canonical_path(project.path) != os.path.abspath(project.path):
                # A manually opened backup must not overwrite itself on the next timer tick.
                path = project.path + ".autosave" + PROJECT_EXT
        else:
            folder = os.path.join(os.path.expanduser("~"), ".rbar")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, "autosave" + PROJECT_EXT)
        self._writer.submit(path, project._to_save_dict(path))

    @staticmethod
    def canonical_path(path: str) -> str:
        """剥离所有自动保存后缀，返回原始工程路径，防止文件名套娃。"""
        p = os.path.abspath(path)
        suffix = ".autosave" + PROJECT_EXT
        while p.lower().endswith(PROJECT_EXT + suffix):
            p = p[: -len(suffix)]
        return p

    @staticmethod
    def autosave_path(path: str) -> str:
        # 先还原到原始路径再加后缀，避免反复追加产生套娃文件名
        canonical = ProjectStore.canonical_path(path)
        return canonical + ".autosave" + PROJECT_EXT

    @classmethod
    def cleanup_autosaves(cls, path: str) -> None:
        """Keep one autosave, promoting the newest legacy nested file first."""
        path = cls.canonical_path(path)
        base = os.path.basename(path)
        keep = base + ".autosave" + PROJECT_EXT
        d = os.path.dirname(path)
        try:
            names = os.listdir(d)
        except OSError as exc:
            logging.warning("无法枚举备份目录 %s：%s", path, exc)
            return
        canonical = os.path.join(d, keep)
        pattern = re.compile(re.escape(base) + r"(?:\.autosave\.rbarproj)+")
        candidates: list[str] = []
        for name in names:
            if not pattern.fullmatch(name):
                continue
            full = os.path.join(d, name)
            if os.path.isfile(full) and not os.path.islink(full):
                candidates.append(full)
        if not candidates:
            return
        try:
            best = max(candidates, key=os.path.getmtime)
        except OSError as exc:
            logging.warning("无法读取备份时间 %s：%s", path, exc)
            return
        if os.path.abspath(best) != os.path.abspath(canonical):
            try:
                os.replace(best, canonical)
            except OSError as exc:
                logging.warning("无法整理旧自动保存 %s：%s", path, exc)
                return
        for full in candidates:
            if os.path.abspath(full) == os.path.abspath(canonical):
                continue
            try:
                os.remove(full)
            except OSError as exc:
                logging.warning("清理旧备份失败 %s：%s", path, exc)

    def _remove_autosaves(self, path: str) -> None:
        if self.canonical_path(path) != os.path.abspath(path):
            return  # Never delete the file explicitly chosen by Save As.
        self.cleanup_autosaves(path)
        try:
            auto = self.autosave_path(os.path.abspath(path))
            if os.path.isfile(auto):
                os.remove(auto)
        except OSError as exc:
            logging.warning("清理自动保存失败 %s：%s", path, exc)
