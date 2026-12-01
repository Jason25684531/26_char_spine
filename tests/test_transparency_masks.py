"""spec: 三種遮罩（Protected／Required Fill／Allowed Transparency）。人工替換圖把補圖外形修成正確輪廓（外側透明）不能再被判成
破洞；真正的破洞、改到原圖看得見的像素、補圖蓋到別的部件、動畫中新出現的白縫仍要失敗。"""
import cv2
import numpy as np
from PIL import Image

from character_to_spine import load_json, pipeline, quality, save_json
from character_to_spine.image_processor import prepare


def _arr(p):
    return np.array(Image.open(p))


def _ringed_part(wd):
    """動畫會露出補圖範圍的部件：(紀錄, 圖層, 圖層座標的露出圈)，取露出圈最大的。"""
    meta = load_json(wd / "metadata.json")
    e = max((e for e in meta["parts"] if e.get("exposed", {}).get("px") and (wd / "masks" / f"{e['name']}.repair.png").exists()),
            key=lambda e: e["exposed"]["px"])
    lay = _arr(wd / e["file"]).copy()
    ring = (_arr(wd / "masks" / f"{e['name']}.exposed.png") > 0)[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    return e, lay, ring & (lay[..., 3] > 0)


def _replace(wd, tmp_path, name, arr):
    png = tmp_path / f"{name}_fixed.png"
    Image.fromarray(arr).save(png)
    prepare(wd, replace={name: str(png)})
    return pipeline.expose_part(wd, [name])


def _kinds(r, name):
    return {d["kind"] for d in r["check"]["defects"] if d["part"] == name}


def _erode(mask, k):
    return cv2.erode(mask.astype(np.uint8), np.ones((k, k), np.uint8), borderValue=0).astype(bool)


def test_corrected_outline_with_transparent_outside_passes(workcopy, tmp_path):
    """美術把估出來的補圖外形往內修（外側切成透明、接到圖層外面）：那是正確輪廓，不是破洞。"""
    wd = workcopy("synth_b")
    e, lay, ring = _ringed_part(wd)
    opaque = lay[..., 3] > 0
    _, lab = cv2.connectedComponents(np.pad(~opaque, 1, constant_values=True).astype(np.uint8), connectivity=4)
    outside = (lab == lab[0, 0])[1:-1, 1:-1]  # 圖層外面（裁過露出圈的圖層裡面也有透明處，那不是外面）
    cut = ring & cv2.dilate(outside.astype(np.uint8), np.ones((13, 13), np.uint8)).astype(bool)  # 離外面 6 px 內：新外形的外側
    assert cut.sum() > quality.UNCOVERED_MAX * opaque.sum()
    lay[cut] = 0
    r = _replace(wd, tmp_path, e["name"], lay)
    assert r.get("status") != "BLOCKED" and "uncovered" not in _kinds(r, e["name"]), r
    now = next(p for p in load_json(wd / "metadata.json")["parts"] if p["name"] == e["name"])
    assert now["exposed"]["uncovered_ratio"] <= quality.UNCOVERED_MAX  # validate 的 exposure_scope 看的是這個值


def test_enclosed_hole_in_exposed_fill_still_fails(workcopy, tmp_path):
    wd = workcopy("synth_b")
    e, lay, ring = _ringed_part(wd)
    opaque = lay[..., 3] > 0
    hole = ring & _erode(opaque, 7)  # 四周至少 3 px 都是部件自己的像素：被圍住的洞
    assert hole.sum() > quality.UNCOVERED_MAX * opaque.sum()
    lay[hole] = 0
    r = _replace(wd, tmp_path, e["name"], lay)
    assert r["status"] == "BLOCKED" and "uncovered" in _kinds(r, e["name"]), r


def test_changed_visible_pixels_fail(workcopy, tmp_path):
    wd = workcopy("synth_b")
    e, lay, _ = _ringed_part(wd)
    vis = (_arr(wd / "masks" / f"{e['name']}.visible.png") > 0)[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    ys, xs = np.nonzero(vis)
    paint = vis & (np.arange(lay.shape[0])[:, None] < np.percentile(ys, 30))  # 看得見的上面三成改成綠色
    lay[paint] = (0, 255, 0, 255)
    r = _replace(wd, tmp_path, e["name"], lay)
    assert "protected" in _kinds(r, e["name"]), r["check"]["defects"]
    assert r["check"]["status"] == "FAIL"


def test_fill_painted_over_another_part_fails(workcopy, tmp_path):
    wd = workcopy("synth_b")
    meta = load_json(wd / "metadata.json")
    parts = {p["name"]: p for p in meta["parts"] if "file" in p}
    src = _arr(wd / "source_rgba.png")
    vis = {n: _arr(wd / "masks" / f"{n}.visible.png") > 0 for n in parts}

    def canvas(n):
        full = np.zeros_like(src)
        lay = _arr(wd / parts[n]["file"])
        full[parts[n]["y"]:parts[n]["y"] + lay.shape[0], parts[n]["x"]:parts[n]["x"] + lay.shape[1]] = lay
        return full
    # 前面的部件 n 往後面的鄰居 o 看得見的地方多畫一圈（原圖那裡是 o）
    n, o = max(((n, o) for n in parts for o in parts if parts[o]["z"] < parts[n]["z"]),
               key=lambda p: (cv2.dilate((canvas(p[0])[..., 3] > 0).astype(np.uint8), np.ones((21, 21), np.uint8)) > 0)[vis[p[1]]].sum())
    full = canvas(n)
    over = (cv2.dilate((full[..., 3] > 0).astype(np.uint8), np.ones((21, 21), np.uint8)) > 0) & vis[o] & (src[..., 3] == 255)
    assert over.sum() > 50
    full[over] = (255, 0, 255, 255)
    r = _replace(wd, tmp_path, n, full)
    assert "intrudes" in _kinds(r, n), r["check"]["defects"]


def test_new_seam_during_animation_still_fails_with_a_replaced_layer(workcopy, tmp_path):
    wd = workcopy("synth_b")
    _replace(wd, tmp_path, "arm_l", _arr(wd / "layers" / "arm_l.png"))  # 人工替換圖（外形不變）：允許透明的規則生效
    anims = load_json(wd / "animations.json")
    anims["happy"]["bones"]["arm_l"] = {"translate": [{"x": 0, "y": 0}, {"time": 1.0, "x": 0, "y": 5}, {"time": 2.0, "x": 0, "y": 0}]}
    save_json(wd / "animations.json", anims)
    r = quality.check(wd, motions=["happy"])
    assert r["status"] == "FAIL" and any(a["subject"] == "arm_l+body" for a in r["seams"]["found"]), r["seams"]


def test_projects_without_replaced_layers_check_the_same_as_before(built, monkeypatch):
    """沒有替換圖層的專案：新規則（允許透明、初始姿勢局部比對）不改變任何結果。"""
    def results():
        return [quality.check(built(name), parts=parts) for name in ("synth_a", "synth_b") for parts in (None, ["arm_l"])]
    now = results()
    monkeypatch.setattr(quality, "allowed_transparency", lambda wd, meta, e, alpha: np.zeros(alpha.shape, bool))
    monkeypatch.setattr(quality, "_setup_defects", lambda *a: [])
    assert results() == now
