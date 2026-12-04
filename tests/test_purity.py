"""spec: part-purity-gate（final-consolidation 設計 D5）。Ground Truth 由測試自己寫死：合成的原圖、每個像素屬於哪個部件、
每個圖層該有的內容都在這裡定義，不呼叫被測程式產生期望值。

三個合成場景（畫面 120×100，原圖座標；z 大的在前）：
- 吉他：guitar（z=1）琴身 x 20～99、y 40～79，琴弦是琴身中間 y 58～61 的深色橫條；arm（z=2）x 40～59、y 30～89，
  蓋住琴身中段。被手臂蓋住的琴身是 guitar 的被遮範圍（可以補圖）
- 後髮：hair_back（z=0）x 10～109、y 10～69；head（z=1）x 30～89、y 20～59 的臉
- 裙子：leg（z=0）x 50～69、y 50～94；skirt（z=1）x 30～89、y 30～69
"""
import json

import numpy as np
from PIL import Image

from character_to_spine import quality, save_json

W, H = 120, 100


def _box(y0, y1, x0, x1):
    m = np.zeros((H, W), bool)
    m[y0:y1, x0:x1] = True
    return m


def _scene(parts):
    """parts：[(名稱, z, 外形, 顏色)]，由後到前。回傳 (原圖, {名稱: {z, vis, hidden, color}})：
    vis＝原圖看得見的範圍（Ground Truth），hidden＝外形被前方部件擋住的部分（補圖範圍）。"""
    src = np.zeros((H, W, 4), np.uint8)
    out, covered = {}, np.zeros((H, W), bool)
    for name, z, shape, color in reversed(parts):  # 由前往後
        out[name] = {"z": z, "vis": shape & ~covered, "hidden": shape & covered, "color": color}
        src[shape & ~covered] = (*color, 255)
        covered |= shape
    return src, out


GUITAR_BODY, STRINGS, ARM_BOX = _box(40, 80, 20, 100), _box(58, 62, 20, 100), _box(30, 90, 40, 60)
GUITAR = _scene([("guitar", 1, GUITAR_BODY, (200, 120, 40)), ("arm", 2, ARM_BOX, (240, 200, 170))])
GUITAR[0][STRINGS & GUITAR[1]["guitar"]["vis"]] = (30, 30, 30, 255)  # 琴弦（屬於吉他）
HAIR = _scene([("hair_back", 0, _box(10, 70, 10, 110), (90, 60, 30)), ("head", 1, _box(20, 60, 30, 90), (250, 220, 200))])
SKIRT = _scene([("leg", 0, _box(50, 95, 50, 70), (230, 190, 170)), ("skirt", 1, _box(30, 70, 30, 90), (60, 80, 200))])


def _clean(scene):
    """乾淨的分層：每個部件是自己看得見的原圖像素，加上被擋住處的補圖（自己的顏色稍微變暗：接近但不等於原圖那裡的前方部件）。"""
    src, parts = scene
    layers = {}
    for n, p in parts.items():
        lay = np.zeros_like(src)
        lay[p["vis"]] = src[p["vis"]]
        lay[p["hidden"]] = (*[c - 8 for c in p["color"]], 255)
        layers[n] = lay
    return layers


def _project(tmp_path, scene, layers, vis=None, seethrough=None, ring=None, outline=None):
    """寫出 purity 讀的工作目錄。vis：歸屬圖（預設＝Ground Truth）；seethrough：{部件: 遮罩}；ring：露出圈（預設＝整個被遮範圍）；
    outline：High 的完整部件輪廓。"""
    src, parts = scene
    wd = tmp_path / "wd"
    for d in ("layers", "masks", "seethrough_candidates"):
        (wd / d).mkdir(parents=True, exist_ok=True)
    Image.fromarray(src).save(wd / "source_rgba.png")
    save = lambda m, p: Image.fromarray(m.astype(np.uint8) * 255).save(wd / "masks" / p)
    entries, st_log = [], {}
    for n, p in parts.items():
        Image.fromarray(layers[n]).save(wd / "layers" / f"{n}.png")
        entries.append({"name": n, "file": f"layers/{n}.png", "x": 0, "y": 0, "w": W, "h": H, "z": p["z"], "status": "auto_repaired"})
        save((vis or {}).get(n, p["vis"]), f"{n}.visible.png")
        save(p["hidden"], f"{n}.repair.png")
        save((ring or {}).get(n, p["hidden"]), f"{n}.exposed.png")
    for n, m in (outline or {}).items():
        save(m, f"{n}.outline.png")
    for n, m in (seethrough or {}).items():
        cand = np.zeros((H, W, 4), np.uint8)
        cand[m] = (128, 128, 128, 255)
        Image.fromarray(cand).save(wd / "seethrough_candidates" / f"{n}_seethrough_seed7.png")
        st_log[n] = {"attempts": [{"strategy": "seethrough", "seed": 7}]}
    save_json(wd / "metadata.json", {"parts": entries, "seethrough": {"parts": st_log}})
    return wd


