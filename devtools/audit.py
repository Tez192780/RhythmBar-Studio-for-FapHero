"""项目体检：i18n 覆盖、废弃 API、异常吞掉、资源泄漏、死字段。"""

from __future__ import annotations

import ast
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from rbar import i18n  # noqa: E402

TABLE = i18n._TABLE


def py_files():
    for base, _dirs, files in os.walk(os.path.join(ROOT, "rbar")):
        if "__pycache__" in base:
            continue
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(base, f)


def rel(p):
    return os.path.relpath(p, ROOT)


def translation_coverage():
    """Check both direct and qualified calls plus labels translated by the widget tree."""
    missing = {}
    total = 0
    labels = {"tr", "trf", "setToolTip", "setStatusTip", "setWindowTitle", "setPlaceholderText",
              "act", "addRow", "addItem", "addTab", "QLabel", "QCheckBox", "QGroupBox", "QPushButton",
              "_info", "_warn", "_command_text", "add_notes", "remove_notes", "edit", "change_notes",
              "commit", "commit_external", "record_added", "_begin_edit", "_end_edit"}
    for path in py_files():
        with open(path, encoding="utf-8") as source:
            tree = ast.parse(source.read(), filename=path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            index = 1 if name == "addTab" else 0
            if name not in labels or len(node.args) <= index:
                continue
            arg = node.args[index]
            if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
                continue
            if not re.search(r"[\u4e00-\u9fff]", arg.value):
                continue
            total += 1
            if arg.value not in TABLE:
                missing.setdefault(arg.value, []).append(f"{rel(path)}:{node.lineno}")
    return total, missing


def main() -> int:
    print("=" * 72)
    print("1) i18n 覆盖：tr()/trf() 里用了、但 _TABLE 没有的键")
    print("=" * 72)
    total, missing = translation_coverage()
    for k, locs in sorted(missing.items()):
        print(f"  [{len(locs)}] {k!r}   ← {', '.join(locs[:3])}")
    print(f"  中文静态文案及翻译调用 {total} 处，未收录 {len(missing)} 个")

    print()
    print("=" * 72)
    print("2) 已废弃 / 易踩坑 API")
    print("=" * 72)
    pats = {
        ".exec_()": r"\.exec_\(",
        "QDesktopWidget": r"QDesktopWidget",
        "QRegExp": r"QRegExp\b",
        "np.float/np.int 等别名": r"np\.(float|int|bool|object)\b",
        "np.trapz": r"\bnp\.trapz\(",
        "datetime.utcnow": r"datetime\.utcnow\(",
        "PySide2": r"PySide2",
        "QAction 从 QtWidgets 导入": r"from PySide6\.QtWidgets import[\s\S]{0,200}QAction",
    }
    for label, pat in pats.items():
        hits = []
        for path in py_files():
            src = io.open(path, encoding="utf-8").read()
            for m in re.finditer(pat, src):
                line = src[:m.start()].count("\n") + 1
                hits.append(f"{rel(path)}:{line}")
        if hits:
            print(f"  {label}: {len(hits)} 处  {hits[:5]}")

    print()
    print("=" * 72)
    print("3) 异常处理")
    print("=" * 72)
    bare = 0
    silent = 0
    for path in py_files():
        with open(path, encoding="utf-8") as source:
            tree = ast.parse(source.read(), filename=path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if node.type is None:
                print(f"  裸 except  {rel(path)}:{node.lineno}")
                bare += 1
            if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                print(f"  静默吞掉    {rel(path)}:{node.lineno}")
                silent += 1
    print(f"  合计：裸 except {bare} 处，静默 pass {silent} 处")

    print()
    print("=" * 72)
    print("4) 资源：open() 未用 with")
    print("=" * 72)
    n = 0
    for path in py_files():
        src = io.open(path, encoding="utf-8").read().split("\n")
        for i, ln in enumerate(src, 1):
            st = ln.strip()
            if re.match(r"^\w+ = (io\.)?open\(", st):
                print(f"  {rel(path)}:{i}  {st}")
                n += 1
    print(f"  合计 {n} 处")

    print()
    print("=" * 72)
    print("5) 死字段 / 兼容字段使用次数")
    print("=" * 72)
    src_all = ""
    for path in py_files():
        src_all += io.open(path, encoding="utf-8").read()
    for name in ("beat_counter_pos", "flash_scale", "flash_color", "flash_ms",
                 "db_idle_glide_ms", "db_idle_in_ms", "pulse_strength", "idle_scale",
                 "db_ring", "morph_ms", "outline_w", "beat_count", "_draw_flash",
                 "subtitle", "glow_radius", "mini_size"):
        n = len(re.findall(rf"\b{re.escape(name)}\b", src_all))
        print(f"  {name:<22} {n}")

    print()
    print("=" * 72)
    print("6) 大文件里函数数量（可进一步拆分的地方）")
    print("=" * 72)
    for path in py_files():
        src = io.open(path, encoding="utf-8").read()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        funcs = sum(1 for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)))
        lines = src.count("\n")
        if lines > 800:
            print(f"  {rel(path):<28} {lines:>5} 行  顶层定义 {funcs} 个")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
