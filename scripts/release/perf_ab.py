"""優化前後交錯量測（A、B、A、B…）：每一輪先跑基準程式（A）一個子程序，再跑優化後（B）一個子程序，
兩邊看到同樣的背景負載。每個子程序用 perf.py 的同一套計時（新副本、不開 Viewer）。

    python scripts/release/perf_ab.py --a <基準 src> --b <優化 src> --chars "人物 拷贝" --rounds 5 --runs 2 \
        --scenarios warmup,speed,energy_new,energy,four,replace --pipeline-rounds 5 --out <json>

結果：每個角色、每一邊、每個情境的所有執行（含失敗）、中位數／P95／最大值，冷（每個子程序的第一次）與暖分開。
可續跑：輸出 JSON 已有的輪次跳過。
"""
import argparse
import json
import statistics
import sys
from argparse import Namespace
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import perf  # noqa: E402


def stats(xs):
    return perf._stats(xs)


def collect(doc):
    """{角色: {情境: {A/B: {...}}}}：把各輪的執行合在一起再統計。"""
    out = {}
    for name, c in doc["characters"].items():
        scen = {}
        for rnd in c.get("rounds", []):
            for side in ("A", "B"):
                r = rnd.get(side) or {}
                if "error" in r:
                    scen.setdefault("_child_errors", {}).setdefault(side, []).append(r["error"])
                    continue
                if r.get("warmup"):
                    scen.setdefault("warmup", {}).setdefault(side, []).append(
                        {"ok": r["warmup"]["status"] == "ok", "total_s": r["warmup"]["total_s"], "paths": r["warmup"]["paths"], "first": True})
                for s, d in (r.get("scenarios") or {}).items():
                    scen.setdefault(s, {}).setdefault(side, []).extend(
                        {**x, "first": i == 0 and not r.get("warmup")} for i, x in enumerate(d["runs"]))
                if r.get("replace"):
                    scen.setdefault("replace_part", {}).setdefault(side, []).extend({**x, "first": False} for x in r["replace"]["runs"])
        for rnd in c.get("pipeline_rounds", []):
            for side in ("A", "B"):
                r = rnd.get(side) or {}
                scen.setdefault("pipeline", {}).setdefault(side, []).extend({**x, "first": True} for x in r.get("runs", []))
        table = {}
        for s, sides in scen.items():
            if s.startswith("_"):
                table[s] = sides
                continue
            row = {}
            for side, runs in sides.items():
                good = [x for x in runs if x.get("ok")]
                sm = perf.summarize(runs, pipeline=s == "pipeline") if good else {"failures": len(runs)}
                row[side] = {"all": stats([x["total_s"] for x in good]), "warm": stats([x["total_s"] for x in good if not x["first"]]),
                             "cold": stats([x["total_s"] for x in good if x["first"]]), "failures": len(runs) - len(good),
                             "stages": sm.get("stages"), "labels": sm.get("labels"), "migan_calls_per_run": sm.get("migan_calls_per_run")}
            if "A" in row and "B" in row and row["A"]["all"] and row["B"]["all"]:
                row["speedup_median"] = round(row["A"]["all"]["median"] / row["B"]["all"]["median"], 2)
            table[s] = row
        out[name] = table
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, type=Path)
    ap.add_argument("--b", required=True, type=Path)
    ap.add_argument("--chars", required=True)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--scenarios", default="warmup,speed,energy_new,energy,four,replace")
    ap.add_argument("--replace-runs", type=int, default=1)
    ap.add_argument("--pipeline-rounds", type=int, default=0)
    ap.add_argument("--pipeline-chars", default=None)
    ap.add_argument("--work", type=Path, default=perf.ROOT.parent / "perf_work" / "agent_b" / "ab")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    doc = json.loads(a.out.read_text(encoding="utf-8")) if a.out.exists() else {}
    doc.setdefault("started", datetime.now().isoformat(timespec="seconds"))
    doc.setdefault("hardware", perf.hardware())
    doc.update(a_src=str(a.a), b_src=str(a.b), method="A/B 交錯：每輪 A 子程序後接 B 子程序，同一套 perf.py 計時；失敗的執行不計入耗時")
    doc.setdefault("characters", {})

    def side(label, src, runs=None):
        return Namespace(src=src.resolve(), label=label, out=None, runs=runs or a.runs, work=a.work / label, scenarios=a.scenarios,
                         replace_runs=a.replace_runs, pipeline_runs=1)

    def save():
        doc["summary"] = collect(doc)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")

    sides = {"A": side("A", a.a), "B": side("B", a.b)}
    for s in sides.values():
        (s.work / "_parts").mkdir(parents=True, exist_ok=True)
    for name in [c for c in a.chars.split(",") if c]:
        c = doc["characters"].setdefault(name, {"rounds": [], "pipeline_rounds": []})
        while len(c["rounds"]) < a.rounds:
            rnd = {}
            for key, s in sides.items():
                rnd[key] = perf.run_child(s, "child", name, s.work / "_parts" / f"{name}.json")
                print(f"[{name}] round {len(c['rounds']) + 1} {key} done", flush=True)
            c["rounds"].append(rnd)
            save()
    for name in [c for c in (a.pipeline_chars or a.chars).split(",") if c]:
        c = doc["characters"].setdefault(name, {"rounds": [], "pipeline_rounds": []})
        while len(c["pipeline_rounds"]) < a.pipeline_rounds:
            rnd = {key: perf.run_child(s, "child-pipeline", name, s.work / "_parts" / f"{name}.pipeline.json") for key, s in sides.items()}
            c["pipeline_rounds"].append(rnd)
            print(f"[{name}] pipeline round {len(c['pipeline_rounds'])} done", flush=True)
            save()
    doc["finished"] = datetime.now().isoformat(timespec="seconds")
    save()
    print(json.dumps(doc["summary"], ensure_ascii=False)[:3000])


if __name__ == "__main__":
    main()
