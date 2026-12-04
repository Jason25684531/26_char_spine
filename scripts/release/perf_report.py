"""PERFORMANCE_FINAL.json → PERFORMANCE_REPORT.md（繁體中文草稿）。敘述固定在這支腳本，數字一律取自 JSON，重跑量測後重新產生即可。

    python scripts/release/perf_report.py <PERFORMANCE_FINAL.json> <PERFORMANCE_REPORT.md>
"""
import json
import sys
from pathlib import Path

NAMES = {"speed": "只改速度", "energy_up": "一段動畫幅度加大（新值）", "energy_back": "幅度調回（算過的值）",
         "four_up": "四個參數一起（新值）", "four_back": "四個參數調回", "replace_part": "替換一個部件",
         "warmup": "第一次套用（沒有增量紀錄＝冷）", "pipeline": "完整本機流程"}
ORDER = ("speed", "energy_up", "energy_back", "four_up", "four_back", "warmup", "replace_part", "pipeline")


def cell(r):
    if not r or r.get("median") is None:
        return "–", "–", "–", "–"
    return f"{r['median']:.2f}", f"{r['p95']:.2f}", f"{r['max']:.2f}", f"{r['n']}（失敗 {r['failures']}）"


def table(doc):
    lines = ["| 角色 | 情境 | 前 中位 s | 前 P95 | 前 n | 後 中位 s | 後 P95 | 後 最大 | 後 n | 倍數 | 量測時 CPU 負載 % |", "|" + "---|" * 11]
    for char, scen in doc["scenarios"].items():
        for s in ORDER:
            r = scen.get(s)
            if not r or "A" not in r or "B" not in r:
                continue
            a, b = cell(r["A"]), cell(r["B"])
            load = [x for side in ("A", "B") for x in ((r[side].get("cpu_load_pct_before_child") or {}).values())]
            lo = f"{min(load)}～{max(load)}" if load else "–"
            lines.append(f"| {char} | {NAMES.get(s, s)} | {a[0]} | {a[1]} | {a[3]} | {b[0]} | {b[1]} | {b[2]} | {b[3]} | "
                         f"{r.get('speedup_median', '–')} | {lo} |")
    return "\n".join(lines)


def gate(doc):
    g = doc["evidence"].get("gate")
    if not g:
        return "（沒有 Gate 結果）"
    lines = ["| 角色 | 步驟 | 逐位元相同 | 比對檔案數 | 增量 s | 完整重做 s | 沿用的階段 |", "|---|---|---|---|---|---|---|"]
    for c, rows in g["characters"].items():
        for r in rows:
            lines.append(f"| {c} | {r['step']} | {'是' if r['identical'] else '**否**'} | {r['files']} | {r['inc']['s']} | {r['full']['s']} | "
                         f"{'、'.join(r['inc']['reused']) or '–'} |")
    return "\n".join(lines) + f"\n\n結果：{'全部相同（PASS）' if g.get('passed') else '有不同（FAIL）'}。"


def migan(doc):
    m = doc["evidence"].get("migan") or {}
    rows = ["| 角色的補圖輸入 | 匯入套件 s | 載入模型 s | 推論 s（3 次） | 整個子程序 s（3 次） |", "|---|---|---|---|---|"]
    for k, v in m.items():
        if isinstance(v, dict) and "load_s" in v:
            rows.append(f"| {k} | {v['import_s']:.2f} | {v['load_s']:.2f} | {'、'.join(f'{x:.2f}' for x in v['infer_s'])} | "
                        f"{'、'.join(str(x) for x in v['subprocess_wall_s'])} |")
    return "\n".join(rows)


def keyframes(doc):
    k = doc["evidence"].get("keyframes") or {}
    rows = ["| 角色 | 動畫 | 世界位置 px | 旋轉 ° | 縮放 | 附件四角 px | 通過 | 關鍵格 目前→放寬 |", "|---|---|---|---|---|---|---|---|"]
    for r in k.get("rows", []):
        if "animation" in r:
            rows.append(f"| {r['character']} | {r['animation']} | {r['pos_px']} | {r['rot_deg']} | {r['scale']} | {r['corner_px']} | "
                        f"{'是' if r['pass'] else '**否**'} | {r['keys_current']}→{r['keys_loose']} |")
    conv = [r for r in k.get("rows", []) if "convert_s_current" in r]
    rows.append("")
    rows += [f"- {r['character']}：曲線轉換 {r['convert_s_current']} s → {r['convert_s_loose']} s，JSON {r['json_bytes_current']} → "
             f"{r['json_bytes_loose']} bytes" for r in conv]
    return "\n".join(rows)


def main():
    doc = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    t = doc.get("text", {})
    md = TEMPLATE
    for key, val in {"TABLE": table(doc), "GATE": gate(doc), "MIGAN": migan(doc) + "\n\n" + t.get("migan", ""),
                     "KEYFRAMES": keyframes(doc) + "\n\n" + t.get("keyframes", ""), "VERDICT": t.get("verdict", ""),
                     "TARGETS": t.get("targets", ""), "LIMITERS": t.get("limiters", ""), "ALGO": t.get("algo", ""),
                     "OPEN": t.get("open", "")}.items():
        md = md.replace("{{" + key + "}}", val)
    Path(sys.argv[2]).write_text(md, encoding="utf-8")
    print(sys.argv[2])


TEMPLATE = Path(__file__).with_name("perf_report_template.md").read_text(encoding="utf-8")

if __name__ == "__main__":
    main()
