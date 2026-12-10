"""spec: readonly-validation（唯讀品質檢查、快速與完整、缺陷位置）。"""
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from character_to_spine import cli, load_json, quality, save_json


def _tree(wd):
    return {p.relative_to(wd).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(Path(wd).rglob("*")) if p.is_file()}


def test_check_writes_nothing_and_labels_its_mode(workcopy, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    before = _tree(wd)
    full = quality.check(wd)
    assert full["mode"] == "full" and "note" not in full
    fast = quality.check(wd, parts=["arm_l"], motions=["happy"])
    assert fast["mode"] == "fast" and "交付驗收" in fast["note"] and fast["motions"] == ["happy"]
    assert "arm_l" in fast["parts"] and "body" in fast["parts"] and set(fast["parts"]) < set(full["parts"])
    for item in fast["anomalies"] + fast["defects"] + fast["seams"]["found"]:
        assert item.get("animation", item.get("anim")) in (None, "happy")
    out = tmp_path / "check.json"
    assert cli.main(["check", "-w", str(wd), "--part", "arm_l", "--motion", "happy", "--out", str(out)]) in (0, 1)
    assert load_json(out)["mode"] == "fast" and json.loads(capsys.readouterr().out)["mode"] == "fast"
    assert cli.main(["check", "-w", str(wd), "--out", str(wd / "x.json")]) == 1  # 不能寫進工作目錄
    assert _tree(wd) == before


def _edit_layer(wd, name, fn):
    p = wd / "layers" / f"{name}.png"
    arr = np.array(Image.open(p).convert("RGBA"))
    fn(arr)
    Image.fromarray(arr).save(p)
    entry = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == name)
    return entry, arr


