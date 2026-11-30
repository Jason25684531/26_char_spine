"""官方 3.8 runtime 取樣 v1.5.0 輸出，與 v1.4.1 基準取樣逐格比對（門檻凍結於 design.md D3，不得放寬）。

    python scripts/release/parity.py --new output/v1.5.0/acceptance

輸出 docs/acceptance/v1.5.0/parity.json 與 parity.md；有 FAIL 時 exit 1，缺 Java／jar（BLOCKED）時 exit 2。
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from character_to_spine import spine38_runtime  # noqa: E402
from baseline import corners  # noqa: E402  同資料夾；region 附件四角（RegionAttachment.updateOffset）

BASE = ROOT / "docs" / "acceptance" / "v1.5.0" / "baseline" / "samples"
OUT = ROOT / "docs" / "acceptance" / "v1.5.0"
FPS = 60
POS, ROT, SCALE = 0.5, 0.1, 0.002  # px、度、比例（D3）
CORNER = 0.5  # 附件四角世界座標 px
SEAM_TOL = 1e-3  # px／度：float32（runtime）表示誤差，不是門檻放寬
OLD = ROOT / "output" / "v1.4.1" / "acceptance"
EXACT = 1e-4  # float32（runtime）對 float64（JSON 數值）的表示誤差，非動畫差


def decompose(m):
    x, y, a, b, c, d = m
    return x, y, math.degrees(math.atan2(c, a)), math.hypot(a, c), math.hypot(b, d)


def pose_diff(p, q):
    """兩個姿勢逐骨頭的最大差：(位置 px, 旋轉度, 縮放, 骨頭索引 ×3)。"""
    best = [0.0, 0.0, 0.0, -1, -1, -1]
    for i, (m, n) in enumerate(zip(p, q)):
        x1, y1, r1, sx1, sy1 = decompose(m)
        x2, y2, r2, sx2, sy2 = decompose(n)
        vals = (math.hypot(x1 - x2, y1 - y2), abs((r1 - r2 + 180) % 360 - 180), max(abs(sx1 - sx2), abs(sy1 - sy2)))
        for k, v in enumerate(vals):
            if v > best[k]:
                best[k], best[k + 3] = v, i
    return best


def structure(old, new):
    errs = []
    if list(old["animations"]) != list(new["animations"]):
        errs.append(f"動畫名稱／數量不同：{list(old['animations'])} → {list(new['animations'])}")
    if old["bones"] != new["bones"]:
        errs.append(f"骨頭名稱不同：{old['bones']} → {new['bones']}")
    for o, n in zip(old["setup"], new["setup"]):
        for k in o:
            same = o[k] == n.get(k) if isinstance(o[k], (str, type(None))) else abs(o[k] - n.get(k, math.nan)) <= EXACT
            if not same:
                errs.append(f"骨頭 {o['name']} 的 {k} 不同：{o[k]} → {n.get(k)}")
    if old["slots"] != new["slots"]:
        errs.append(f"插槽順序／骨頭／附件不同：{old['slots']} → {new['slots']}")
    for name in set(old["animations"]) & set(new["animations"]):
        do, dn = old["animations"][name]["duration"], new["animations"][name]["duration"]
        if abs(do - dn) > EXACT:
            errs.append(f"動畫 {name} 長度不同：{do} → {dn}")
    return errs


def corner_diff(old_skel, new_skel, bones, fo, fn):
    """最大四角距離 px 與對應插槽名。"""
    best = (0.0, None)
    for slot, po, pn in zip(old_skel["slots"], corners(old_skel, fo, bones), corners(new_skel, fn, bones)):
        for (x1, y1), (x2, y2) in zip(po, pn):
            if math.hypot(x1 - x2, y1 - y2) > best[0]:
                best = (math.hypot(x1 - x2, y1 - y2), slot["name"])
    return best


def compare(char, old, new, old_skel, new_skel):
    rows, errs = [], structure(old, new)
    for name, o in old["animations"].items():
        n = new["animations"].get(name)
        if n is None:
            continue
        if len(o["frames"]) != len(n["frames"]):
            errs.append(f"動畫 {name} 取樣格數不同：{len(o['frames'])} → {len(n['frames'])}")
            continue
        worst, corner = [0.0, 0.0, 0.0, None, None, None], (0.0, None)
        for t, fo, fn in zip(o["times"], o["frames"], n["frames"]):
            cd = corner_diff(old_skel, new_skel, old["bones"], fo, fn)
            if cd[0] > corner[0]:
                corner = (cd[0], (cd[1], round(t, 4)))
            d = pose_diff(fo, fn)
            for k in range(3):
                if d[k] > worst[k]:
                    worst[k], worst[k + 3] = d[k], (old["bones"][d[k + 3]], round(t, 4))
        seam_o, seam_n = pose_diff(o["frames"][0], o["frames"][-1]), pose_diff(n["frames"][0], n["frames"][-1])
        seam_ok = all(seam_n[k] <= seam_o[k] + SEAM_TOL for k in range(3))
        ok = worst[0] <= POS and worst[1] <= ROT and worst[2] <= SCALE and corner[0] <= CORNER and seam_ok
        rows.append({"character": char, "animation": name, "frames": len(o["frames"]),
                     "pos_px": worst[0], "pos_at": worst[3], "rot_deg": worst[1], "rot_at": worst[4],
                     "scale": worst[2], "scale_at": worst[5],
                     "corner_px": corner[0], "corner_at": corner[1], "seam_old": seam_o[:3], "seam_new": seam_n[:3],
                     "seam_ok": seam_ok, "status": "PASS" if ok else "FAIL"})
    return rows, errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", required=True, help="v1.5.0 的 acceptance 資料夾（內含各角色工作目錄）")
    ap.add_argument("--out", default=str(OUT), help="報告資料夾（預設 docs/acceptance/v1.5.0）")
    a = ap.parse_args()
    new_root, out = Path(a.new), Path(a.out)
    result = {"thresholds": {"pos_px": POS, "rot_deg": ROT, "scale": SCALE, "corner_px": CORNER, "seam_tol": SEAM_TOL},
              "seam_tol_note": "1e-3 是 float32（runtime）對 float64（基準）的表示誤差容許，不是門檻放寬", "fps": FPS,
              "baseline": "v1.4.1 Python 三次 bezier 解法（8e0f33e preview.py）", "new": "官方 spine-libgdx 3.8.99（Skeleton Viewer jar）",
              "characters": {}, "rows": []}
    status = "PASS"
    for base in sorted(BASE.glob("*.json")):
        char = base.stem
        path = new_root / char / "spine" / "character.json"
        entry = result["characters"][char] = {"json": str(path), "errors": []}
        if not path.is_file():
            entry["errors"].append("找不到新版 character.json")
            status = "FAIL"
            continue
        old = json.loads(base.read_text(encoding="utf-8"))
        got = spine38_runtime.sample(path, FPS, times={n: a["times"] for n, a in old["animations"].items()})
        if "status" in got:
            entry["errors"].append(f"{got['status']}：{got['detail']}")
            status = "BLOCKED" if got["status"] == "BLOCKED" and status != "FAIL" else "FAIL"
            continue
        entry["spine"] = got.get("spine")
        old_skel = json.loads((OLD / char / "spine" / "character.json").read_text(encoding="utf-8"))
        new_skel = json.loads(path.read_text(encoding="utf-8"))
        rows, errs = compare(char, old, got, old_skel, new_skel)
        entry["errors"] += errs
        result["rows"] += rows
        if errs or any(r["status"] == "FAIL" for r in rows):
            status = "FAIL"
    result["status"] = status
    out.mkdir(parents=True, exist_ok=True)
    (out / "parity.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# v1.5.0 逐格一致性：{status}", "",
          f"基準：{result['baseline']}；新版：{result['new']}；{FPS} fps 全部格 ∪ v1.4.1 全部關鍵格時間 ∪ 動畫結尾。",
          f"門檻（凍結）：位置 ≤ {POS} px、旋轉 ≤ {ROT}°、縮放 ≤ {SCALE}、附件四角 ≤ {CORNER} px；循環接縫新版不大於舊版"
          f"（容許 {SEAM_TOL} px／度，這是 float32 表示誤差，不是門檻放寬）。", "",
          "| 角色 | 動畫 | 格數 | 最大位置差 px（骨頭@秒） | 最大旋轉差 °（骨頭@秒） | 最大縮放差（骨頭@秒） | 附件四角最大差 px（插槽@秒） | 接縫 | 結果 |",
          "|---|---|---|---|---|---|---|---|---|"]
    at = lambda v: f"{v[0]}@{v[1]}" if v else "-"  # noqa: E731
    for r in result["rows"]:
        md.append(f"| {r['character']} | {r['animation']} | {r['frames']} | {r['pos_px']:.4f}（{at(r['pos_at'])}） | "
                  f"{r['rot_deg']:.4f}（{at(r['rot_at'])}） | {r['scale']:.5f}（{at(r['scale_at'])}） | "
                  f"{r['corner_px']:.4f}（{at(r['corner_at'])}） | "
                  f"{'OK' if r['seam_ok'] else 'FAIL'} | {r['status']} |")
    errs = [(c, e) for c, v in result["characters"].items() for e in v["errors"]]
    if errs:
        md += ["", "## 結構／執行錯誤", ""] + [f"- {c}：{e}" for c, e in errs]
    (out / "parity.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"parity：{status}（{len(result['rows'])} 段動畫）→ {out / 'parity.md'}")
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[status]


if __name__ == "__main__":
    sys.exit(main())
