"""perf_ab.py 的原始結果 → PERFORMANCE_FINAL.json（每個情境前後的中位數／P95／最大／次數／失敗、冷暖、各階段、限制因素）。

    python scripts/release/perf_final.py --ab <ab_assistant.json> [--ab <ab_pipeline.json>] --out <PERFORMANCE_FINAL.json>
        [--evidence 名稱=<json> ...] [--text <json>]

情境拆法：energy／four 在每個子程序裡依序是「新值（快取不會命中）」「調回原值」，分成 *_up 與 *_back；
warmup＝新副本的第一次套用（優化後沒有增量紀錄＝全部重做，冷啟動）。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import perf  # noqa: E402


def runs_by_scenario(char):
    out = {}
    for rnd in char.get("rounds", []):
        for side in ("A", "B"):
            r = rnd.get(side) or {}
            if "error" in r:
                out.setdefault("_child_errors", {}).setdefault(side, []).append(r["error"])
                continue
            if r.get("warmup"):
                w = r["warmup"]
                out.setdefault("warmup", {}).setdefault(side, []).append({"ok": w["status"] == "ok", "total_s": w["total_s"],
                                                                         "paths": w["paths"], "load": r.get("load_before")})
            for s, d in (r.get("scenarios") or {}).items():
                for i, x in enumerate(d["runs"]):
                    name = s if s in ("speed",) else f"{s}_{'up' if i % 2 == 0 else 'back'}"
                    out.setdefault(name, {}).setdefault(side, []).append({**x, "load": r.get("load_before")})
            if r.get("replace"):
                out.setdefault("replace_part", {}).setdefault(side, []).extend({**x, "load": r.get("load_before")} for x in r["replace"]["runs"])
    for rnd in char.get("pipeline_rounds", []):
        for side in ("A", "B"):
            r = rnd.get(side) or {}
            out.setdefault("pipeline", {}).setdefault(side, []).extend({**x, "load": r.get("load_before")} for x in r.get("runs", []))
    return out


def summarize(scen, runs, pipeline=False):
    good = [x for x in runs if x.get("ok")]
    loads = [x["load"]["cpu_load_pct"] for x in runs if x.get("load") and x["load"].get("cpu_load_pct") is not None]
    sm = perf.summarize(runs, pipeline=pipeline) if good else {}
    st = perf._stats([x["total_s"] for x in good]) or {}
    return {**st, "failures": len(runs) - len(good), "stages": {k: v["median"] for k, v in (sm.get("stages") or {}).items()},
            "labels": sm.get("labels"), "migan_calls_per_run": sm.get("migan_calls_per_run"),
            "cpu_load_pct_before_child": {"min": min(loads), "max": max(loads)} if loads else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ab", action="append", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--evidence", action="append", default=[])
    ap.add_argument("--text", type=Path, help="限制因素、目標達成與決策的文字（JSON），報告直接引用")
    a = ap.parse_args()
    doc = {"method": ("A＝基準程式（c2s_v151_base，commit 0ef6b91），B＝agent-b/incremental。perf_ab.py 每輪 A 子程序後接 B 子程序（交錯），"
                      "同一套 perf.py 計時、新副本、不開 Viewer（發佈到資料夾）。失敗的執行不計入耗時。"),
           "scenarios": {}, "raw": [], "evidence": {}}
    for p in a.ab:
        ab = json.loads(p.read_text(encoding="utf-8"))
        doc["raw"].append({"file": str(p), "hardware": ab.get("hardware"), "a_src": ab.get("a_src"), "b_src": ab.get("b_src"),
                           "started": ab.get("started"), "finished": ab.get("finished")})
        for name, char in ab["characters"].items():
            for scen, sides in runs_by_scenario(char).items():
                row = doc["scenarios"].setdefault(name, {}).setdefault(scen, {})
                if scen.startswith("_"):
                    row.update(sides)
                    continue
                for side, runs in sides.items():
                    row[side] = summarize(scen, runs, pipeline=scen == "pipeline")
                if row.get("A", {}).get("median") and row.get("B", {}).get("median"):
                    row["speedup_median"] = round(row["A"]["median"] / row["B"]["median"], 1)
    for item in a.evidence:
        k, v = item.split("=", 1)
        doc["evidence"][k] = json.loads(Path(v).read_text(encoding="utf-8"))
    if a.text:
        doc["text"] = json.loads(a.text.read_text(encoding="utf-8"))
    a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, scen in doc["scenarios"].items():
        for s, r in scen.items():
            if "A" in r and "B" in r:
                print(f"{name} {s}: A {r['A'].get('median')} (P95 {r['A'].get('p95')}, n {r['A'].get('n')}, fail {r['A']['failures']}) "
                      f"→ B {r['B'].get('median')} (P95 {r['B'].get('p95')}, n {r['B'].get('n')}, fail {r['B']['failures']})")


if __name__ == "__main__":
    main()
