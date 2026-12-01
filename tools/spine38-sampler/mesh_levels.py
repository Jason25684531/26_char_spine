"""Mesh 關閉時輸出不變（tasks 5.5）與各級距實測（5.9）。

用法：python mesh_levels.py <基準版 src 資料夾> <輸出 JSON> <工作資料夾> <角色資料夾>…
每個角色只複製需要的檔案到 <工作資料夾>/<角色>/，並先把 parts.json 的 source 改成副本自己（不寫回原專案）。
1. 以基準版程式（加入 Mesh 之前）匯出 spine/，記下 JSON、Atlas、貼圖的 SHA-256。
2. 以目前的程式 configure(enabled=False) → 雜湊必須相同；啟用 2,000 面再停用 → 仍相同。
3. 100、500、2,000、5,000、10,000 各級距：實際面數、頂點數、產生時間、輸出檔大小、官方 3.8.99 runtime 能否載入、
   runtime 讀到的頂點數與三角形數是否與紀錄相同、動畫中翻面數、初始姿勢頂點與 region 位置的最大差。
"""
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

LEVELS = (100, 500, 2000, 5000, 10000)
COPY = ("parts.json", "metadata.json", "rig.json", "animations.json", "tuning.json", "layers", "masks", "source_rgba.png")


def hashes(wd):
    out = wd / "spine"
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir()) if p.suffix in (".json", ".atlas", ".png")}


def run_with(src, code, wd):
    r = subprocess.run([sys.executable, "-c", code, str(wd)], env={**__import__("os").environ, "PYTHONPATH": str(src)},
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(r.stderr[-2000:])
    return r.stdout


def main(base_src, out_json, work, *chars):
    from character_to_spine import load_json, mesh, spine38_runtime
    report = {}
    for c in map(Path, chars):
        wd = Path(work) / c.name
        shutil.rmtree(wd, ignore_errors=True)
        wd.mkdir(parents=True)
        for n in COPY:
            if (c / n).is_dir():
                shutil.copytree(c / n, wd / n)
            elif (c / n).exists():
                shutil.copy2(c / n, wd / n)
        doc = json.loads((wd / "parts.json").read_text(encoding="utf-8"))
        doc["source"] = str(wd / "parts.json")
        (wd / "parts.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        export = "import sys;from character_to_spine import spine_exporter;spine_exporter.export(sys.argv[1])"
        run_with(base_src, export, wd)
        base = hashes(wd)
        mesh.configure(wd, False)
        off = hashes(wd)
        mesh.configure(wd, True, 2000)
        mesh.configure(wd, False)
        again = hashes(wd)
        entry = {"files": sorted(base), "off_equal_base": off == base, "on_then_off_equal_base": again == base, "levels": []}
        meta = load_json(wd / "metadata.json")
        ox, oy = meta["origin"]
        entries = {e["name"]: e for e in meta["parts"]}
        for target in LEVELS:
            t0 = time.perf_counter()
            r = mesh.configure(wd, True, target)
            seconds = time.perf_counter() - t0
            spine = wd / "spine"
            got = spine38_runtime.sample(spine / "character.json", fps=30)
            row = {"target": target, "triangles": r["triangles"], "vertices": r["vertices"], "seconds": round(seconds, 2),
                   "mesh_parts": sum(p["type"] == "mesh" for p in r["parts"].values()), "parts": len(r["parts"]),
                   "json_bytes": (spine / "character.json").stat().st_size, "atlas_bytes": (spine / "character.atlas").stat().st_size,
                   "texture_bytes": sum(p.stat().st_size for p in spine.glob("character*.png")),
                   "max_part_vertices": max(p["vertices"] for p in r["parts"].values()),
                   "warnings": r["warnings"], "repair_needed": r["repair_needed"], "runtime": got.get("status", "PASS")}
            if row["runtime"] == "PASS":
                atts = load_json(spine / "character.json")["skins"][0]["attachments"]
                counts_ok, flips, err = True, 0, 0.0
                for m in got["meshes"]:
                    p = r["parts"][m["slot"]]
                    counts_ok &= m["vertices"] == p["vertices"] and m["triangles"] == p["triangles"] and m["max_index"] < m["vertices"]
                    flips += sum(m["flips"].values())
                    e = entries[m["slot"]]
                    uv = np.array(atts[m["slot"]][m["slot"]]["uvs"]).reshape(-1, 2)
                    expect = np.c_[e["x"] + uv[:, 0] * e["w"] - ox, oy - (e["y"] + uv[:, 1] * e["h"])]
                    err = max(err, float(np.abs(np.array(m["setup"]).reshape(-1, 2) - expect).max()))
                row.update(runtime_counts_match=counts_ok, runtime_flips=flips, setup_max_error_px=round(err, 4),
                           runtime_meshes=len(got["meshes"]))
            else:
                row["runtime_detail"] = got.get("detail")
            entry["levels"].append(row)
            print(c.name, target, row["triangles"], row["vertices"], row["seconds"], row["runtime"], flush=True)
        mesh.configure(wd, False)
        entry["final_off_equal_base"] = hashes(wd) == base
        report[c.name] = entry
    Path(out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(out_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
