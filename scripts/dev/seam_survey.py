"""量測一批工作目錄的部件交界細縫（quality.seams），輸出 Markdown 表格與標出細縫的影格。用來校準與檢查 SEAM_MAX。

python scripts/dev/seam_survey.py <工作目錄> [<工作目錄> ...] --out docs/acceptance/v1.4.1/seam_survey.md [--frames <資料夾>]
只讀工作目錄的圖層與動畫，不改任何檔案（影格寫到 --frames）。
"""
import argparse
from pathlib import Path

from character_to_spine import quality


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--frames")
    a = ap.parse_args()
    lines = ["# 部件交界細縫量測", "",
             f"由 `scripts/dev/seam_survey.py` 產生。值＝透出背景的量 ÷ 角色高度（`quality.seams`），門檻 {quality.SEAM_MAX}，"
             f"量測畫面最長邊 {quality.SEAM_MAX_SIDE}。每段動畫列出最嚴重的三對。", "",
             "| 角色 | 動畫 | 部件對 | 值 | 時間（秒） | 超過門檻 |", "|---|---|---|---|---|---|"]
    for wd in map(Path, a.workdirs):
        out = Path(a.frames) / wd.name if a.frames else None
        r = quality.seams(wd, out)
        anims = sorted({anim for by in r["worst"].values() for anim in by})
        for anim in anims:
            rows = sorted(((by[anim]["value"], by[anim]["t"], pair) for pair, by in r["worst"].items() if anim in by), reverse=True)
            for v, t, pair in rows[:3]:
                lines.append(f"| {wd.name} | {anim} | {pair} | {v} | {t} | {'**是**' if v > r['threshold'] else ''} |")
        print(wd.name, [f"{f['subject']}@{f['anim']}={f['value']}" for f in r["found"]], flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
