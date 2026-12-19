"""评分输入：分段 CSV、.rbarproj 工程，以及**内存里的工程对象**。

关键：从内存工程构造数据时必须和独立工具 ``load_rbarproj`` 用**完全相同的规则**，
否则同一个工程在两边会得到不同的分数。
"""
from __future__ import annotations

import csv
import io
import json
import os

from . import model


def load_csv(path):
    """返回 dict(rows, bpm, total, name)。

    CSV 首行表头：``start,end,beats``（可选 ``per8``）；
    也支持 ``# bpm: 129.2`` / ``# total: 862`` / ``# name: 参考2`` 注释行。
    """
    rows, bpm, total, name = [], None, None, None
    with io.open(path, encoding="utf-8-sig") as f:
        lines = [ln for ln in f if ln.strip()]
    data_lines = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("#"):
            k, _, v = s.lstrip("#").partition(":")
            k, v = k.strip().lower(), v.strip()
            if k == "bpm":
                bpm = float(v)
            elif k == "total":
                total = float(v)
            elif k == "name":
                name = v
            continue
        data_lines.append(s)
    if not data_lines:
        raise ValueError(f"{path}: 没有数据行")
    reader = csv.DictReader(io.StringIO("\n".join(data_lines)))
    need = {"start", "end", "beats"}
    if not need.issubset({c.strip() for c in reader.fieldnames or []}):
        raise ValueError(f"{path}: 表头必须包含 start,end,beats（可选 per8）")
    for row in reader:
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
        a = float(row["start"])
        b = float(row["end"])
        n = float(row["beats"] or 0)
        p = row.get("per8")
        rows.append((a, b, n, float(p) if p else None))
    rows.sort(key=lambda x: x[0])
    return dict(rows=rows, bpm=bpm, total=total,
                name=name or os.path.splitext(os.path.basename(path))[0])


def load_rbarproj(path):
    """读取 BeatBar-Studio 工程，返回音符时间（秒）与总时长。"""
    with io.open(path, encoding="utf-8") as f:
        d = json.load(f)
    notes = d.get("chart", {}).get("notes", [])
    if not notes:
        raise ValueError(f"{path}: 工程里没有音符")
    ts = sorted(float(n["t"]) / 1000.0 for n in notes)
    dur = max(float(n.get("dur", 0.0) or 0.0) for n in notes) / 1000.0
    return dict(times=ts, T=ts[-1] + max(dur, 1.0),
                name=os.path.splitext(os.path.basename(path))[0])


def from_project(project, name=None):
    """从内存工程对象取数据（与 load_rbarproj 同规则）。"""
    notes = list(project.chart.notes)
    if not notes:
        raise ValueError("当前工程里没有音符")
    ts = sorted(float(n.t) / 1000.0 for n in notes)
    dur = max(float(n.dur or 0.0) for n in notes) / 1000.0
    return dict(times=ts, T=ts[-1] + max(dur, 1.0), name=name or "当前工程")


def _metrics_for(source, bpm=None, total=None):
    if "rows" in source:
        _grid, raw = model.rate_from_intervals(
            source["rows"], bpm if bpm else source.get("bpm"),
            total if total is not None else source.get("total"))
    else:
        _grid, raw = model.rate_from_notes(source["times"], source["T"])
    r = model.cap_rate(raw)
    return model.metrics(r, raw)


def score_project(project, name=None):
    """给内存工程打分，返回 (名称, 指标)。"""
    src = from_project(project, name)
    return src["name"], _metrics_for(src)


def score_file(path, bpm=None, total=None, name=None):
    """给磁盘文件（.csv / .rbarproj）打分，返回 (名称, 指标)。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".rbarproj":
        d = load_rbarproj(path)
        nm = name or d["name"]
    elif ext in (".csv", ".txt"):
        d = load_csv(path)
        nm = name or d["name"]
    else:
        raise ValueError(f"不支持的文件类型：{ext}")
    return nm, _metrics_for(d, bpm, total)
