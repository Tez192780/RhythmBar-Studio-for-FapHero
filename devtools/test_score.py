r"""内置评分引擎与独立工具 ``BeatBarScore`` 的逐指标对拍。

用法：
    .\.venv\Scripts\python.exe devtools\test_score.py

要求：工作区里存在 ``BeatBarScore/``（原始工具），否则跳过对拍、只跑内建断言。
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR",
                      os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

ORIG = os.environ.get("RBAR_SCORE_REFERENCE") or os.path.join(os.path.dirname(ROOT), "BeatBarScore")
failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{' OK ' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


KEYS = ("S", "S_peak", "R60", "T_hi", "n_chal", "W", "rest", "brake_tier",
        "T", "mean_rate", "max_rate", "max_eff")


def compare(name: str, mine: dict, theirs: dict) -> None:
    diffs = []
    for k in KEYS:
        a, b = mine.get(k), theirs.get(k)
        if a is None or b is None:
            if a != b:
                diffs.append(f"{k}: {a!r} vs {b!r}")
            continue
        if abs(float(a) - float(b)) > 1e-9:
            diffs.append(f"{k}: {float(a)} vs {float(b)}")
    check(f"{name} 指标与独立工具一致", not diffs, "; ".join(diffs))


def main() -> int:
    from rbar.demo import make_demo_project
    from rbar.score import card, data, model

    # ---------------------------------------------------- 1) 基本自检
    demo = make_demo_project(bpm=128.0, bars=16)
    nm, m = None, None
    nm, m = __import__("rbar.score", fromlist=["score_project"]).score_project(demo, "demo")
    check("能给内存工程打分", m is not None and m["S"] >= 0, f"S={m['S']}")
    src = data.from_project(demo)
    want_t = round(len(model.rate_from_notes(src["times"], src["T"])[0]) * model.DT, 1)
    check("时长口径 = 最后音符 + max(dur,1s)", abs(m["T"] - want_t) < 1e-9,
          f"T={m['T']} / 期望 {want_t}")
    check("指标都是普通 float（不是 numpy 标量）",
          all(isinstance(m[k], (int, float)) for k in ("S", "S_peak", "R60", "T_hi")),
          str({k: type(m[k]).__name__ for k in ("S", "S_peak", "R60", "T_hi")}))

    txt = card.render(m, nm, "zh")
    check("评分卡包含主分与等级", "S" in txt and str(m["S"])[:3] in txt, str(m["S"]))
    check("三语都能渲染",
          all(len(card.render(m, nm, lg)) > 100 for lg in ("zh", "en", "ja")))

    # 10 档刻度：低分段密、高分段疏，150 以上 10+
    bounds = [(0, "0"), (4, "1"), (8, "2"), (13, "3"), (19, "4"),
              (26, "5"), (36, "6"), (49, "7"), (64, "8"), (81, "9"),
              (100, "10"), (150, "10+")]
    ok = True
    detail = []
    for th, no in bounds:
        got = model.level_no(th)
        if got != no:
            ok = False
            detail.append(f"S={th} → {got}（应 {no}）")
        # 阈值下方一点点应落在上一档
        if th > 0 and model.level_no(th - 0.01) == no:
            ok = False
            detail.append(f"S={th - 0.01} 不应为 {no}")
    check("10 档等级刻度正确", ok, "; ".join(detail))
    check("等级名随档位变化",
          model.level_of(0) != model.level_of(50) != model.level_of(160),
          f"{model.level_of(0)} / {model.level_of(50)} / {model.level_of(160)}")
    check("档位编号上限是 10+", model.level_no(1000) == "10+", model.level_no(1000))

    # ---------------------------------------------------- 2) 与独立工具对拍
    if not os.path.isdir(ORIG):
        print("\n[跳过] 找不到 BeatBarScore/，不做对拍")
    else:
        sys.path.insert(0, ORIG)
        try:
            from beatbar_score import card as ocard, cli as ocli, data as odata, model as omodel
        except Exception as e:  # noqa: BLE001
            print(f"\n[跳过] 独立工具导入失败：{e}")
        else:
            base = os.path.join(ORIG, "beatbar_score", "data")
            for ref in ("ref1.csv", "ref2.csv", "ref3.csv"):
                path = os.path.join(base, ref)
                if not os.path.isfile(path):
                    check(f"{ref} 存在", False)
                    continue
                oname, om = ocli.score_one(path)
                mname, mm = __import__("rbar.score", fromlist=["score_file"]).score_file(path)
                compare(f"{ref}", mm, om)
                check(f"{ref} 名称一致", mname == oname, f"{mname} vs {oname}")
                text = card.render(mm, mname, "zh")
                check(f"{ref} 评分卡数值行一致",
                      all(f"{om[k]:.1f}" in text for k in ("S", "S_peak")),
                      text.splitlines()[3] if len(text.splitlines()) > 3 else "")
                check(f"{ref} 评分卡含等级与免责声明",
                      "Lv." in text and "不代表能力" in text)

            # 工程文件：用同一份 .rbarproj 对比
            import json
            import tempfile

            tmp = tempfile.mkdtemp(prefix="rbar_score_")
            try:
                pj = os.path.join(tmp, "parity.rbarproj")
                with open(pj, "w", encoding="utf-8") as f:
                    json.dump(demo.to_dict(), f, ensure_ascii=False)
                oname, om = ocli.score_one(pj)
                mname, mm = __import__("rbar.score", fromlist=["score_file"]).score_file(pj)
                compare("工程文件 .rbarproj", mm, om)
                ptext = card.render(mm, mname, "zh")
                check("工程评分卡含主分", f"{om['S']:.1f}" in ptext)
                # 内存工程 == 同一工程存盘后评分
                _n, mp = __import__("rbar.score", fromlist=["score_project"]).score_project(demo)
                check("内存工程与存盘后分数一致", abs(mp["S"] - om["S"]) <= 1e-9,
                      f"{mp['S']} vs {om['S']}")
                check("load_rbarproj 与 from_project 时间一致",
                      odata.load_rbarproj(pj)["times"] == data.from_project(demo)["times"])
            finally:
                import shutil

                shutil.rmtree(tmp, ignore_errors=True)

            # 基准数值（防止模型被无意改动）
            for ref, want in (("ref1.csv", 113.5), ("ref2.csv", 42.1), ("ref3.csv", 55.2)):
                path = os.path.join(base, ref)
                if os.path.isfile(path):
                    _n, mm = __import__("rbar.score", fromlist=["score_file"]).score_file(path)
                    check(f"{ref} 基准 S={want}", abs(mm["S"] - want) < 1e-9, f"{mm['S']}")

    print()
    if failures:
        print(f"结果: {len(failures)} 项失败 -> {', '.join(failures)}")
        return 1
    print("结果: 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
