"""High Quality 拆補圖（design D8，tasks 6.2～6.7）。Ground Truth 由測試自己畫：每個像素屬於哪個部件寫死在這裡。"""
import hashlib
import json
import socket

import numpy as np
import pytest
from PIL import Image

from character_to_spine import gen_repair, hq

TAN, SKIN, STRING, RED, DARK, BLUE = (205, 160, 100), (240, 190, 160), (90, 60, 40), (200, 30, 40), (120, 10, 20), (40, 80, 220)


def _stripes(h, w, a, b):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = a
    img[::4] = b
    img[1::4] = b
    return img


def _png(path, arr):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr).save(path)


def make_wd(tmp_path, back_candidates=(), consent=None, fronts=((30, 60, 40, 86),), back_before=None, extra=None,
            back_status="ok", back_role="prop"):
    """96×96：back（z1，紅與深紅條紋，完整是 x10..70、y10..86 的長方形）被 front（z2，藍色，預設 x40..86、y30..60）擋住一塊。
    back_candidates：[(檔名後綴, RGBA)] 放進 seethrough_candidates/。fronts：front 的長方形 (y0, y1, x0, x1)。
    back_before：back 重建前已發布的圖層（畫布座標 RGBA），預設只有可見像素。
    extra：(名稱, z, 可見遮罩, 顏色, 狀態, 圖層) 再加一個部件；圖層是畫布座標 RGBA，None 時只有可見像素。"""
    wd = tmp_path / "wd"
    rgba = np.zeros((96, 96, 4), np.uint8)
    full_back = np.zeros((96, 96), bool)
    full_back[10:86, 10:70] = True
    front = np.zeros((96, 96), bool)
    for y0, y1, x0, x1 in fronts:
        front[y0:y1, x0:x1] = True
    rgba[full_back, :3] = _stripes(96, 96, RED, DARK)[full_back]
    rgba[front, :3] = BLUE
    rgba[full_back | front, 3] = 255
    specs = [("back", 1, full_back & ~front, full_back, back_status, back_before), ("front", 2, front, front, "ok", None)]
    roles = {"back": back_role}
    if extra:
        name, z, v, colour, status, lay = extra
        rgba[v, :3], rgba[v, 3] = colour, 255
        specs.append((name, z, v, v, status, lay))
    _png(wd / "source_rgba.png", rgba)
    for n, _, v, am, _, _ in specs:
        _png(wd / "masks" / f"{n}.visible.png", (v * 255).astype(np.uint8))
        _png(wd / "masks" / f"{n}.amodal.png", (am * 255).astype(np.uint8))
        _png(wd / "masks" / f"{n}.repair.png", ((am & ~v) * 255).astype(np.uint8))
    _png(wd / "masks" / "unknown.png", np.zeros((96, 96), np.uint8))
    parts = []
    for n, z, v, _, status, lay in specs:
        if lay is None:
            lay = np.zeros_like(rgba)
            lay[v] = rgba[v]
        ys, xs = np.nonzero(lay[..., 3])
        x, y, w, h = int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
        _png(wd / "layers" / f"{n}.png", lay[y:y + h, x:x + w])
        parts.append({"name": n, "z": z, "x": x, "y": y, "w": w, "h": h, "file": f"layers/{n}.png", "status": status,
                      "role": roles.get(n)})
    for suffix, c in back_candidates:
        _png(wd / "seethrough_candidates" / f"back_{suffix}.png", c)
    (wd / "parts.json").write_text(json.dumps({"parts": [{"name": p["name"], "z": p["z"]} for p in parts]}), encoding="utf-8")
    (wd / "metadata.json").write_text(json.dumps({"canvas": [96, 96], "preset": "humanoid-chibi", "absent": [], "unassigned_ratio": 0.0,
                                                  "parts": parts}), encoding="utf-8")
    if consent:
        (wd / "overrides").mkdir()
        (wd / "overrides" / "provenance.json").write_text(json.dumps({"parts": {}, "cloud_consent": consent}), encoding="utf-8")
    return wd, rgba, full_back, front


FULL_BACK = np.zeros((96, 96), bool)
FULL_BACK[10:86, 10:70] = True
FRONT = np.zeros((96, 96), bool)
FRONT[30:60, 40:86] = True


def _clean_back():
    c = np.zeros((96, 96, 4), np.uint8)
    c[FULL_BACK, :3] = _stripes(96, 96, RED, DARK)[FULL_BACK]
    c[FULL_BACK, 3] = 255
    return c


def _dirty_back():
    c = _clean_back()
    c[FULL_BACK & FRONT, :3] = BLUE  # 把遮擋物抄進被遮區
    return c