def _inside(bbox, box):
    x, y, w, h = bbox
    return box[0] <= x and box[1] <= y and x + w <= box[0] + box[2] and y + h <= box[1] + box[3]


def _found(wd, part, kinds=quality.PURITY_KINDS, quality_mode=None):
    return [d for d in quality.purity(wd, quality=quality_mode) if d["part"] == part and d["kind"] in kinds]


# ---------- 必須抓到 ----------

def test_strings_given_to_the_arm_by_a_wrong_ownership_map_are_not_passed(tmp_path):
    """歸屬圖把手臂旁的琴弦判給手臂（歸屬圖本身錯）、See-through 判為吉他：不得通過（待複核或污染）。"""
    src, parts = GUITAR
    strings = STRINGS & _box(0, H, 60, 75)  # 手臂右邊 15 px 的琴弦
    arm = _clean(GUITAR)["arm"]
    arm[strings] = src[strings]
    wrong = {"arm": parts["arm"]["vis"] | strings, "guitar": parts["guitar"]["vis"] & ~strings}
    wd = _project(tmp_path, GUITAR, {**_clean(GUITAR), "arm": arm}, vis=wrong,
                  seethrough={"arm": ARM_BOX, "guitar": GUITAR_BODY})
    found = _found(wd, "arm", ("foreign", "review"))
    assert found and all(d["from"] == "guitar" for d in found), found
    assert any("seethrough" in d["basis"] for d in found)


def test_strings_connected_to_the_arm_are_foreign(tmp_path):
    """手臂圖層在吉他看得見的地方留著與原圖相同的琴弦，而且與手臂本體相連：回報手臂的污染，來源吉他，附位置。"""
    src, _ = GUITAR
    strings = STRINGS & _box(0, H, 60, 80)
    layers = _clean(GUITAR)
    layers["arm"][strings] = src[strings]
    found = _found(_project(tmp_path, GUITAR, layers), "arm", ("foreign",))
    assert [d["from"] for d in found] == ["guitar"], found
    assert _inside(found[0]["bbox"], [60, 58, 20, 4]) and found[0]["px"] >= 0.75 * strings.sum(), found


def test_recoloured_residue_is_still_caught(tmp_path):
    """補圖把殘留的手指改成接近吉他的顏色：與顏色無關，依補圖範圍與 See-through 仍回報。手指在手臂看得見、吉他外形以外的地方。"""
    layers = _clean(GUITAR)
    fingers = _box(80, 88, 44, 56)  # 手臂下端（y 80～89），吉他外形以外
    layers["guitar"][fingers] = (196, 116, 36, 255)
    wd = _project(tmp_path, GUITAR, layers, seethrough={"guitar": GUITAR_BODY, "arm": ARM_BOX})
    found = _found(wd, "guitar", ("foreign",))
    assert [d["from"] for d in found] == ["arm"], found
    assert "fill_range" in found[0]["basis"], found


def test_finger_left_in_the_guitar_is_foreign_with_the_agreed_fields(tmp_path):
    """吉他圖層在被手擋住的地方留著原圖的手（沒有補圖）。缺陷格式（給 H、U 線）：kind、part、from、basis（判定依據清單）、
    px、bbox（原圖 [x, y, 寬, 高]）。"""
    src, parts = GUITAR
    layers = _clean(GUITAR)
    hand = parts["guitar"]["hidden"]
    layers["guitar"][hand] = src[hand]
    found = _found(_project(tmp_path, GUITAR, layers), "guitar", ("foreign",))
    assert len(found) == 1, found
    d = found[0]
    assert {"kind", "part", "from", "basis", "px", "bbox"} <= set(d)
    assert json.loads(json.dumps(found)) == found  # 寫得進 JSON（候選區的 defects.json、品質報告）
    assert (d["part"], d["from"]) == ("guitar", "arm") and "ownership" in d["basis"]
    assert _inside(d["bbox"], [40, 40, 20, 40]) and d["px"] >= 0.75 * hand.sum(), d  # 邊緣 PURITY_EDGE px 不投票


def test_face_left_in_the_back_hair_is_foreign(tmp_path):
    src, parts = HAIR
    layers = _clean(HAIR)
    face = parts["hair_back"]["hidden"]
    layers["hair_back"][face] = src[face]
    found = _found(_project(tmp_path, HAIR, layers), "hair_back", ("foreign",))
    assert [d["from"] for d in found] == ["head"], found


def test_face_copied_into_the_back_hair_is_foreign_when_ownership_takes_a_skin_edge(tmp_path):
    """歸屬圖沿臉的左緣多給後髮 1 px 膚色：那條邊不能讓膚色變成後髮的材質，照抄整張臉仍是 foreign←head。"""
    src, parts = HAIR
    layers = _clean(HAIR)
    face = parts["hair_back"]["hidden"]
    layers["hair_back"][face] = src[face]
    strip = _box(20, 60, 30, 31)
    vis = {"hair_back": parts["hair_back"]["vis"] | strip, "head": parts["head"]["vis"] & ~strip}
    found = _found(_project(tmp_path, HAIR, layers, vis=vis), "hair_back", ("foreign",))
    assert [d["from"] for d in found] == ["head"], found


