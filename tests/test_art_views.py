"""tasks 7.4：角色檢視圖腳本（每個部件三種背景、補圖範圍、爆炸圖、缺陷標記、合成與原圖、修復前分層；可重跑）。"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from character_to_spine import load_json

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import art_views  # noqa: E402


def _tree(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(d).rglob("*")) if p.is_file()}


def _px(path, xy):
    return tuple(int(v) for v in np.array(Image.open(path).convert("RGB"))[xy[1], xy[0]])


def _check(tmp_path, defects):
    p = tmp_path / "check.json"
    p.write_text(json.dumps({"status": "FAIL" if defects else "PASS", "mode": "full", "defects": defects}))
    return str(p)


def test_views_cover_every_part_mark_defects_and_rerun_identically(built, tmp_path):
    wd = built("synth_a")
    names = [e["name"] for e in load_json(wd / "metadata.json")["parts"]]
    check = _check(tmp_path, [{"kind": "fragment", "part": "arm_l", "px": 9, "bbox": [80, 200, 20, 20]}])
    before = _tree(wd)
    out = tmp_path / "views"
    assert art_views.main([str(wd), "--out", str(out), "--check", check]) == 0

    assert sorted(p.name for p in (out / "parts").iterdir()) == sorted(f"{n}_{bg}.png" for n in names for bg in ("white", "dark", "checker"))
    for n in names:
        assert _px(out / "parts" / f"{n}_white.png", (0, 0)) == (255, 255, 255)
        assert _px(out / "parts" / f"{n}_dark.png", (0, 0)) == (48, 48, 48)
        checker = np.array(Image.open(out / "parts" / f"{n}_checker.png").convert("L"))
        assert {204, 153} <= set(np.unique(checker[:art_views.PAD, :].ravel()).tolist())
    for f in ("fill_range.png", "exploded.png", "defects.png", "composite.png", "source.png"):
        assert (out / f).exists(), f
    assert _tree(out / "layers_before") == _tree(wd / "layers")
    views = load_json(out / "views.json")
    assert set(views["parts"]) == set(names)
    for s in views["parts"].values():
        assert s["kept_px"] + s["altered_px"] + s["repaired_px"] == s["opaque_px"] > 0
    # 缺陷框畫在 bbox 的邊上，框外的合成圖不變
    assert _px(out / "defects.png", (80, 200)) != _px(out / "composite.png", (80, 200))
    assert _px(out / "defects.png", (0, 0)) == _px(out / "composite.png", (0, 0))
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    assert np.array_equal(np.array(Image.open(out / "source.png").convert("RGBA")), src)
    exploded = Image.open(out / "exploded.png")
    assert exploded.width > src.shape[1] or exploded.height > src.shape[0]

    first = _tree(out)
    assert art_views.main([str(wd), "--out", str(out), "--check", check]) == 0
    assert _tree(out) == first  # 可重跑：同樣輸入、同樣檔案
    assert _tree(wd) == before  # 不寫入工作目錄


def test_rerun_after_repair_keeps_layers_before_and_counts_recolored_pixels(workcopy, tmp_path):
    wd = workcopy("synth_a")
    check = _check(tmp_path, [])
    assert art_views.main([str(wd), "--check", check]) == 0  # 預設輸出到 <工作目錄>/review
    layers_before = _tree(wd / "review" / "layers_before")
    base = load_json(wd / "review" / "views.json")["parts"]["arm_l"]
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == "arm_l")
    p = wd / e["file"]
    lay = np.array(Image.open(p).convert("RGBA"))
    x, y = 91 - e["x"], 230 - e["y"]  # 合成角色 arm_l 的中央（rect 72～110 × 180～280，最前面，原圖看得見）
    lay[y:y + 5, x:x + 5, :3] = 255 - lay[y:y + 5, x:x + 5, :3]
    Image.fromarray(lay).save(p)
    assert art_views.main([str(wd), "--check", check]) == 0
    after = load_json(wd / "review" / "views.json")["parts"]["arm_l"]
    assert after["altered_px"] == base["altered_px"] + 25
    assert after["kept_px"] == base["kept_px"] - 25
    assert after["repaired_px"] == base["repaired_px"]
    assert _tree(wd / "review" / "layers_before") == layers_before  # 修復前分層不被修復後的重跑蓋掉