@pytest.fixture
def no_migan(monkeypatch):
    """只留 See-through 與匯入兩個來源，結果由測試準備的候選決定。"""
    def unavailable(*a):
        raise hq.Unavailable("測試：關掉本機補圖")
    monkeypatch.setattr(hq, "_migan", unavailable)
    monkeypatch.setattr(hq, "_texture", unavailable)


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_strings_over_the_arm_belong_to_the_guitar():
    """6.2：歸屬圖把琴弦判給手臂（手臂在前），See-through 的吉他圖層畫了琴弦、手臂圖層沒有，而且琴弦不是手臂的材質：改歸吉他。"""
    rgba = np.zeros((60, 60, 4), np.uint8)
    guitar = np.zeros((60, 60), bool)
    guitar[5:55, 5:55] = True
    arm = np.zeros((60, 60), bool)
    arm[20:40, 10:50] = True
    strings = np.zeros((60, 60), bool)
    strings[[10, 14, 25, 29, 45, 49], 5:55] = True  # 琴弦橫過整把吉他，包括手臂所在的位置
    rgba[guitar, :3] = TAN
    rgba[arm, :3] = SKIN
    rgba[strings, :3] = STRING
    rgba[guitar, 3] = 255
    vis = {"guitar": guitar & ~arm, "arm": arm.copy()}
    g_cand = np.zeros_like(rgba)
    g_cand[guitar, :3] = TAN
    g_cand[strings, :3] = STRING
    g_cand[guitar, 3] = 255
    a_cand = np.zeros_like(rgba)
    a_cand[arm, :3] = SKIN
    a_cand[arm, 3] = 255
    st = {"guitar": [("seethrough", "7", g_cand)], "arm": [("seethrough", "7", a_cand)]}
    new, moves, _ = hq.refine_owner(rgba, vis, {"guitar": 1, "arm": 2}, st)
    on_arm = strings & arm
    assert new["guitar"][on_arm].all() and not new["arm"][on_arm].any()
    assert new["arm"][arm & ~strings].all()  # 手臂本身不動
    assert any(m["part"] == "arm" and m["to"] == "guitar" and m["px"] == int(on_arm.sum()) for m in moves)


def test_occluded_part_gets_its_full_contour_and_unknown_is_not_transparent():
    """6.3：被擋住的部分在完整輪廓內是必要補圖；沒有輪廓證據的被遮區是推測性補圖，不是合法透明；原圖的空隙才是合法透明。"""
    fg = np.zeros((40, 40), bool)
    fg[5:35, 5:35] = True
    fg[15:20, 5:9] = False  # 原圖本來就透出背景的缺口
    vis = fg.copy()
    vis[10:30, 20:35] = False
    zown = np.where(fg & ~vis, 5, np.where(vis, 1, -10 ** 9))
    amodal = fg | np.pad(np.ones((30, 30), bool), 5)  # 完整輪廓
    r = hq.regions(fg, vis, amodal & fg, np.zeros_like(fg), np.zeros_like(fg), zown, 1)
    assert r["required"].sum() == (fg & ~vis).sum() and not r["speculative"].any()
    unknown_case = hq.regions(fg, vis, None, fg & ~vis, np.zeros_like(fg), zown, 1)
    assert unknown_case["speculative"].sum() == (fg & ~vis).sum()
    assert not (unknown_case["legal_transparent"] & (fg & ~vis)).any()
    assert r["legal_transparent"][15:20, 5:9].any()


def test_contaminated_first_candidate_falls_through_to_the_next(tmp_path, no_migan):
    """6.4：第一個 See-through 候選把遮擋物（藍）抄進被遮區，被拒絕並留下原因；第二個乾淨的被採用。"""
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", _dirty_back()), ("seethrough_seed2", _clean_back())])
    r = hq.reconstruct(wd)
    back = r["parts"]["back"]
    assert back["adopted"]["candidate"] == "seethrough seed 2"
    first = back["attempts"][0]
    assert first["result"] == "reject" and any(d["kind"] == "foreign" and d["from"] == "front" for d in first["defects"])
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    e = next(e for e in meta["parts"] if e["name"] == "back")
    layer = np.array(Image.open(wd / e["file"]))
    hidden = (full_back & front)[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]]
    assert (layer[hidden, 3] == 255).all() and not (np.abs(layer[hidden, :3].astype(int) - BLUE).sum(-1) < 30).any()


