"""增量更新的逐位元一致性 Gate（incremental-update：增量結果與完整結果一致）。

    python scripts/release/incremental_gate.py --chars "01_magician,人物 拷贝" [--work <資料夾>] [--out <json>]

每個角色先在一份副本（perf.make_copy：output/v1.5.2/characters 不會被寫到）上完整生成一次（pipeline.run 會寫增量紀錄），
再把生成完的工作目錄複製成第二份，對兩份做同樣的修改：
inc 走 service.apply_params（增量），full 走 service.apply_params(no_cache=True)（每個階段都重做、露出範圍不讀快取）。
第一步不做修改：驗證生成時寫的紀錄所代表的狀態等於完整重做的結果。
每一步之後比對 spine/（JSON、Atlas、貼圖頁、images/）、layers/、masks/、repair_masks/ 的位元組，以及 metadata.json 的內容（鍵的順序不計）。
不開 Skeleton Viewer：同步走「發佈到資料夾、沒有開著的 Viewer」路徑。需要 C2S_PERF_ROOT 指向有 output/ 的主檢出。
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import perf  # noqa: E402

COMPARED = ("spine/character.json", "spine/character.atlas", "spine/images", "layers", "masks", "repair_masks", "metadata.json")


def digest(wd):
    out = {}
    for rel in [*COMPARED, *[f"spine/{p.name}" for p in (wd / "spine").glob("character*.png")]]:
        p = wd / rel
        for f in sorted(p.rglob("*")) if p.is_dir() else [p]:
            if f.is_file():
                raw = f.read_bytes()
                if rel == "metadata.json":  # 狀態檔比內容：沿用與重做寫入部件欄位的順序不同，值相同
                    raw = json.dumps(json.loads(raw), sort_keys=True, ensure_ascii=False).encode("utf-8")
                out[f.relative_to(wd).as_posix()] = hashlib.sha256(raw).hexdigest()
    return out


def edit_layer(wd):
    """一個圖層檔被美術改過：最大圖層中央 8x8 的不透明像素顏色改掉（alpha 不變）。"""
    import numpy as np
    from PIL import Image
    p = max((wd / "layers").glob("*.png"), key=lambda f: f.stat().st_size)
    im = np.array(Image.open(p).convert("RGBA"))
    h, w = im.shape[:2]
    box = im[h // 2 - 4:h // 2 + 4, w // 2 - 4:w // 2 + 4]
    box[..., :3] = 255 - box[..., :3]
    Image.fromarray(im).save(p)
    return p.name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chars", default="01_magician,人物 拷贝")
    ap.add_argument("--work", type=Path, default=perf.ROOT / "output" / "work" / "perf_work" / "agent_b" / "gate")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    os.environ.setdefault("C2S_ASSISTANT_CONFIG", str(a.work / "assistant.json"))
    from character_to_spine import load_json, pipeline, save_json
    from character_to_spine_assistant import service as svc
    doc = {"src": str(Path(svc.__file__).resolve().parents[1]), "characters": {}}
    out = a.out or a.work / "incremental_gate.json"
    for name in [c for c in a.chars.split(",") if c]:
        wds = {}
        image, wds["inc"] = perf.make_copy(name, a.work / "inc" / name, a.work / "inc" / "_src" / name, sidecar_from_workdir=True)
        wds["full"] = a.work / "full" / name
        r = pipeline.run(image, ",".join(load_json(wds["inc"] / "animations.json")), workdir=wds["inc"], viewer=False,
                         engine=load_json(wds["inc"] / "metadata.json").get("engine", "auto"))
        print(f"[{name}] 生成：{r['status']}", flush=True)
        shutil.rmtree(wds["full"], ignore_errors=True)
        shutil.copytree(wds["inc"], wds["full"])
        for f in wds["full"].glob("*.json"):  # 工作目錄路徑改指向複本自己
            save_json(f, perf._rewrite(load_json(f), [(str(wds["inc"]), str(wds["full"]))]))
        cur = svc.get_params(wds["inc"])["happy"]
        steps = [("生成後首次套用（沿用生成時的紀錄）", {}), ("沒有改變", {}), ("只改速度", {"speed": cur["speed"] + 0.3}),
                 ("一段動畫幅度加大", {"energy": cur["energy"] + 0.4}), ("幅度調回", {"energy": cur["energy"]}),
                 ("四個參數一起", {"energy": cur["energy"] + 0.2, "hair": cur["hair"] + 0.3, "body": cur["body"] - 0.2,
                                  "speed": cur["speed"] - 0.2}),
                 ("改一個圖層檔", "layer")]
        rows = []
        for label, change in steps:
            row = {"step": label}
            for side, wd in wds.items():
                if change == "layer":
                    row["layer"] = edit_layer(wd)
                else:
                    for k, v in change.items():
                        svc.set_param(wd, "happy", k, round(v, 3))
                seen = []
                t = time.perf_counter()
                r = svc.apply_params(wd, progress=lambda s, f, m, reused=False: seen.append([s, reused]), no_cache=side == "full")
                row[side] = {"status": r["status"], "s": round(time.perf_counter() - t, 2),
                             "reused": [s for s, re in seen if re], "message": None if r["status"] == "ok" else r.get("message")}
            da, db = digest(wds["inc"]), digest(wds["full"])
            row["files"] = len(da)
            row["differ"] = sorted(k for k in set(da) | set(db) if da.get(k) != db.get(k))
            row["identical"] = not row["differ"] and row["inc"]["status"] == row["full"]["status"] == "ok"
            rows.append(row)
            print(f"[{name}] {label}: identical={row['identical']} inc {row['inc']['s']} s reused={row['inc']['reused']} "
                  f"full {row['full']['s']} s differ={row['differ'][:5]}", flush=True)
            doc["characters"][name] = rows
            out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    doc["passed"] = all(r["identical"] for rows in doc["characters"].values() for r in rows)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("PASS" if doc["passed"] else "FAIL", out)
    return 0 if doc["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
