"""原型（tasks 4.8）：3.8 關鍵格簡化。把曲線轉換的細分門檻放寬到 design D3 原本的 0.05°／0.05 px／0.001，
看關鍵格與轉換時間省多少，並以官方 3.8 runtime 取樣與目前輸出比對一致性門檻（世界位置 ≤0.5 px、旋轉 ≤0.1°、
縮放 ≤0.002、附件四角 ≤0.5 px）。只讀角色資料，輸出寫在 --out。

    python scripts/release/keyframe_prototype.py --chars "01_magician,人物 拷贝" --out <json>
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import perf  # noqa: E402
from baseline import corners  # noqa: E402
from parity import CORNER, POS, ROT, SCALE, pose_diff  # noqa: E402

from character_to_spine import spine38_runtime, spine_exporter  # noqa: E402

LOOSE = {"rotate": 0.05, "translate": 0.05, "scale": 0.001}


def build(wd, tol):
    spine_exporter._CONVERTED.clear()
    old = dict(spine_exporter.TOLERANCE)
    spine_exporter.TOLERANCE.update(tol)
    try:
        stats = {}
        t = time.perf_counter()
        data = spine_exporter.build_skeleton(wd, stats=stats)
        return data, stats, time.perf_counter() - t
    finally:
        spine_exporter.TOLERANCE.update(old)
        spine_exporter._CONVERTED.clear()


def keys(data):
    return sum(len(k) for a in data["animations"].values() for tls in a["bones"].values() for k in tls.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chars", default="01_magician,人物 拷贝")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in a.chars.split(","):
        wd = perf.ACCEPT / name
        cur, cur_stats, cur_s = build(wd, {})
        loose, loose_stats, loose_s = build(wd, LOOSE)
        paths = {}
        for label, data in (("current", cur), ("loose", loose)):
            p = a.out / name / f"{label}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            paths[label] = p
        s0 = spine38_runtime.sample(paths["current"], 60)
        s1 = spine38_runtime.sample(paths["loose"], 60)
        if "animations" not in s0 or "animations" not in s1:
            rows.append({"character": name, "error": [s0.get("detail"), s1.get("detail")]})
            continue
        for anim in cur["animations"]:
            o, n = s0["animations"][anim], s1["animations"][anim]
            worst = [0.0, 0.0, 0.0, 0.0]
            for fo, fn in zip(o["frames"], n["frames"]):
                d = pose_diff(fo, fn)
                worst[:3] = [max(worst[i], d[i]) for i in range(3)]
                for po, pn in zip(corners(cur, fo, s0["bones"]), corners(loose, fn, s1["bones"])):
                    worst[3] = max(worst[3], *(((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5 for (x1, y1), (x2, y2) in zip(po, pn)))
            ok = worst[0] <= POS and worst[1] <= ROT and worst[2] <= SCALE and worst[3] <= CORNER
            rows.append({"character": name, "animation": anim, "frames": len(o["frames"]), "pos_px": round(worst[0], 4),
                         "rot_deg": round(worst[1], 4), "scale": round(worst[2], 5), "corner_px": round(worst[3], 4), "pass": ok,
                         "keys_current": keys({"animations": {anim: cur["animations"][anim]}}),
                         "keys_loose": keys({"animations": {anim: loose["animations"][anim]}})})
            print(rows[-1], flush=True)
        rows.append({"character": name, "convert_s_current": round(cur_s, 3), "convert_s_loose": round(loose_s, 3),
                     "added_keys_current": cur_stats["added_keys"], "added_keys_loose": loose_stats["added_keys"],
                     "json_bytes_current": paths["current"].stat().st_size, "json_bytes_loose": paths["loose"].stat().st_size})
        print(rows[-1], flush=True)
    doc = {"loose_tolerance": LOOSE, "current_tolerance": spine_exporter.TOLERANCE, "thresholds": {"pos": POS, "rot": ROT, "scale": SCALE,
           "corner": CORNER}, "rows": rows, "all_pass": all(r.get("pass", True) for r in rows if "error" not in r)}
    (a.out / "keyframe_prototype.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("all_pass", doc["all_pass"])


if __name__ == "__main__":
    main()
