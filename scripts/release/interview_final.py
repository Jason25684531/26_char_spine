"""面試成果資料夾（不壓縮）：

    python scripts/release/interview_final.py --characters output/v1.5.2/characters --originals "Ref_pic/面試作業" \\
        --docs docs/v1.5.2 --out output/v1.5.2/Interview-Final [--viewer docs/acceptance/v1.5.2/viewer]

面試角色 = <characters>/Interview/ 底下的資料夾（名稱從資料夾讀）。輸出：Presentation、Original、Character-Layers、
Layer-Reconstruction、Rig-and-Mesh、Animation-Previews（preview/ 與 viewer/）、Spine-Assets、README.md、SHA256SUMS.txt。
動畫檔逐檔檢查（可解碼、多影格、影格之間有變化），不合格的只列在 README。目的地已存在就停。
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assemble_v151 as v151  # noqa: E402

PRESENTATION = ("Interview-Presentation.pptx", "Interview-Presentation.pdf")
IMG = (".png", ".jpg", ".jpeg", ".webp")
RIG_IMG = ("mesh_compare",)  # review/ 裡檔名以此開頭的圖放 Rig-and-Mesh


def anim_problem(path):
    """動畫檔不合格的原因；空字串＝合格。GIF 用 Pillow，MP4 等影片用 cv2（沒有 cv2 就照實說無法檢查）。"""
    path = Path(path)
    frames = []
    try:
        if path.suffix.lower() == ".gif":
            with Image.open(path) as im:
                if im.format != "GIF":
                    return f"實際格式 {im.format} 與副檔名不符"
                for i in range(getattr(im, "n_frames", 1)):
                    im.seek(i)
                    frames.append(np.asarray(im.convert("RGBA")))
        else:
            import cv2
            cap = cv2.VideoCapture(str(path))
            while len(frames) < 600:
                ok, f = cap.read()
                if not ok:
                    break
                frames.append(f)
            cap.release()
    except Exception as e:  # noqa: BLE001  原因照實寫進報告
        return f"無法解碼（{type(e).__name__}）"  # 例外訊息常帶本機絕對路徑，不寫進交付
    if not frames:
        return "無法解碼：沒有影格"
    if len(frames) < 2:
        return "只有 1 個影格"
    if all(np.array_equal(frames[0], f) for f in frames[1:]):
        return "影格之間沒有變化"
    return ""


def _files(folder, suffixes):
    return sorted(p for p in Path(folder).glob("*") if p.is_file() and p.suffix.lower() in suffixes) if Path(folder).is_dir() else []


def build(characters, originals, docs, out, viewer=None):
    """回傳 {角色: {缺: [...], 不合格: [...]}, "_presentation_missing": [...]}。"""
    if out.exists():
        raise SystemExit(f"{out.name} 已存在：不覆蓋既有交付")
    wds = sorted(p for p in (Path(characters) / "Interview").glob("*") if p.is_dir())
    if not wds:
        raise SystemExit("找不到面試角色：<characters>/Interview/ 底下沒有資料夾")
    report = {}
    v151.missing.clear()
    slides_missing = [n for n in PRESENTATION if not v151.put(Path(docs) / n, out / "Presentation" / n)]
    for wd in wds:
        n = wd.name
        lack, bad = [], []
        orig = next((p for p in _files(originals, IMG) if p.stem == n), None)
        if orig:
            v151.put(orig, out / "Original" / f"{n}{orig.suffix}")
        else:
            lack.append("原圖")
        layers = _files(wd / "layers", (".png",))
        for p in layers:
            v151.put(p, out / "Character-Layers" / n / p.name)
        rev = wd / "review"
        recon = [p for p in sorted(rev.rglob("*")) if p.is_file() and p.suffix.lower() in IMG and not p.name.startswith(RIG_IMG)] if rev.is_dir() else []
        for p in recon:
            v151.put(p, out / "Layer-Reconstruction" / n / p.relative_to(rev))
        rig = [wd / f for f in ("rig.json", "animations.json") if (wd / f).is_file()]
        rig += [p for p in sorted(rev.glob("*")) if p.name.startswith(RIG_IMG)] if rev.is_dir() else []
        for p in rig:
            v151.put(p, out / "Rig-and-Mesh" / n / p.name)
        spine = wd / "spine"
        sp = [p for p in sorted(spine.glob("*")) if p.is_file() and p.name != "viewer_state.json" and p.suffix.lower() in (".json", ".atlas", ".png")]
        sp += [p for p in sorted((spine / "images").rglob("*")) if p.is_file()] if (spine / "images").is_dir() else []
        for p in sp:
            v151.put(p, out / "Spine-Assets" / n / p.relative_to(spine))
        ok = 0
        for sub, src in (("", wd / "preview"), ("viewer", Path(viewer) / n if viewer else None)):
            anims = _files(src, (".gif", ".mp4")) if src else []
            anims += [p for d in sorted(src.glob("*")) if d.is_dir() for p in _files(d, (".gif", ".mp4"))] if src and sub else []
            for p in anims:
                if why := anim_problem(p):
                    bad.append(f"{sub or 'preview'}/{p.name}：{why}")
                    continue
                ok += 1
                v151.put(p, out / "Animation-Previews" / n / sub / (p.relative_to(src) if sub else p.name))
        for label, got in (("分層圖", layers), ("修復前後／爆炸圖等", recon), ("rig／animations", rig), ("Spine 資產", sp), ("合格的動畫預覽", ok)):
            if not got:
                lack.append(label)
        report[n] = {"缺": lack, "不合格": bad}
    (out / "README.md").write_text(v151.clean(_readme(report, slides_missing)), encoding="utf-8")
    v151.write_sums(out)
    return report | {"_presentation_missing": slides_missing}


def _readme(report, slides_missing):
    L = ["# Character-to-Spine v1.5.2 面試成果", "",
         "動畫預覽（`Animation-Previews/<角色>/`）是 Python 模擬預覽，不是 Spine 的算圖；`viewer/` 子資料夾（若有）才是官方 Skeleton Viewer 的擷取。", "",
         "## 簡報", "", "缺少：" + "、".join(slides_missing) if slides_missing else "`Presentation/` 內有簡報 pptx 與 pdf。", "", "## 角色", ""]
    for n, r in report.items():
        L += [f"### {n}", "", "- 缺少：" + ("、".join(r["缺"]) or "無")]
        L += [f"- 動畫檢查不合格（未放入）：{w}" for w in r["不合格"]]
        L += [""]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--characters", required=True)
    ap.add_argument("--originals", required=True)
    ap.add_argument("--docs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--viewer", help="官方 Viewer 擷取資料夾（<角色>/ 底下的 GIF／MP4，含一層動畫子資料夾）")
    a = ap.parse_args()
    r = build(Path(a.characters), Path(a.originals), Path(a.docs), Path(a.out), a.viewer)
    for k, v in r.items():
        print(k, v)


if __name__ == "__main__":
    main()
