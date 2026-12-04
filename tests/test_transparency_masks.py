"""spec: 三種遮罩（Protected／Required Fill／Allowed Transparency）。人工替換圖把補圖外形修成正確輪廓（外側透明）不能再被判成
破洞；真正的破洞、改到原圖看得見的像素、補圖蓋到別的部件、動畫中新出現的白縫仍要失敗。"""
import cv2
import numpy as np
from PIL import Image

from character_to_spine import cli, load_json, pipeline, quality, save_json
from character_to_spine.image_processor import prepare


def _arr(p):
    return np.array(Image.open(p))


def _ringed_part(wd, name=None):
    """動畫會露出補圖範圍的部件：(紀錄, 圖層, 圖層座標的露出圈)，取露出圈最大的（或指定的）。"""
    meta = load_json(wd / "metadata.json")
    e = max((e for e in meta["parts"] if e.get("exposed", {}).get("px") and (wd / "masks" / f"{e['name']}.repair.png").exists()
             and e["name"] == (name or e["name"])), key=lambda e: e["exposed"]["px"])
    lay = _arr(wd / e["file"]).copy()
    ring = (_arr(wd / "masks" / f"{e['name']}.exposed.png") > 0)[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    return e, lay, ring & (lay[..., 3] > 0)


def _replace(wd, tmp_path, name, arr):
    png = tmp_path / f"{name}_fixed.png"
    Image.fromarray(arr).save(png)
    prepare(wd, replace={name: str(png)})
    try:
        return pipeline.expose_part(wd, [name])
    except pipeline.Blocked as e:  # 被擋下：不發布，結果放在例外裡
        return e.result


def _tree(wd):
    """工作目錄每個檔案的內容（不含被擋下時另存的候選區 candidates/ 與錯誤紀錄）。"""
    return {p.relative_to(wd).as_posix(): p.read_bytes() for p in sorted(wd.rglob("*"))
            if p.is_file() and not p.relative_to(wd).as_posix().startswith("candidates/")}


def _kinds(r, name):
    return {d["kind"] for d in r["check"]["defects"] if d["part"] == name}


def _erode(mask, k):
    return cv2.erode(mask.astype(np.uint8), np.ones((k, k), np.uint8), borderValue=0).astype(bool)


def test_corrected_outline_with_transparent_outside_passes(workcopy):
    """估出來的補圖範圍比正確外形大、蓋到原圖的背景：圖層在那裡透明是正確輪廓，不是破洞（證據：原圖那裡是背景）。"""
    wd = workcopy("synth_b")
    e, lay, _ = _ringed_part(wd)
    path = wd / "masks" / f"{e['name']}.repair.png"
    repair = _arr(path) > 0
    bg = _arr(wd / "source_rgba.png")[..., 3] <= 8
    grown = repair | (cv2.dilate(repair.astype(np.uint8), np.ones((31, 31), np.uint8)).astype(bool) & bg)
    box = np.s_[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    assert (grown & ~repair)[box].sum() > quality.UNCOVERED_MAX * (lay[..., 3] > 0).sum()
    Image.fromarray(grown.astype(np.uint8) * 255).save(path)
    r = quality.check(wd, parts=[e["name"]])
    assert not [d for d in r["defects"] if d["kind"] == "uncovered" and d["part"] == e["name"]], r["defects"]


def test_replaced_layer_with_all_hidden_fill_erased_is_blocked(workcopy, tmp_path):
    """審查重現：替換圖把被遮住的補圖全部擦掉。缺的補圖接到圖層外緣，也不能因此算成允許透明。"""
    wd = workcopy("synth_b")
    e, lay, _ = _ringed_part(wd, "arm_r")  # 審查實測：舊規則下 arm_r 擦掉 440 px（18%）仍回報 0
    vis = (_arr(wd / "masks" / f"{e['name']}.visible.png") > 0)[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    lay[~vis] = 0
    r = _replace(wd, tmp_path, e["name"], lay)
    assert r["status"] == "BLOCKED" and "uncovered" in _kinds(r, e["name"]), r


def test_hole_joined_to_the_outside_by_a_thin_channel_fails(workcopy, tmp_path):
    wd = workcopy("synth_b")
    e, lay, ring = _ringed_part(wd, "arm_r")
    opaque = lay[..., 3] > 0
    hole = ring & _erode(opaque, 5)
    assert hole.sum() > quality.UNCOVERED_MAX * opaque.sum()
    ys, xs = np.nonzero(hole)
    lay[hole] = 0
    lay[ys[0], :xs[0] + 1] = 0  # 1 px 寬的通道接到圖層左緣
    r = _replace(wd, tmp_path, e["name"], lay)
    assert r["status"] == "BLOCKED" and "uncovered" in _kinds(r, e["name"]), r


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
    e, lay, _ = _ringed_part(wd, "arm_r")  # 審查實測：舊規則下 arm_r 擦掉 440 px（18%）仍回報 0
    vis = (_arr(wd / "masks" / f"{e['name']}.visible.png") > 0)[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    ys, xs = np.nonzero(vis)
    paint = vis & (np.arange(lay.shape[0])[:, None] < np.percentile(ys, 30))  # 看得見的上面三成改成綠色
    lay[paint] = (0, 255, 0, 255)
    published = _tree(wd)
    png = tmp_path / "arm_r_fixed.png"
    Image.fromarray(lay).save(png)
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"{e['name']}={png}"]) == 1  # 被擋下：不發布
    assert _tree(wd) == published  # 已發布的檔案位元不變
    r = _replace(wd, tmp_path, e["name"], lay)
    assert r["status"] == "BLOCKED" and "protected" in _kinds(r, e["name"]), r["check"]["defects"]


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
    assert r["status"] == "BLOCKED" and "intrudes" in _kinds(r, n), r["check"]["defects"]


def test_new_seam_during_animation_still_fails_with_a_replaced_layer(workcopy, tmp_path):
    wd = workcopy("synth_b")
    _replace(wd, tmp_path, "arm_l", _arr(wd / "layers" / "arm_l.png"))  # 人工替換圖（外形不變）：允許透明的規則生效
    anims = load_json(wd / "animations.json")
    anims["happy"]["bones"]["arm_l"] = {"translate": [{"x": 0, "y": 0}, {"time": 1.0, "x": 0, "y": 5}, {"time": 2.0, "x": 0, "y": 0}]}
    save_json(wd / "animations.json", anims)
    r = quality.check(wd, motions=["happy"])
    assert r["status"] == "FAIL" and any(a["subject"] == "arm_l+body" for a in r["seams"]["found"]), r["seams"]


def test_transparency_backed_only_by_seethrough_is_not_passed(workcopy, tmp_path):
    """final-consolidation 4.5：被遮範圍裡原圖不是背景、只有 See-through 候選說「這裡透明」的地方，被擦掉後動畫會露出：
    See-through 是候選不是答案（設計 D5、D8），不得放行，回報待複核並擋下發布。"""
    wd = workcopy("synth_b")
    e, lay, ring = _ringed_part(wd, "arm_r")
    lay[ring] = 0
    png = tmp_path / "arm_r_fixed.png"
    Image.fromarray(lay).save(png)
    prepare(wd, replace={"arm_r": str(png)})
    src = _arr(wd / "source_rgba.png")
    box = np.s_[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    assert (src[box][..., 3][ring] > 8).all()  # 擦掉的地方原圖不是背景
    cand = np.zeros_like(src)
    cand[box][lay[..., 3] > 0] = (128, 128, 128, 255)  # 唯一的候選：擦掉的地方是透明
    (wd / "seethrough_candidates").mkdir(exist_ok=True)
    Image.fromarray(cand).save(wd / "seethrough_candidates" / "arm_r_seethrough_seed7.png")
    meta = load_json(wd / "metadata.json")
    meta.setdefault("seethrough", {}).setdefault("parts", {})["arm_r"] = {"attempts": [{"strategy": "seethrough", "seed": 7}]}
    save_json(wd / "metadata.json", meta)
    try:
        r = pipeline.expose_part(wd, ["arm_r"])
    except pipeline.Blocked as b:
        r = b.result
    assert r["status"] == "BLOCKED" and "review" in _kinds(r, "arm_r"), r["check"]["defects"]


def test_area_newly_exposed_by_a_bigger_motion_is_checked_again(workcopy, tmp_path):
    """final-consolidation 4.5：替換圖只補到當時的露出圈；之後動作變大（腿往下移開身體）、露出更多被遮住的地方，
    檢查要對新的動畫重新量並回報 uncovered（不沿用替換當時的結果）。"""
    wd = workcopy("synth_b")
    e, lay, ring = _ringed_part(wd, "leg_l")
    hidden = (_arr(wd / "masks" / "leg_l.repair.png") > 0)[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
    assert (hidden & ~ring).sum() > quality.UNCOVERED_MAX * (lay[..., 3] > 0).sum()  # 露出圈外還有被遮住、沒補的地方
    r = _replace(wd, tmp_path, "leg_l", lay)  # 外形不變的人工替換：補圖只有現在的露出圈
    assert "uncovered" not in _kinds(r, "leg_l"), r["check"]["defects"]
    anims = load_json(wd / "animations.json")
    anims["happy"]["bones"]["leg_l"] = {"translate": [{"x": 0, "y": 0}, {"time": 1.0, "x": 0, "y": -60}, {"time": 2.0, "x": 0, "y": 0}]}
    save_json(wd / "animations.json", anims)
    after = quality.check(wd, parts=["leg_l"], motions=["happy"])
    assert any(d["kind"] == "uncovered" and d["part"] == "leg_l" and d["animation"] == "happy" for d in after["defects"]), after["defects"]


def test_projects_without_replaced_layers_check_the_same_as_before(built, monkeypatch):
    """沒有替換圖層的專案：新規則（允許透明、初始姿勢局部比對）不改變任何結果。"""
    def results():
        return [quality.check(built(name), parts=parts) for name in ("synth_a", "synth_b") for parts in (None, ["arm_l"])]
    now = results()
    monkeypatch.setattr(quality, "allowed_transparency", lambda wd, meta, e, alpha: np.zeros(alpha.shape, bool))
    monkeypatch.setattr(quality, "_setup_defects", lambda *a: [])
    assert results() == now
