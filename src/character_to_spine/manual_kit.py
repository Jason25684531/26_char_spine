"""人工補畫素材包：所有自動方法都沒通過的部件，給美術一份精確到像素的素材，補完用一條指令放回。

manual/<部件>/（所有圖與原圖同座標，裁切框寫在 README.md）：
  source_crop.png     原圖裁切（部件四周留白）
  visible.png         部件看得見的像素（不能改）
  repair_mask.png     要畫的範圍（白）
  amodal_outline.png  原圖上疊部件完整輪廓（綠）與要畫的範圍（紅）；沒有完整輪廓時只有紅
  best_candidate.png  量測最好的自動結果（可當底稿；沒有時不輸出）
  README.md           原因、試過的方法、放回指令
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import save_image, write_if_changed

PAD = 24
KIT = ("source_crop.png", "visible.png", "repair_mask.png", "amodal_outline.png", "best_candidate.png", "README.md")


def _best(odir, rec):
    """量測最好、而且沒有被目視判定不通過以外原因淘汰的融合結果；沒有時 None。"""
    from .gen_repair import _score
    tried = [a for a in rec.get("attempts", []) if a.get("fused_candidate") and (Path(odir) / a["fused_candidate"]).exists()
             and a.get("metrics")]
    return min(tried, key=lambda a: _score(a["metrics"]), default=None)


def write(wd, entries, canvas, odir, prov):
    """為每個 needs_manual 的部件寫出素材包，刪除已不需要的舊素材包。回傳 {部件: 資料夾}。"""
    from .exposure import describe_sources
    wd = Path(wd)
    root = wd / "manual"
    keep = {e["name"] for e in entries if e["status"] == "needs_manual"}
    if root.is_dir():
        for d in root.iterdir():
            if d.is_dir() and d.name not in keep:  # 美術可能把工作檔（PSD）存在這裡：只刪素材包自己的檔
                for f in KIT:
                    (d / f).unlink(missing_ok=True)
                if not any(d.iterdir()):
                    d.rmdir()
    if not keep:
        return {}
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    h, w = src.shape[:2]
    out = {}
    for e in entries:
        name = e["name"]
        if name not in keep:
            continue
        masks = wd / "masks"
        vis = np.array(Image.open(masks / f"{name}.visible.png")) if (masks / f"{name}.visible.png").exists() else None
        rep = np.array(Image.open(masks / f"{name}.repair.png")) if (masks / f"{name}.repair.png").exists() else None
        am_path = masks / f"{name}.amodal.png"
        amodal = np.array(Image.open(am_path)) if am_path.exists() else None
        if vis is None or rep is None:
            continue
        ring_path = masks / f"{name}.exposed.png"
        ring = np.array(Image.open(ring_path)) if ring_path.exists() else None
        if ring is not None and (ring > 0).any():  # 只需要補動畫會露出的那一圈，不是整個被遮區
            rep = ring
        area = (vis > 0) | (rep > 0) | (amodal > 0 if amodal is not None else False)
        ys, xs = np.nonzero(area)
        if len(xs) == 0:
            continue
        x0, y0 = max(0, int(xs.min()) - PAD), max(0, int(ys.min()) - PAD)
        x1, y1 = min(w, int(xs.max()) + PAD + 1), min(h, int(ys.max()) + PAD + 1)
        d = root / name
        d.mkdir(parents=True, exist_ok=True)
        crop = (slice(y0, y1), slice(x0, x1))
        save_image(Image.fromarray(src[crop]), d / "source_crop.png")
        visible = src.copy()
        visible[..., 3] = np.minimum(src[..., 3], vis)
        save_image(Image.fromarray(visible[crop]), d / "visible.png")
        save_image(Image.fromarray(np.where(rep[crop] > 0, 255, 0).astype(np.uint8)), d / "repair_mask.png")
        over = src[crop][..., :3].copy()
        over = (over * 0.5 + 127).astype(np.uint8)
        if amodal is not None:
            edge = cv2.morphologyEx((amodal[crop] > 0).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
            over[edge] = (0, 200, 0)
        over[rep[crop] > 0] = (over[rep[crop] > 0] * 0.4 + np.array([255, 0, 0]) * 0.6).astype(np.uint8)
        save_image(Image.fromarray(over), d / "amodal_outline.png")
        rec = prov.get("parts", {}).get(name, {})
        best = _best(odir, rec)
        tried = [f"- 第 {i + 1} 次：{a.get('strategy')}（{a.get('source')}），數值 {a.get('verdict')}"
                 + (f"，目視 {a['review']['verdict']}：{a['review']['note']}" if a.get("review") else "")
                 + (f"；{'；'.join(a['reasons'])}" if a.get("reasons") else "")
                 for i, a in enumerate(rec.get("attempts", []))]
        if best:
            layer = np.array(Image.open(Path(odir) / best["fused_candidate"]).convert("RGBA"))
            if layer.shape[:2] == (h, w):
                save_image(Image.fromarray(layer[crop]), d / "best_candidate.png")
        elif e.get("file") and (wd / e["file"]).exists():  # 原有引擎的草稿
            draft = np.zeros((h, w, 4), np.uint8)
            lay = np.array(Image.open(wd / e["file"]).convert("RGBA"))
            draft[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]] = lay
            save_image(Image.fromarray(draft[crop]), d / "best_candidate.png")
        readme = [f"# {name}：人工補畫素材", "",
                  f"原因：{e.get('reason') or '自動方法未通過'}", "",
                  f"畫布 {w}x{h}，本資料夾所有圖片都是裁切框 x={x0}..{x1 - 1}、y={y0}..{y1 - 1}（寬 {x1 - x0}、高 {y1 - y0}）。", "",
                  "## 怎麼畫", "",
                  "1. 以 `best_candidate.png`（若有）或 `visible.png` 為底稿。",
                  "2. 只在 `repair_mask.png` 白色範圍內畫；`visible.png` 的像素不要改。"
                  + ("白色範圍是動畫會露出的那一圈（" + "、".join(sorted(e["exposed"]["animations"])) + "）；"
                     "之後要加新動作或加大幅度時，露出範圍會變大，需要再補。" if e.get("exposed", {}).get("px") else ""),
                  "3. `amodal_outline.png`：綠線＝自動推得的部件完整輪廓（參考），紅色＝要畫的範圍。" if amodal is not None else
                  "3. `amodal_outline.png`：紅色＝要畫的範圍。這個部件沒有可靠的完整輪廓，被遮住的形狀請依角色設計判斷。",
                  f"4. 放回整張畫布大小（{w}x{h}）的透明 PNG：左上角對齊 x={x0}、y={y0}。", "",
                  "## 放回", "",
                  f"把畫好的圖放回整張畫布座標（左上角放在 x={x0}、y={y0}）後執行：", "",
                  f"    c2s prepare -w <工作目錄> --replace {name}=<畫好的整張畫布 PNG>", "",
                  "之後 `c2s run <圖片> -w <工作目錄> --resume` 接續綁骨與動畫。", "",
                  "## 自動方法試過的紀錄", ""] + (tried or ["- 沒有任何補圖候選（只有原有引擎的草稿）"])
        ring_tried = describe_sources(e.get("exposed", {}))
        if ring_tried:
            readme += ["", "## 露出圈依序試過的來源", ""] + [f"- {s}" for s in ring_tried]
        write_if_changed(d / "README.md", "\n".join(readme) + "\n")
        out[name] = str(d)
    return out