def test_all_candidates_failing_leaves_layer_unchanged_and_lists_manual(tmp_path, no_migan):
    """6.4／6.5：全部候選都不通過（含無法對位的匯入圖）：狀態未通過、列入人工補畫，已發布的圖層位元不變。"""
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", _dirty_back())])
    noise = np.random.default_rng(0).integers(0, 255, (50, 70, 4), dtype=np.uint8)
    _png(wd / "hq" / "import" / "back.png", noise)
    before = _sha(wd / "layers" / "back.png")
    r = hq.reconstruct(wd)
    assert r["parts"]["back"]["status"] == "failed" and "back" in r["manual"]
    assert _sha(wd / "layers" / "back.png") == before
    sources = {a["source"]: a for a in r["parts"]["back"]["attempts"]}
    assert sources["imported"]["result"] == "reject"
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    assert next(e for e in meta["parts"] if e["name"] == "back")["status"] == "needs_manual"
    assert "back" in json.loads((wd / "missing_parts.json").read_text(encoding="utf-8"))["needs_manual"][0]["name"]


def test_imported_candidate_with_other_size_and_offset_is_aligned(tmp_path, no_migan):
    """6.5：外部候選（人工提供）尺寸與位置都不同：自動對位後採用，來源記為人工提供。"""
    wd, rgba, full_back, front = make_wd(tmp_path)
    crop = _clean_back()[4:92, 6:76]  # 位移
    big = np.array(Image.fromarray(crop).resize((crop.shape[1] * 5 // 4, crop.shape[0] * 5 // 4), Image.NEAREST))  # 放大 1.25 倍
    _png(wd / "hq" / "import" / "back_painted.png", big)
    r = hq.reconstruct(wd)
    back = r["parts"]["back"]
    assert back["adopted"]["source"] == "imported" and "人工提供" in back["adopted"]["candidate"]
    assert back["status"] in ("pass", "review")


def test_no_consent_means_blocked_and_no_network(tmp_path, no_migan, monkeypatch):
    """6.6：沒有同意紀錄：不做任何對外連線，雲端來源記 BLOCKED；既有同意不涵蓋的用途或 Provider 也是 BLOCKED。"""
    def refuse(*a, **k):
        raise AssertionError("High 模式不得對外連線")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", np.zeros((96, 96, 4), np.uint8))])
    assert hq.reconstruct(wd)["cloud"]["status"] == "BLOCKED"
    granted = {"granted": True, "scope": gen_repair.IMAGE_GEN_TOOL}
    assert hq.cloud_gate({"cloud_consent": granted}, purpose="visual_review")["status"] == "BLOCKED"
    assert hq.cloud_gate({"cloud_consent": granted}, provider="other-cloud")["status"] == "BLOCKED"
    assert hq.cloud_gate({"cloud_consent": granted})["status"] == "available_via_agent"
    assert not list((tmp_path / "wd").glob("overrides/provenance.json"))  # 沒有替任何專案新增同意紀錄


def test_every_repaired_part_has_range_source_candidate_and_a_coverage_map(tmp_path, no_migan):
    """6.7：有補圖的部件都有範圍、來源、候選編號；輸出一張補圖範圍圖與編輯安全範圍。"""
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", _clean_back())])
    r = hq.reconstruct(wd)
    rec = r["parts"]["back"]["repaired"]
    assert rec["px"] == int((full_back & front).sum()) and rec["bbox"] and rec["source"] == "seethrough" and rec["candidate"]
    assert (wd / "hq" / "coverage.png").exists() and (wd / "masks" / "back.outline.png").exists()
    assert json.loads((wd / "hq" / "report.json").read_text(encoding="utf-8"))["quality"] == "high"


def test_flat_colour_fill_is_rejected_when_the_part_is_textured(tmp_path, no_migan):
    """平塗色塊：條紋部件的被遮區補成單色（Telea 邊緣延伸的樣子）不採用，換下一個候選。"""
    flat = _clean_back()
    flat[FULL_BACK & FRONT, :3] = RED
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", flat), ("seethrough_seed2", _clean_back())])
    r = hq.reconstruct(wd)
    first = r["parts"]["back"]["attempts"][0]
    assert first["result"] == "reject" and [d["kind"] for d in first["defects"]] == ["flat"]
    assert r["parts"]["back"]["adopted"]["candidate"] == "seethrough seed 2"


def test_own_texture_fills_the_hidden_area_without_occluder_colours(tmp_path, monkeypatch):
    """沒有 See-through 候選、MI-GAN 不可用：由部件自己看得見的紋理補滿被遮區，裡面沒有遮擋物的藍色。"""
    def unavailable(*a):
        raise hq.Unavailable("測試：沒有 MI-GAN")
    monkeypatch.setattr(hq, "_migan", unavailable)
    wd, rgba, full_back, front = make_wd(tmp_path)
    r = hq.reconstruct(wd)
    assert r["parts"]["back"]["adopted"]["source"] == "texture"
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    e = next(e for e in meta["parts"] if e["name"] == "back")
    layer = np.array(Image.open(wd / e["file"]))
    hidden = (full_back & front)[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]]
    assert (layer[hidden, 3] == 255).all() and not (np.abs(layer[hidden, :3].astype(int) - BLUE).sum(-1) < 60).any()


def _canvas(wd, name):
    """已發布的圖層放回畫布座標。"""
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    e = next(e for e in meta["parts"] if e["name"] == name)
    out = np.zeros((96, 96, 4), np.uint8)
    out[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]] = np.array(Image.open(wd / e["file"]).convert("RGBA"))
    return out


def _is_blue(px):
    return (np.abs(px[..., :3].astype(int) - BLUE).sum(-1) < 30).any()


TWO_FRONTS = ((20, 40, 50, 86), (55, 75, 50, 86))
GAP1 = np.zeros((96, 96), bool)
GAP1[20:40, 50:70] = True
GAP2 = np.zeros((96, 96), bool)
GAP2[55:75, 50:70] = True


def test_empty_owner_does_not_stop_reconstruction_and_is_listed_unknown(tmp_path, no_migan):
    """2.1：歸屬同時有空值（原圖背景、沒有部件認領的前景）與部件名稱時，High 重建跑完；沒人認領的前景列為未知，部件不以通過發布。"""
    low = np.zeros((96, 96), bool)
    low[86:94, 10:40] = True
    old = _clean_back()
    old[84:92, 10:40] = old[80, 10:40]   # 已發布的人工修補圖越過輪廓：蓋到 low 的可見區
    old[70:80, 72:80] = (*RED, 255)      # 原圖背景
    old[88:94, 60:70] = (*RED, 255)      # 沒有部件認領的前景
    wd, rgba, *_ = make_wd(tmp_path, back_status="replaced", back_before=old,
                           extra=("low", 0, low, (30, 160, 60), "ok", None))
    rgba[88:94, 60:70] = (128, 128, 128, 255)
    _png(wd / "source_rgba.png", rgba)
    r = hq.reconstruct(wd)
    back = r["parts"]["back"]
    assert any(d["kind"] == "unknown" and d["px"] == 60 for d in back["audit"])
    assert back["status"] != "pass"


def test_two_gaps_take_different_candidates_and_visible_pixels_stay(tmp_path, no_migan):
    """4.1：同一部件的兩個缺口各自只有不同的候選通過：各取其一，紀錄列出每個區域的來源；原圖可見像素逐像素不變。"""
    c1, c2 = _clean_back(), _clean_back()
    c1[GAP2, :3] = BLUE  # 第一個候選在第二個缺口抄了遮擋物
    c2[GAP1, :3] = BLUE
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", c1), ("seethrough_seed2", c2)], fronts=TWO_FRONTS)
    r = hq.reconstruct(wd)
    gaps = {tuple(g["bbox"]): g for g in r["parts"]["back"]["gaps"]}
    assert gaps[(50, 20, 20, 20)]["candidate"] == "seethrough seed 1"
    assert gaps[(50, 55, 20, 20)]["candidate"] == "seethrough seed 2"
    layer = _canvas(wd, "back")
    assert (layer[GAP1 | GAP2, 3] == 255).all() and not _is_blue(layer[GAP1 | GAP2])
    vis = full_back & ~front
    assert (layer[vis] == rgba[vis]).all()


def test_a_gap_where_every_candidate_fails_keeps_its_before_content_and_others_are_kept(tmp_path, no_migan):
    """4.1：某個缺口所有候選都不通過：那一區維持重建前（這裡是透明）並列入人工補畫，另一個缺口照樣採用通過的候選。"""
    c1 = _clean_back()
    c1[GAP2, :3] = BLUE
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", c1)], fronts=TWO_FRONTS)
    r = hq.reconstruct(wd)
    gaps = {tuple(g["bbox"]): g for g in r["parts"]["back"]["gaps"]}
    assert gaps[(50, 20, 20, 20)]["candidate"] == "seethrough seed 1"
    assert gaps[(50, 55, 20, 20)]["result"] == "failed" and "back" in r["manual"]
    layer = _canvas(wd, "back")
    assert (layer[GAP1, 3] == 255).all() and not _is_blue(layer[GAP1])
    assert (layer[GAP2, 3] == 0).all()


def test_candidate_no_better_than_before_keeps_the_before_content(tmp_path, no_migan):
    """4.1：缺口重建前已有乾淨的內容，候選雖過了門檻卻帶一小塊遮擋物的藍（比重建前差）：維持重建前，逐像素相同。"""
    before = _clean_back()
    cand = _clean_back()
    cand[FULL_BACK & FRONT, :3] = np.roll(before, 1, axis=0)[FULL_BACK & FRONT, :3]
    cand[44:48, 50:55, :3] = BLUE  # 20 px，低於單塊污染門檻
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", cand)], back_before=before)
    r = hq.reconstruct(wd)
    assert [g["source"] for g in r["parts"]["back"]["gaps"]] == ["before"]
    layer = _canvas(wd, "back")
    hidden = full_back & front
    assert (layer[hidden] == before[hidden]).all()


def test_moved_pixels_republish_parts_without_an_adopted_gap(tmp_path, no_migan):
    """歸屬精修把 front 裡一小塊 back 材質的碎塊移給 back，兩個部件都沒有缺口採用候選：重建照樣跑完，
    碎塊從 front 的圖層移到 back 的圖層（與原圖相同），back 失敗的缺口維持重建前並列入人工補畫。"""
    wd, rgba, full_back, front = make_wd(tmp_path)
    blob = np.zeros((96, 96), bool)
    blob[70:73, 20:25] = True  # 15 px，在 back 裡、卻被判給 front
    _png(wd / "masks" / "front.visible.png", ((front | blob) * 255).astype(np.uint8))
    _png(wd / "masks" / "back.visible.png", ((full_back & ~front & ~blob) * 255).astype(np.uint8))
    r = hq.reconstruct(wd)
    assert any(m["part"] == "front" and m["to"] == "back" for m in r["ownership_moves"])
    assert not _canvas(wd, "front")[blob, 3].any()
    assert (_canvas(wd, "back")[blob] == rgba[blob]).all()
    assert "back" in r["manual"]


def test_gap_not_touching_the_part_is_not_filled(tmp_path, no_migan):
    """完整輪廓裡有一塊被擋住、卻和部件看得見的像素不相連的缺口：補上會變成漂浮碎塊（c2s check 的 fragment），比重建前差。
    那一塊維持重建前（這裡是透明）並記為 detached；相連的缺口照常採用通過的候選。"""
    island = np.zeros((96, 96), bool)
    island[88:94, 76:92] = True
    cand = _clean_back()
    cand[island, :3], cand[island, 3] = _stripes(96, 96, RED, DARK)[island], 255
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", cand)], fronts=((30, 60, 40, 86), (86, 96, 72, 96)))
    _png(wd / "masks" / "back.amodal.png", ((full_back | island) * 255).astype(np.uint8))
    r = hq.reconstruct(wd)
    gaps = {g["result"]: g for g in r["parts"]["back"]["gaps"]}
    assert set(gaps) == {"adopted", "detached"} and gaps["detached"]["bbox"] == [76, 88, 16, 6]
    layer = _canvas(wd, "back")
    assert not layer[island, 3].any() and (layer[full_back & front, 3] == 255).all()


def test_gap_touching_only_a_speck_of_the_part_is_not_filled(tmp_path, no_migan):
    """缺口只碰到部件看得見的一小點（4 px 的碎屑），沒碰到主體：補上仍是漂浮碎塊，記為 detached、維持重建前。"""
    island = np.zeros((96, 96), bool)
    island[89:94, 78:92] = True
    speck = np.zeros((96, 96), bool)
    speck[90:92, 76:78] = True
    cand = _clean_back()
    cand[island, :3], cand[island, 3] = RED, 255
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", cand)], fronts=((30, 60, 40, 86), (88, 96, 78, 96)))
    rgba[speck, :3], rgba[speck, 3] = RED, 255
    _png(wd / "source_rgba.png", rgba)
    _png(wd / "masks" / "back.visible.png", ((full_back & ~front | speck) * 255).astype(np.uint8))
    _png(wd / "masks" / "back.amodal.png", ((full_back | island | speck) * 255).astype(np.uint8))
    r = hq.reconstruct(wd)
    gaps = {tuple(g["bbox"]): g["result"] for g in r["parts"]["back"]["gaps"]}
    assert gaps[(78, 89, 14, 5)] == "detached"
    assert not _canvas(wd, "back")[island, 3].any()


@pytest.mark.parametrize("role, adopted", [("head", False), ("body", False), ("hair", True), ("prop", True)])
def test_texture_synthesis_is_not_used_for_head_or_body_roles(tmp_path, monkeypatch, role, adopted):
    """部件角色（parts／rig 模板的 role）是 head 或 body 時，缺口不用自身紋理合成（上一輪兩位審查者判定：head／body 用紋理合成的
    8 個部件全數變差）；只有紋理合成可用時維持重建前並列入人工補畫。其他角色照常採用。"""
    def unavailable(*a):
        raise hq.Unavailable("測試：沒有 MI-GAN")
    monkeypatch.setattr(hq, "_migan", unavailable)
    wd, rgba, full_back, front = make_wd(tmp_path)
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    next(e for e in meta["parts"] if e["name"] == "back")["role"] = role
    (wd / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    r = hq.reconstruct(wd)
    back = r["parts"]["back"]
    if adopted:
        assert back["adopted"]["source"] == "texture"
    else:
        assert [g["result"] for g in back["gaps"]] == ["failed"] and "back" in r["manual"] and back["repaired"]["bbox"]
        assert not _canvas(wd, "back")[full_back & front, 3].any()  # 維持重建前（透明）


def test_moved_pixels_that_would_float_in_the_receiver_stay_with_their_owner(tmp_path, no_migan, monkeypatch):
    """歸屬精修把零星像素搬給別的部件、在那裡和主體不相連（碎點）：搬移撤回，像素留在原本的部件，兩邊都不多出碎點。"""
    wd, rgba, full_back, front = make_wd(tmp_path)
    speck = np.zeros((96, 96), bool)
    speck[75:77, 20] = True  # back 裡的 2 px，離 front 很遠
    real = hq.refine_owner

    def refine(rgba_, vis, z, st):
        new, moves, review = real(rgba_, vis, z, st)
        new["back"] = new["back"] & ~speck
        new["front"] = new["front"] | speck
        return new, moves + [{"part": "back", "to": "front", "basis": ["test"], "px": 2, "bbox": [20, 75, 1, 2]}], review
    monkeypatch.setattr(hq, "refine_owner", refine)
    r = hq.reconstruct(wd)
    assert not _canvas(wd, "front")[speck, 3].any()
    assert (_canvas(wd, "back")[speck] == rgba[speck]).all()
    assert r["reverted_moves"] == {"front": 2}


@pytest.mark.parametrize("role, adopted", [("arm", False), ("skirt", False), ("head", False), ("prop", True), ("hair", True)])
def test_generative_candidates_only_for_props_and_back_layers(tmp_path, no_migan, role, adopted):
    """生成式候選（See-through、MI-GAN、紋理合成）只用在剛體道具（prop）與身體／頭後方的背層（hair，z 在 head／body 之下）。
    其他角色即使有乾淨的候選，缺口也維持重建前並列入人工補畫（v1.5.2 先導目視：arm_r 補圖變差）。"""
    wd, rgba, full_back, front = make_wd(tmp_path, [("seethrough_seed1", _clean_back())], back_role=role)
    r = hq.reconstruct(wd)
    back = r["parts"]["back"]
    if adopted:
        assert back["adopted"]["source"] == "seethrough"
    else:
        assert [g["result"] for g in back["gaps"]] == ["failed"] and "back" in r["manual"] and back["repaired"]["bbox"]
        assert not _canvas(wd, "back")[full_back & front, 3].any()
    assert back["generative"]["allowed"] is adopted


def test_parts_outside_the_allow_list_do_not_receive_moved_pixels(tmp_path, no_migan, monkeypatch):
    """歸屬精修不得把像素搬進非允許清單角色的部件（front 是 accessory）：搬移撤回，像素留在原本的部件。"""
    wd, rgba, full_back, front = make_wd(tmp_path)
    edge = np.zeros((96, 96), bool)
    edge[30:60, 38:40] = True  # back 緊貼 front 的兩欄，搬過去會和 front 相連
    real = hq.refine_owner

    def refine(rgba_, vis, z, st):
        new, moves, review = real(rgba_, vis, z, st)
        new["back"], new["front"] = new["back"] & ~edge, new["front"] | edge
        return new, moves + [{"part": "back", "to": "front", "basis": ["test"], "px": 60, "bbox": [38, 30, 2, 30]}], review
    monkeypatch.setattr(hq, "refine_owner", refine)
    r = hq.reconstruct(wd)
    assert r["reverted_moves"]["front"] == 60
    assert not _canvas(wd, "front")[edge, 3].any() and (_canvas(wd, "back")[edge] == rgba[edge]).all()


def test_speck_left_behind_by_a_move_takes_the_move_back(tmp_path, no_migan, monkeypatch):
    """搬出後在原部件留下 1～2 px 的殘點：撤回那次搬移（殘點旁被搬走的像素回到原部件），不留碎點。"""
    wd, rgba, full_back, front = make_wd(tmp_path, back_role="hair")
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    next(e for e in meta["parts"] if e["name"] == "front")["role"] = "prop"  # 允許接收搬入
    (wd / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    taken = np.zeros((96, 96), bool)
    taken[40:46, 30:40] = True  # 緊貼 front：搬過去和 front 相連
    taken[42, 34] = False  # 被搬走的一圈中間留下 1 px
    real = hq.refine_owner

    def refine(rgba_, vis, z, st):
        new, moves, review = real(rgba_, vis, z, st)
        new["back"], new["front"] = new["back"] & ~taken, new["front"] | taken
        return new, moves + [{"part": "back", "to": "front", "basis": ["test"], "px": int(taken.sum()), "bbox": [30, 40, 10, 6]}], review
    monkeypatch.setattr(hq, "refine_owner", refine)
    hq.reconstruct(wd)
    assert (_canvas(wd, "back")[40:46, 30:40] == rgba[40:46, 30:40]).all()


def test_part_whose_moves_were_all_taken_back_is_not_rewritten(tmp_path, no_migan, monkeypatch):
    """搬移全部撤回、歸屬沒有淨變動的部件，已發布的圖層不得重寫：人工在可見範圍內擦掉的像素不能被原圖蓋回來
    （v1.5.2 審查：兩個角色的右手臂因此多出花環碎片）。"""
    wd, rgba, full_back, front = make_wd(tmp_path)
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    f = wd / next(e for e in meta["parts"] if e["name"] == "front")["file"]
    lay = np.array(Image.open(f).convert("RGBA"))
    lay[:3, :3] = 0  # 人工擦掉一角
    Image.fromarray(lay).save(f)
    published = f.read_bytes()
    edge = np.zeros((96, 96), bool)
    edge[30:60, 38:40] = True
    real = hq.refine_owner

    def refine(rgba_, vis, z, st):
        new, moves, review = real(rgba_, vis, z, st)
        new["back"], new["front"] = new["back"] & ~edge, new["front"] | edge
        return new, moves + [{"part": "back", "to": "front", "basis": ["test"], "px": 60, "bbox": [38, 30, 2, 30]}], review
    monkeypatch.setattr(hq, "refine_owner", refine)
    r = hq.reconstruct(wd)
    assert r["reverted_moves"]["front"] == 60
    assert f.read_bytes() == published


def _set(wd, name, **fields):
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    next(e for e in meta["parts"] if e["name"] == name).update(fields)
    (wd / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")


def _entry(wd, name):
    return next(e for e in json.loads((wd / "metadata.json").read_text(encoding="utf-8"))["parts"] if e["name"] == name)


def _move_into_front(monkeypatch, moved):
    real = hq.refine_owner

    def refine(rgba_, vis, z, st):
        new, moves, review = real(rgba_, vis, z, st)
        new["back"], new["front"] = new["back"] & ~moved, new["front"] | moved
        return new, moves + [{"part": "back", "to": "front", "basis": ["test"], "px": int(moved.sum()), "bbox": hq._bbox(moved)}], review
    monkeypatch.setattr(hq, "refine_owner", refine)


RING = ((30, 40, 40, 86), (46, 60, 40, 86), (40, 46, 40, 50), (40, 46, 56, 86))  # front 中間留一個 6×6 的洞（y40..46、x50..56）


def test_move_enclosed_by_the_receiver_is_kept_outside_the_allow_list(tmp_path, no_migan, monkeypatch):
    """搬入的像素整塊被接收部件原有的像素包住（臉上的五官）：接收部件不在允許清單也不撤回，否則它中間留一個洞。"""
    wd, rgba, full_back, front = make_wd(tmp_path, fronts=RING)
    hole = np.zeros((96, 96), bool)
    hole[40:46, 50:56] = True
    _move_into_front(monkeypatch, hole)
    r = hq.reconstruct(wd)
    assert "front" not in r["reverted_moves"]
    assert (_canvas(wd, "front")[hole] == rgba[hole]).all()
    assert r["parts"]["front"]["generative"]["allowed"] is False  # 允許清單本身沒變


def test_human_repaired_part_with_failed_gaps_stays_human_repaired(tmp_path, no_migan):
    """人工修補圖的缺口沒通過檢查：列在報告的人工補畫，但 metadata 的狀態與來源不得改成 needs_manual／hq/report.json#None。"""
    wd, *_ = make_wd(tmp_path, back_before=_dirty_back(), back_status="replaced")
    r = hq.reconstruct(wd)
    assert "back" in r["manual"]
    e = _entry(wd, "back")
    assert e["status"] == "replaced" and e.get("repair_source") is None and e["hq"]["status"] == "failed"


def test_human_repaired_part_rewritten_by_a_move_stays_human_repaired(tmp_path, no_migan, monkeypatch):
    """人工修補圖因歸屬變動被重寫：仍是人工修補圖，來源不得變成 hq/report.json#None。"""
    wd, rgba, full_back, front = make_wd(tmp_path, fronts=RING)
    _set(wd, "front", status="replaced")
    hole = np.zeros((96, 96), bool)
    hole[40:46, 50:56] = True
    _move_into_front(monkeypatch, hole)
    hq.reconstruct(wd)
    e = _entry(wd, "front")
    assert (_canvas(wd, "front")[hole] == rgba[hole]).all()  # 確實重寫了
    assert e["status"] == "replaced" and e.get("repair_source") is None


def test_layer_rewritten_only_for_ownership_keeps_its_source_record(tmp_path, no_migan, monkeypatch):
    """沒有採用任何候選、只因歸屬變動重寫的圖層：來源紀錄不得變成指向不存在候選的 hq/report.json#None。"""
    wd, rgba, full_back, front = make_wd(tmp_path, fronts=RING)
    _set(wd, "front", repair_source="generated/front_1.png")
    hole = np.zeros((96, 96), bool)
    hole[40:46, 50:56] = True
    _move_into_front(monkeypatch, hole)
    hq.reconstruct(wd)
    assert _entry(wd, "front")["repair_source"] == "generated/front_1.png"


def test_pixels_a_human_erased_are_not_painted_back_when_the_part_is_rebuilt(tmp_path, no_migan, monkeypatch):
    """人工修補圖真的要重建（歸屬有淨變動）時，人工在可見範圍內擦掉的像素（別部件的碎片）不得被原圖寫回，改過的像素也照舊；
    這次移進來的像素等於原圖。再跑一次結果相同。"""
    wd, rgba, full_back, front = make_wd(tmp_path, fronts=RING)
    f = wd / _entry(wd, "front")["file"]
    lay = np.array(Image.open(f).convert("RGBA"))
    lay[:3, :3] = 0            # 擦掉左上角（畫布 y30..33、x40..43）
    lay[5:8, 10:20, :3] = 7    # 改過的一小塊（畫布 y35..38、x50..60）
    Image.fromarray(lay).save(f)
    _set(wd, "front", status="replaced")
    hole = np.zeros((96, 96), bool)
    hole[40:46, 50:56] = True
    _move_into_front(monkeypatch, hole)
    for _ in range(2):
        hq.reconstruct(wd)
        got = _canvas(wd, "front")
        assert not got[30:33, 40:43, 3].any()
        assert (got[35:38, 50:60, :3] == 7).all()
        assert (got[hole] == rgba[hole]).all() and (got[46:60, 40:86] == rgba[46:60, 40:86]).all()
        assert _entry(wd, "front")["status"] == "replaced"


def _patch_like_back(wd, rgba):
    """front 中間有一塊（y40..50、x50..60）顏色和 back 一樣，back 的 See-through 候選在那裡也和原圖相符：
    顏色上兩個來源都說它是 back 的。回傳 (新原圖, 那一塊)。"""
    patch = np.zeros((96, 96), bool)
    patch[40:50, 50:60] = True
    rgba = rgba.copy()
    rgba[patch, :3] = _stripes(96, 96, RED, DARK)[patch]
    own = np.zeros_like(rgba)  # front 自己的候選整塊是藍的：那一塊它不認得
    own[FRONT, :3], own[FRONT, 3] = BLUE, 255
    _png(wd / "seethrough_candidates" / "front_seethrough_seed1.png", own)
    _png(wd / "source_rgba.png", rgba)
    return rgba, patch


@pytest.mark.parametrize("back_role, taken", [("hair", False), ("prop", True)])
def test_back_layer_does_not_take_pixels_enclosed_by_the_part_in_front(tmp_path, no_migan, back_role, taken):
    """後方背層（hair）不得只憑顏色相符拿走整塊被前面部件包住的像素（臉上的五官）：背層不會從不透明的部件中間露出來。
    不是背層的部件（道具）照原本的規則（兩個來源同意就改歸）。"""
    wd, rgba, full_back, front = make_wd(tmp_path, back_candidates=[("seethrough_seed1", _clean_back())], back_role=back_role)
    rgba, patch = _patch_like_back(wd, rgba)
    r = hq.reconstruct(wd)
    assert any(m["part"] == "front" and m["to"] == "back" for m in r["ownership_moves"])  # 歸屬精修確實想搬
    got = np.array(Image.open(wd / "masks" / "back.visible.png")) > 0
    assert got[patch].all() == taken and got[patch].any() == taken
    assert (r["reverted_moves"].get("back", 0) == 100) != taken


def test_noise_is_measured_again_on_the_rebuilt_layer(tmp_path, no_migan):
    """spec（v152v2-art-layer-quality）：重建後的圖層多了一塊與主體分離的碎片（back 看得見的 3×3 小點，重建前的圖層沒有）：
    品質紀錄的雜訊量測以重建後的圖層為準，不是重建前（expose 量的）的值。"""
    wd, rgba, _, _ = make_wd(tmp_path, [("seethrough_seed1", _clean_back())])
    speck = np.zeros((96, 96), bool)
    speck[89:92, 20:23] = True
    rgba[speck, :3], rgba[speck, 3] = RED, 255
    _png(wd / "source_rgba.png", rgba)
    vis = np.array(Image.open(wd / "masks" / "back.visible.png")) > 0
    _png(wd / "masks" / "back.visible.png", ((vis | speck) * 255).astype(np.uint8))
    _set(wd, "back", noise={"islands": 0, "pinholes": 0, "fringe_px": 0.0, "bleed": 0.0})
    hq.reconstruct(wd)
    assert _canvas(wd, "back")[speck, 3].all()
    assert _entry(wd, "back")["noise"]["islands"] == 1
