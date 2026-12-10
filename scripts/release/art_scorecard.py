"""美術計分表（v1.5.2_v2 tasks 1.1）：逐圖層量測交付圖層，可並列逐部件審查判定。唯讀，只寫 --out。

    python scripts/release/art_scorecard.py <角色資料夾或根資料夾> --out <檔名.json> [--review <REVIEW.json>]
    python scripts/release/art_scorecard.py --compare <舊根資料夾> <新根資料夾> --out <檔名.json>

比較模式（tasks 1.2）列出內容雜湊不同的圖層與採用條件三項（空圖層、離體區塊數、離體像素）各自變好／變壞／不變，
只在一邊出現的圖層列為新增或消失；有任何一項變壞時結束碼 1。

寫出 <檔名>.json 與同名 .md。根資料夾底下有 metadata.json 的子資料夾（最多兩層，例如 <組>/<角色>）各算一個角色，
角色名稱是相對於根資料夾的路徑（與 REVIEW.json 的 <組>/<角色> 對得上）；給的資料夾本身就是角色時名稱是資料夾名。
每個圖層（metadata.json 的 parts，依 z）量：
- opaque_px：alpha > 127 的像素數
- empty：空圖層，與產品 cleanliness.empty 同一個定義（看得見的像素不超過 DUST_PX 個）
- detached_count／detached_px：alpha > 127 的 8 連通區塊中，最大塊以外的區塊數與總像素數（離體區塊，不論大小）
- hard_edge：alpha > 0 區域的邊界像素中 alpha ≥ 250 的比例（只當參考，不是採用條件）；沒有任何 alpha > 0 時為 null
- sha256：圖層 RGBA 像素與尺寸的雜湊（前 16 碼）
輸出不含時間與絕對路徑，同一份輸入重跑得到相同檔案。
"""
import argparse
import hashlib
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
from art_views import load  # noqa: E402
from character_to_spine import cleanliness, load_json, save_json  # noqa: E402

METRICS = ("opaque_px", "detached_count", "detached_px", "hard_edge")
GATES = ("empty", "detached_count", "detached_px")


def characters(root):
    """{角色名稱: 資料夾}，名稱依排序。"""
    root = Path(root)
    if (root / "metadata.json").is_file():
        return {root.name: root}
    found = sorted(p.parent for p in [*root.glob("*/metadata.json"), *root.glob("*/*/metadata.json")])
    return {p.relative_to(root).as_posix(): p for p in found}


