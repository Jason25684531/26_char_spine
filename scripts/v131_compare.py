"""三版本人工補畫部件比較（計數方法與 v1.2.1 基準相同：最終 metadata.json 的 needs_manual）。全部從實際輸出重算。

python scripts/v131_compare.py --out docs/acceptance/v1.3.1/compare_v121_v130_v131.md
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTERVIEW = ["人", "人物 拷贝", "转场2", "预中奖"]
REFPIC = ["01_magician", "02_cat_girl", "03_cyber_gambler", "04_jester", "05_", "06_"]
BUST = {"01_magician", "02_cat_girl", "03_cyber_gambler", "04_jester"}


def manual(wd):
    m = Path(wd) / "metadata.json"
    if not m.exists() or not (Path(wd) / "validation_report.json").exists():
        return None
    return sorted(p["name"] for p in json.loads(m.read_text(encoding="utf-8"))["parts"] if p["status"] == "needs_manual")


def final_dir(name):
    return ROOT / "output" / "v131" / ("bust_legacy" if name in BUST else "new") / name


def row(name):
    a, b, c = manual(ROOT / "output/v130/legacy" / name), manual(ROOT / "output/v130/auto" / name), manual(final_dir(name))
    fmt = lambda x: "—" if x is None else str(len(x))  # noqa: E731
    flag = "" if a is None or c is None else ("退步" if len(c) > len(a) else "改善" if len(c) < len(a) else "持平")
    return a, c, f"| {name} | {fmt(a)} | {fmt(b)} | {fmt(c)} | {flag or 'NOT_TESTED'} | {', '.join(c) if c is not None else '未完成'} |"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    lines = ["# 人工補畫部件：v1.2.1 → v1.3.0 → v1.3.1", "",
             "計數：最終 `metadata.json` 中 `needs_manual` 的部件。同一份 parts.json、同一組動畫模板與幅度。"
             "v1.2.1＝`output/v130/legacy`（原有引擎），v1.3.0＝`output/v130/auto`，v1.3.1＝`output/v131/new`（半身類依批次規則用原有引擎：`output/v131/bust_legacy`）。"
             "圖層與參考圖補圖（st_repaired／ref_repaired）經兩位審查者目視判定，不一致取較嚴；原有引擎的自動補圖（auto_repaired）以數值與動畫露出量判定，沒有逐部件目視。", ""]
    totals = {}
    for title, names in (("面試四張", INTERVIEW), ("Ref_pic 六張", REFPIC)):
        lines += [f"## {title}", "", "| 角色 | v1.2.1 | v1.3.0 | v1.3.1 | 對 v1.2.1 | v1.3.1 剩餘人工部件 |", "|---|---|---|---|---|---|"]
        s121 = s131 = 0
        done = True
        for n in names:
            x, y, line = row(n)
            lines.append(line)
            if x is not None and y is not None:
                s121, s131 = s121 + len(x), s131 + len(y)
            else:
                done = False
        lines += ["", f"合計（已完成的圖）：v1.2.1 {s121} → v1.3.1 {s131}" + ("" if done else "（有圖未完成，見表）"), ""]
        totals[title] = (s121, s131, done)
    t = totals["面試四張"]
    lines += ["## 目標判定", "", f"- 面試四張人工補畫部件合計 ≤ 6：**{'PASS' if t[2] and t[1] <= 6 else 'FAIL'}**（實測 {t[1]}，v1.2.1 基準 {t[0]}）",
              "- 任何一張比 v1.2.1 多：見上表「對 v1.2.1」欄", "",
              "量測修正與實際品質變化的說明見 `compare_notes.md`（人工撰寫，依本表數字）。",
              ]
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
