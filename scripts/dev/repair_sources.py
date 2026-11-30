"""從各工作目錄的實際紀錄產生「補圖來源」報告：每個部件試過哪些來源、量測與結果，以及雲端生圖每一次的提示與原始檔指紋。

python scripts/dev/repair_sources.py output/v1.4.1/acceptance output/v1.4.1/src docs/acceptance/v1.4.1/repair_sources.md
"""
import json
import sys
from pathlib import Path

WORD = {"pass": "通過", "fail": "未通過", "unavailable": "不可用", "needs_agent": "等 Agent 生圖", "pending": "待補畫"}
NAME = {"edge": "邊緣延伸", "seethrough": "See-through 圈內", "mirror": "成對鏡射", "inpaint": "本機模型（MI-GAN）", "generated": "Codex 生圖", "manual": "人工"}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(root, src, out):
    lines = ["# 補圖來源紀錄（v1.4.1）", "", "由 `scripts/dev/repair_sources.py` 從各工作目錄的 `metadata.json` 與 `provenance.json` 產生，不是手寫。", ""]
    cloud = []
    for wd in sorted(p for p in Path(root).iterdir() if (p / "metadata.json").is_file()):
        rows = []
        for e in load(wd / "metadata.json")["parts"]:
            x = e.get("exposed") or {}
            if not x.get("px"):
                continue
            trail = "；".join(f"{NAME.get(s['source'], s['source'])}：{WORD.get(s['result'], s['result'])}"
                             + (f"（{s['reason']}）" if s.get("reason") else "") for s in x.get("sources", [])) or "採用的候選或可靠的草稿，未進來源鏈"
            rows.append(f"| {e['name']} | {e['status']} | {x['px']} | {x.get('uncovered_ratio', '—')} | {NAME.get(x.get('source'), x.get('source') or '—')} | {trail} |")
        lines += [f"## {wd.name}", "", "| 部件 | 狀態 | 露出圈（px） | 圈內沒內容的比例 | 採用來源 | 試過的來源 |", "|---|---|---|---|---|---|", *rows, ""]
        prov = Path(src) / f"{wd.name}.overrides" / "provenance.json"
        doc = load(prov) if prov.is_file() else {"parts": {}}
        # 被覆寫圖取代的部件，先前的嘗試留在 replaced_history
        recs = list(doc["parts"].items()) + [(part, r) for part, rs in doc.get("replaced_history", {}).items() for r in rs]
        for part, rec in recs:
            for i, a in enumerate(rec["attempts"], 1):
                i = a.get("n", i)
                if a.get("source") == "generated":
                    m = a.get("metrics", {})
                    review = (a.get("review") or {}).get("verdict", "—")
                    cloud.append(f"| {wd.name} | {part} | {i} | {a.get('strategy')} | {(a.get('prompt') or '')[:60]}… | {a.get('verdict')} | "
                                 f"{m.get('visible_mae', '—')} / {m.get('seam_delta', '—')} | {review} | `{(a.get('sha256') or '')[:16]}` |")
    lines += ["## Codex 內建 image_gen 的每一次嘗試", "",
              "| 角色 | 部件 | 第幾次 | 策略 | 提示（前 60 字） | 數值判定 | 對齊誤差 / 接縫色差 | 目視判定 | 原始檔 SHA-256（前 16 碼） |", "|---|---|---|---|---|---|---|---|---|",
              *(cloud or ["| — | — | — | — | 沒有任何雲端嘗試 | — | — | — | — |"]), "",
              "完整提示、原始檔位置與量測見各角色的 `<圖名>.overrides/provenance.json`；原始輸出保存在 `<圖名>.overrides/generated/`。", ""]
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    print(out, len(cloud), "次雲端嘗試")


if __name__ == "__main__":
    main(*sys.argv[1:4])