def _painted_face():
    """後髮（z=0）佔滿畫面：淺棕，最上面 4 列是深色髮絲；臉（z=1）x 20～99、y 10～89，膚色上畫一條深色彩繪
    （x 50～69、y 48～52，與深色髮絲同色）。彩繪離後髮看得見的像素 30 px 以上，最近的後髮像素是淺棕。"""
    dark, light, skin = (40, 10, 5), (150, 90, 50), (250, 220, 200)
    hair, face = _box(0, H, 0, W), _box(10, 90, 20, 100)
    src, parts = _scene([("hair_back", 0, hair, light), ("head", 1, face, skin)])
    src[_box(0, 4, 0, W)] = (*dark, 255)
    src[_box(48, 53, 50, 70)] = (*dark, 255)
    return (src, parts), dark


def test_dark_hair_behind_dark_face_paint_is_not_foreign(tmp_path):
    """後髮補圖在臉後方畫一束深色頭髮（後髮自己就有的顏色），剛好疊在同色的臉部彩繪上：不是複製，不得回報。"""
    scene, dark = _painted_face()
    layers = _clean(scene)
    layers["hair_back"][_box(46, 55, 20, 100)] = (*dark, 255)
    assert _found(_project(tmp_path, scene, layers), "hair_back") == []


def test_face_with_dark_paint_copied_into_the_back_hair_is_still_foreign(tmp_path):
    """同一張圖，後髮補圖把臉（含與頭髮同色的彩繪）原樣照抄：仍是來自 head 的污染。"""
    scene, _ = _painted_face()
    src, parts = scene
    layers = _clean(scene)
    face = parts["hair_back"]["hidden"]
    layers["hair_back"][face] = src[face]
    assert [d["from"] for d in _found(_project(tmp_path, scene, layers), "hair_back", ("foreign",))] == ["head"]


def test_leg_left_in_the_skirt_is_foreign(tmp_path):
    src, parts = SKIRT
    layers = _clean(SKIRT)
    leg = parts["leg"]["vis"] & _box(70, 80, 0, W)  # 裙子下方露出的腿
    layers["skirt"][leg] = src[leg]
    found = _found(_project(tmp_path, SKIRT, layers), "skirt", ("foreign",))
    assert [d["from"] for d in found] == ["leg"], found


def test_fill_growing_into_another_part_is_overfill(tmp_path):
    """吉他的補圖越過吉他外形、長到手臂看得見的地方（手臂下端）：回報吉他的補圖越界與位置。"""
    layers = _clean(GUITAR)
    grow = _box(80, 90, 40, 60)
    layers["guitar"][grow] = (150, 90, 30, 255)
    found = _found(_project(tmp_path, GUITAR, layers), "guitar", ("overfill",))
    assert [d["from"] for d in found] == ["arm"] and _inside(found[0]["bbox"], [40, 80, 20, 10]), found


# ---------- 不得誤判 ----------

def test_clean_layers_report_nothing(tmp_path):
    for i, scene in enumerate((GUITAR, HAIR, SKIRT)):
        wd = _project(tmp_path / str(i), scene, _clean(scene))
        assert quality.purity(wd) == [], scene[1].keys()


def test_normal_overlap_is_not_foreign(tmp_path):
    """手臂正常蓋在吉他前面、裙子蓋在腿前面，每個圖層只有自己看得見的原圖像素（後方部件不補圖）：前後重疊不算污染。"""
    for i, (src, parts) in enumerate((GUITAR, SKIRT)):
        layers = {n: np.where(p["vis"][..., None], src, 0).astype(np.uint8) for n, p in parts.items()}
        assert quality.purity(_project(tmp_path / str(i), (src, parts), layers)) == []


def test_legitimate_fill_behind_a_front_part_is_not_foreign(tmp_path):
    """後方部件在被擋住處的補圖是合法的：See-through 也說吉他在那裡時，不回報。"""
    wd = _project(tmp_path, GUITAR, _clean(GUITAR), seethrough={"guitar": GUITAR_BODY, "arm": ARM_BOX})
    assert quality.purity(wd) == []


# ---------- 越界依品質模式 ----------

def test_full_part_outline_is_overfill_in_standard_but_not_in_high(tmp_path):
    """露出圈只有被遮範圍的上半部。補滿整個被遮範圍：Standard 超出目標輪廓（越界）；High 的完整部件輪廓含整個吉他，不越界。"""
    parts = GUITAR[1]
    ring = {"guitar": parts["guitar"]["hidden"] & _box(0, 60, 0, W), "arm": parts["arm"]["hidden"]}
    wd = _project(tmp_path, GUITAR, _clean(GUITAR), ring=ring, outline={"guitar": GUITAR_BODY})
    assert _found(wd, "guitar", ("overfill",), "standard"), "Standard：超出露出圈"
    assert _found(wd, "guitar", ("overfill",), "high") == []