def _clear_spot(arr, size, gap):
    """圖層裡離不透明像素至少 gap px 的透明位置（左上角）。"""
    import cv2
    k = 2 * gap + 1
    solid = cv2.dilate((arr[..., 3] > 0).astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    free = np.array([[not solid[y:y + size, x:x + size].any() for x in range(arr.shape[1] - size)]
                     for y in range(arr.shape[0] - size)])
    ys, xs = np.nonzero(free)
    assert len(ys), "圖層沒有空白處可放合成缺陷"
    return int(ys[0]), int(xs[0])


def _find_part_with_room(wd, size, gap):
    for e in load_json(wd / "metadata.json")["parts"]:
        p = wd / "layers" / f"{e['name']}.png"
        if "file" in e and p.exists():
            try:
                return e["name"], _clear_spot(np.array(Image.open(p).convert("RGBA")), size, gap)
            except AssertionError:
                continue
    raise AssertionError("沒有圖層有空白處")


def test_floating_fragment_is_reported_with_layer_position_and_size(workcopy):
    wd = workcopy("synth_a")
    name, (y, x) = _find_part_with_room(wd, 6, 2)

    def add(arr):
        arr[y:y + 6, x:x + 6] = (200, 30, 30, 255)  # 與主體不相連的小塊
    e, _ = _edit_layer(wd, name, add)
    hits = [d for d in quality.check(wd, parts=[name])["defects"] if d["kind"] == "fragment" and d["part"] == name]
    assert hits and hits[0]["px"] == 36 and hits[0]["bbox"] == [e["x"] + x, e["y"] + y, 6, 6], hits


def test_large_detached_piece_is_reported_whatever_its_size(workcopy):
    """spec（v152v2-art-layer-quality）：佔圖層一成左右的離體區塊也列進品質報告（部件、面積、位置）。"""
    wd = workcopy("synth_a")
    cut = {}

    def split(arr):
        r = int(arr.shape[0] * 0.88)
        arr[r:r + 2] = 0  # 橫切一刀：下面那一段與主體不相連
        cut.update(px=int((arr[r + 2:, :, 3] > 0).sum()), total=int((arr[..., 3] > 0).sum()))
    _edit_layer(wd, "arm_l", split)
    assert cut["px"] > quality.FRAGMENT_FRAC * cut["total"]  # 舊的碎片量測不報這麼大的
    hits = [d for d in quality.check(wd, parts=["arm_l"])["defects"] if d["kind"] == "fragment" and d["part"] == "arm_l"]
    assert [d["px"] for d in hits] == [cut["px"]], hits


def test_semi_transparent_residue_is_reported(workcopy):
    wd = workcopy("synth_a")
    name, (y, x) = _find_part_with_room(wd, 8, 6)

    def ghost(arr):
        arr[y:y + 8, x:x + 8] = (120, 120, 120, 40)  # 淡淡的殘影，離主體 6 px 以上，不是反鋸齒邊緣
    e, _ = _edit_layer(wd, name, ghost)
    hits = [d for d in quality.check(wd, parts=[name])["defects"] if d["kind"] == "residue" and d["part"] == name]
    assert hits and hits[0]["bbox"] == [e["x"] + x, e["y"] + y, 8, 8], hits


def test_background_between_connected_parts_reports_pair_animation_time_and_place(workcopy):
    wd = workcopy("synth_b")
    anims = load_json(wd / "animations.json")
    keys = [{"x": 0, "y": 0}, {"time": 1.0, "x": 0, "y": 5}, {"time": 2.0, "x": 0, "y": 0}]
    anims["happy"]["bones"]["arm_l"] = {"translate": keys}  # 左手在第 1 秒離開身體 5 px：交界裂開一條縫
    save_json(wd / "animations.json", anims)
    hit = next(a for a in quality.check(wd, motions=["happy"])["seams"]["found"] if a["subject"] == "arm_l+body")
    assert hit["anim"] == "happy" and hit["t"] == 1.0
    x, y, w, h = hit["bbox"]
    meta = load_json(wd / "metadata.json")
    bx, by, bw, bh = meta["bbox"]
    assert w > 0 and h > 0 and bx - w <= x <= bx + bw and by - h <= y <= by + bh  # 原圖座標，落在角色附近


def test_check_matches_a_whole_canvas_computation(built, monkeypatch):
    """檢查只在每個部件畫到的範圍內運算（效能）：結果要和整張畫面運算完全相同，快速與完整都一樣。"""
    def results():
        return [quality.check(built(name), parts=parts) for name in ("synth_a", "synth_b") for parts in (None, ["arm_l"], ["head"])]
    fast = results()
    slots = quality._slots

    def whole_canvas(*a, **k):
        for slot, alpha, _, mask in slots(*a, **k):
            yield slot, alpha, (slice(0, alpha.shape[0]), slice(0, alpha.shape[1])), mask
    monkeypatch.setattr(quality, "_slots", whole_canvas)
    assert results() == fast


def test_part_that_leaves_the_canvas_on_any_side_matches_the_whole_canvas(workcopy, monkeypatch):
    """審查重現：arm_l 往下移出畫面時範圍是空的，膨脹空陣列讓 OpenCV 丟 !src.empty()。四個方向都要能檢查，結果和整張畫面運算相同。"""
    from character_to_spine import save_json
    wd = workcopy("synth_a")
    far = 10 * max(load_json(wd / "metadata.json")["canvas"])
    anims = load_json(wd / "animations.json")
    slots = quality._slots

    def whole_canvas(*a, **k):
        for slot, alpha, _, mask in slots(*a, **k):
            yield slot, alpha, (slice(0, alpha.shape[0]), slice(0, alpha.shape[1])), mask
    for x, y in ((0, -far), (0, far), (-far, 0), (far, 0)):
        anims["happy"]["bones"].setdefault("arm_l", {})["translate"] = [
            {"time": 0, "x": 0, "y": 0}, {"time": 0.5, "x": x, "y": y}, {"time": 1.0, "x": 0, "y": 0}]
        save_json(wd / "animations.json", anims)
        boxed = [quality.check(wd), quality.check(wd, parts=["arm_l"])]
        monkeypatch.setattr(quality, "_slots", whole_canvas)
        assert [quality.check(wd), quality.check(wd, parts=["arm_l"])] == boxed, (x, y)
        monkeypatch.setattr(quality, "_slots", slots)


def test_refine_no_cache_neither_reads_nor_writes_the_exposure_cache(workcopy, tmp_path, monkeypatch, capsys):
    """c2s run --no-cache 的 refine 重算露出圈時仍開著快取（審查發現）：不讀也不寫 expose/cache/。"""
    import shutil
    from character_to_spine import cli, save_json
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    meta = load_json(wd / "metadata.json")
    save_json(wd / "metadata.json", {**meta, "exposure_scope": "照別的動畫裁的"})  # refine 一定會重算露出圈
    shutil.rmtree(wd / "expose" / "cache", ignore_errors=True)
    assert cli.main(["refine", "-w", str(wd), "--no-cache"]) == 0
    capsys.readouterr()
    assert load_json(wd / "metadata.json")["exposure_scope"] != "照別的動畫裁的"
    assert not (wd / "expose" / "cache").exists()


def test_refine_report_includes_the_readonly_check(workcopy):
    wd = workcopy("synth_a")
    quality.refine(wd, "happy")
    rep = load_json(wd / "quality" / "quality_report.json")
    assert rep["check"]["mode"] == "full" and "defects" in rep["check"] and rep["seams"]["threshold"] == quality.SEAM_MAX
