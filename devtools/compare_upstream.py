"""对比本地源码目录与上游 Git 仓库，判定是否真的等价。"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("clone", type=Path, help="上游仓库所在目录（比较其 HEAD）")
parser.add_argument("--local", type=Path, default=Path(__file__).resolve().parents[1])
args = parser.parse_args()
LOCAL, CLONE = str(args.local.resolve()), str(args.clone.resolve())


def norm(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def sha(data: bytes) -> str:
    return hashlib.sha256(norm(data)).hexdigest()[:12]


files = subprocess.run(
    ["git", "-C", CLONE, "ls-tree", "--name-only", "-r", "-z", "HEAD"], capture_output=True, check=True
).stdout.decode("utf-8").split("\0")
files = [f for f in files if f.strip()]

same = diff = missing = 0
problems = []
for rel in files:
    up = subprocess.run(
        ["git", "-C", CLONE, "show", f"HEAD:{rel}"], capture_output=True, check=True
    ).stdout
    lp = os.path.join(LOCAL, rel.replace("/", os.sep))
    if not os.path.isfile(lp):
        missing += 1
        problems.append(f"缺失  {rel}")
        continue
    with open(lp, "rb") as f:
        lo = f.read()
    if sha(lo) == sha(up):
        same += 1
    else:
        diff += 1
        problems.append(f"内容不同  {rel}  (local {len(lo)}B, upstream {len(up)}B)")

print(f"上游 HEAD 跟踪文件: {len(files)}")
print(f"  完全一致(忽略换行符): {same}")
print(f"  内容不同: {diff}")
print(f"  本地缺失: {missing}")
if problems:
    print("\n差异明细:")
    for p in problems:
        print("  " + p)

extra = []
for root, dirs, names in os.walk(LOCAL):
    dirs[:] = [d for d in dirs if d not in (".git", ".venv", "skins", "__pycache__", "build", "dist")]
    for n in names:
        if n == ".git":
            continue
        rel = os.path.relpath(os.path.join(root, n), LOCAL).replace(os.sep, "/")
        if rel not in files:
            extra.append(rel)
print(f"\n本地额外文件(上游没有): {len(extra)}")
for e in sorted(extra):
    print("  + " + e)