def measure_layer(lay):
    a = lay[..., 3]
    opaque = (a > 127).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(opaque, connectivity=8)
    areas = st[1:, 4]
    any_a = (a > 0).astype(np.uint8)
    edge = any_a.astype(bool) & ~cv2.erode(any_a, np.ones((3, 3), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    h, w = a.shape
    return {"opaque_px": int(opaque.sum()), "empty": cleanliness.empty(a),
            "detached_count": max(0, n - 2), "detached_px": int(areas.sum() - areas.max()) if n > 1 else 0,
            "hard_edge": round(float((edge & (a >= 250)).sum() / edge.sum()), 4) if edge.any() else None,
            "sha256": hashlib.sha256(f"{w}x{h}|".encode() + np.ascontiguousarray(lay).tobytes()).hexdigest()[:16]}


def measure(root):
    """[每個圖層一列]，依角色名稱、z 排序。"""
    return [{"character": name, "part": e["name"], "file": e["file"], **measure_layer(lay)}
            for name, wd in characters(root).items() for e, lay in load(wd)[1]]


def stats(values):
    v = np.array([x for x in values if x is not None], float)
    if not len(v):
        return {"n": 0}
    r = lambda x: round(float(x), 4)
    return {"n": len(v), "nonzero": int((v > 0).sum()), "min": r(v.min()), "median": r(np.median(v)), "max": r(v.max())}


def attach_review(rows, review):
    """把 REVIEW.json 的 layer_quality 併進每列；回傳各判定組的量測分布與有判定卻沒有圖層的部件。"""
    verdicts = {f"{c}/{p}": v for c, info in review["characters"].items() for p, v in info["parts"].items()}
    for r in rows:
        v = verdicts.get(f"{r['character']}/{r['part']}") or {}
        r["verdict"], r["reason"] = v.get("layer_quality"), v.get("reason")
    groups = {}
    for g in sorted({r["verdict"] for r in rows if r["verdict"]}):
        mine = [r for r in rows if r["verdict"] == g]
        groups[g] = {"empty": sum(r["empty"] for r in mine), **{m: stats(r[m] for r in mine) for m in METRICS}}
    have = {f"{r['character']}/{r['part']}" for r in rows}
    return {"reviewed": len(verdicts), "matched": len(verdicts.keys() & have), "missing": sorted(verdicts.keys() - have),
            "groups": groups}


def markdown(doc):
    rows = doc["layers"]
    lines = ["# 美術計分表", "", "產生：`python scripts/release/art_scorecard.py`（量測定義見腳本開頭說明）。",
             "離體區塊＝alpha > 127 的 8 連通區塊中最大塊以外的區塊；硬邊比例只當參考。", "", "## 各角色", "",
             "| 角色 | 圖層數 | 空圖層 | 有離體區塊的圖層 | 離體總像素 |", "|---|---:|---|---:|---:|"]
    for c in dict.fromkeys(r["character"] for r in rows):
        mine = [r for r in rows if r["character"] == c]
        lines.append(f"| {c} | {len(mine)} | {', '.join(r['part'] for r in mine if r['empty']) or '-'} | "
                     f"{sum(r['detached_count'] > 0 for r in mine)} | {sum(r['detached_px'] for r in mine)} |")
    review = "review" in doc
    lines += ["", "## 逐圖層", "", "| 角色 | 部件 |" + (" 判定 |" if review else "") + " 不透明像素 | 空圖層 | 離體區塊數 | 離體像素 | 硬邊比例 | 雜湊 |",
              "|---|---|" + ("---|" if review else "") + "---:|---|---:|---:|---:|---|"]
    for r in rows:
        lines.append(f"| {r['character']} | {r['part']} |" + (f" {r['verdict'] or ''} |" if review else "")
                     + f" {r['opaque_px']} | {'空' if r['empty'] else ''} | {r['detached_count']} | {r['detached_px']} | "
                     f"{'' if r['hard_edge'] is None else r['hard_edge']} | `{r['sha256']}` |")
    if review:
        rv = doc["review"]
        lines += ["", "## 審查判定組的分布", "", f"審查 {rv['reviewed']} 個部件，找得到圖層 {rv['matched']} 個。", "",
                  "| 判定 | 量測 | 筆數 | 大於 0 | 最小 | 中位數 | 最大 |", "|---|---|---:|---:|---:|---:|---:|"]
        for g, info in rv["groups"].items():
            lines.append(f"| {g} | empty | {info['opaque_px']['n']} | {info['empty']} | | | |")
            for m in METRICS:
                s = info[m]
                lines.append(f"| {g} | {m} | {s['n']} | {s.get('nonzero', '')} | {s.get('min', '')} | {s.get('median', '')} | {s.get('max', '')} |")
        lines += ["", "## 有判定卻找不到圖層", ""] + ([f"- {p}" for p in rv["missing"]] or ["（無）"])
    return "\n".join(lines) + "\n"


def judge(old, new):
    """採用條件三項各自的 better／worse／same。缺一邊的圖層當成「不存在」：空圖層 false、離體 0。"""
    o = old or {"empty": False, "detached_count": 0, "detached_px": 0}
    n = new or {"empty": False, "detached_count": 0, "detached_px": 0}
    cmp = lambda a, b: "same" if a == b else ("better" if b < a else "worse")
    return {m: cmp(o[m], n[m]) for m in GATES}


def compare(old_root, new_root):
    old = {(r["character"], r["part"]): r for r in measure(old_root)}
    new = {(r["character"], r["part"]): r for r in measure(new_root)}
    doc = {"changed": [], "unchanged": [], "added": [], "removed": []}
    for k in sorted(old.keys() | new.keys()):
        o, n = old.get(k), new.get(k)
        item = {"character": k[0], "part": k[1]}
        if o and n:
            if o["sha256"] == n["sha256"]:
                doc["unchanged"].append(f"{k[0]}/{k[1]}")
            else:
                doc["changed"].append({**item, "verdict": judge(o, n), "old": o, "new": n})
        elif n:
            v = judge(None, n)
            doc["added"].append({**item, "verdict": "worse" if "worse" in v.values() else "same", "new": n})
        else:
            # 空圖層消失是變好；有內容的圖層消失等於交付少了一個部件
            doc["removed"].append({**item, "verdict": "better" if o["empty"] else "worse", "old": o})
    doc["worse"] = any("worse" in c["verdict"].values() for c in doc["changed"]) or \
        any(r["verdict"] == "worse" for r in doc["added"] + doc["removed"])
    return doc


def compare_markdown(doc):
    lines = ["# 美術計分表：兩版比較", "", "採用條件只看三項：空圖層、離體區塊數、離體像素。不透明像素與硬邊比例只列數字。", "",
             f"結果：{'有項目變壞' if doc['worse'] else '沒有項目變壞'}。內容有變 {len(doc['changed'])}、沒有改變 {len(doc['unchanged'])}、"
             f"新增 {len(doc['added'])}、消失 {len(doc['removed'])}。", "", "## 內容有變", "",
             "| 角色 | 部件 | 空圖層 | 離體區塊數 | 離體像素 | 不透明像素 | 硬邊比例 |", "|---|---|---|---|---|---|---|"]
    for c in doc["changed"]:
        o, n, v = c["old"], c["new"], c["verdict"]
        lines.append(f"| {c['character']} | {c['part']} | {v['empty']}（{o['empty']}→{n['empty']}） | "
                     f"{v['detached_count']}（{o['detached_count']}→{n['detached_count']}） | "
                     f"{v['detached_px']}（{o['detached_px']}→{n['detached_px']}） | {o['opaque_px']}→{n['opaque_px']} | "
                     f"{o['hard_edge']}→{n['hard_edge']} |")
    for title, key, side in (("新增", "added", "new"), ("消失", "removed", "old")):
        lines += ["", f"## {title}", ""] + ([f"- {r['character']}/{r['part']}：{r['verdict']}（空圖層 {r[side]['empty']}、"
                                              f"離體 {r[side]['detached_count']} 塊 {r[side]['detached_px']} px）" for r in doc[key]] or ["（無）"])
    lines += ["", "## 沒有改變", ""] + ([f"- {u}" for u in doc["unchanged"]] or ["（無）"])
    return "\n".join(lines) + "\n"


def write(out, doc, md):
    out = Path(out)
    save_json(out, doc)
    out.with_suffix(".md").write_text(md, encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", nargs="?", help="角色資料夾，或含多個角色的根資料夾")
    ap.add_argument("--out", required=True, help="輸出的 JSON 檔名；Markdown 寫在同名 .md")
    ap.add_argument("--review", help="逐部件審查判定檔（REVIEW.json）")
    ap.add_argument("--compare", nargs=2, metavar=("OLD", "NEW"), help="比較兩個版本的根資料夾；有項目變壞時結束碼 1")
    a = ap.parse_args(argv)
    if a.compare:
        doc = compare(*a.compare)
        write(a.out, doc, compare_markdown(doc))
        print(f"changed {len(doc['changed'])}, added {len(doc['added'])}, removed {len(doc['removed'])}, worse {doc['worse']}")
        return 1 if doc["worse"] else 0
    if not a.root:
        ap.error("要給角色資料夾，或用 --compare OLD NEW")
    doc = {"layers": measure(a.root)}
    if a.review:
        doc["review"] = attach_review(doc["layers"], load_json(a.review))
    write(a.out, doc, markdown(doc))
    print(f"{len(doc['layers'])} layers, {sum(r['empty'] for r in doc['layers'])} empty")
    return 0


if __name__ == "__main__":
    sys.exit(main())
