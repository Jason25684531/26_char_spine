"""人工補畫部件數的前後比較，新舊驗收規則並列。全部從實際輸出重算。

python scripts/dev/manual_compare.py --root output/v1.4.0/acceptance --config docs/acceptance/v1.4.0/batch.json \\
    --baseline docs/acceptance/v1.4.0/baseline_manual.json --out docs/acceptance/v1.4.0/compare.md

- 新規則（v1.4.0）：最終 metadata.json 中 needs_manual 的部件。
- 舊規則（v1.3.1 以前）：needs_manual，加上「被遮超過 35%、只靠自動補的草稿」（舊規則下這些直接列人工）。
  用舊規則重算同一批輸出，才看得出數字下降有多少是因為換了規則。
"""
import argparse
import sys
from pathlib import Path

from character_to_spine import load_json
from character_to_spine.gen_repair import STATUS
from character_to_spine.image_processor import MAX_AUTO_HIDDEN_RATIO

CHECKS = ("setup_pose", "animation_quality", "layer_cleanliness", "exposure_scope")


def counts(wd):
    """(新規則的人工部件, 舊規則的人工部件, 還沒目視判定的補圖部件, {檢查: 狀態})；沒跑完時回傳 None。"""
    meta, report = Path(wd) / "metadata.json", Path(wd) / "validation_report.json"
    if not meta.exists() or not report.exists():
        return None
    parts = load_json(meta)["parts"]
    new = sorted(p["name"] for p in parts if p["status"] == "needs_manual")
    drafts = sorted(p["name"] for p in parts if p["status"] == "auto_repaired" and p.get("hidden_ratio", 0) > MAX_AUTO_HIDDEN_RATIO)
    pending = sorted(p["name"] for p in parts if p["status"] in STATUS.values() and (p.get("review") or {}).get("verdict") != "pass")
    status = {c["check"]: c["status"] for c in load_json(report)["checks"]}
    return new, sorted(set(new) | set(drafts)), pending, status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    base = load_json(a.baseline)
    before = base["previous"]
    lines = ["# 人工補畫部件：前一版 → 這一版（新舊規則並列）", "",
             f"前一版的數字來源：{base['source']}。這一版由 `{a.root}` 的實際輸出重算。", "",
             "- **新規則**：只看動畫會露出的那一圈補得好不好（`needs_manual`）。",
             f"- **舊規則**：再加上被遮超過 {MAX_AUTO_HIDDEN_RATIO:.0%}、只靠自動補的部件（以前直接列人工）。舊規則的數字才能和前一版直接比。",
             "- 補圖只對交付的動畫有效；數字下降不代表整塊重建的能力變強。", "",
             "| 角色 | 範圍 | 動作 | 前一版 | 這一版（舊規則） | 這一版（新規則） | 待目視的補圖 | " + " | ".join(CHECKS) + " | 新規則下剩餘的人工部件 |",
             "|---|---|---|---|---|---|---|" + "---|" * len(CHECKS) + "---|"]
    total = {"previous": 0, "old": 0, "new": 0}
    target_ok, regress_ok, incomplete = True, True, []
    for item in load_json(a.config)["images"]:
        name, scope = Path(item["image"]).stem, item.get("scope", "")
        got = counts(Path(a.root) / name)
        prev = before.get(name)
        if got is None:
            incomplete.append(name)
            lines.append(f"| {name} | {scope} | {item.get('motion', 'happy')} | {'—' if prev is None else prev} | 未完成 | 未完成 | — |" + " — |" * len(CHECKS) + " — |")
            continue
        new, old, pending, status = got
        if scope == "primary":
            total["new"] += len(new)
            total["old"] += len(old)
            total["previous"] += prev or 0
        if scope in ("primary", "secondary") and any(status.get(c) != "PASS" for c in CHECKS):
            target_ok = False
        if prev is not None and len(old) > prev:
            regress_ok = False
        lines.append(f"| {name} | {scope} | {item.get('motion', 'happy')} | {'—' if prev is None else prev} | {len(old)} | {len(new)} | "
                     f"{'、'.join(pending) or '無'} | " + " | ".join(status.get(c, "—") for c in CHECKS) + f" | {'、'.join(new) or '無'} |")
    lines += ["", "## 判定", "",
              f"- 面試四張人工部件合計：前一版 {total['previous']} → 舊規則 {total['old']} → 新規則 {total['new']}",
              f"- 本輪目標圖（primary、secondary）的四項檢查全部 PASS：**{'PASS' if target_ok and not incomplete else 'FAIL'}**",
              f"- 沒有任何一張在舊規則下比前一版多：**{'PASS' if regress_ok else 'FAIL'}**"]
    if incomplete:
        lines.append(f"- 未完成：{'、'.join(incomplete)}")
    lines += ["", "「待目視的補圖」是數值通過、還沒有兩位審查者都判通過的 See-through／生成／參考圖補圖；它們不算人工部件，但 `visual_review` 檢查不會是 PASS。", ""]
    Path(a.out).write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[-7:]))


if __name__ == "__main__":
    sys.exit(main())
