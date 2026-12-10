"""取代證明（tasks 3.4）：v1.3.0 的 reassign／owners／extend 每個回歸情境，改用 ownership.build 執行，結果相同或更好。
情境與輸入取自 v1.3.0 的 tests/test_seethrough.py；舊函式與它們的測試已刪除，_scene 仍在那裡。"""
import numpy as np

from character_to_spine import ownership
from test_seethrough import _scene

H = W = 100


def box(ys, xs):
    m = np.zeros((H, W), bool)
    m[ys, xs] = True
    return m


def scene_parts(poly_body):
    src, layers = _scene()
    hints = {"body": poly_body, "arm": box(slice(10, 90), slice(40, 60))}
    parts = [{"name": "body", "z": 1}, {"name": "arm", "z": 2}]
    return src, parts, hints, layers


def test_extend_reconstructs_hidden_contour_but_never_takes_visible_pixels():
    src, parts, hints, layers = scene_parts(box(slice(20, 80), slice(20, 44)))  # 多邊形在手臂後方畫太小
    own = ownership.build(src, parts, hints, [(42, layers)])
    rep = own["repair"]["body"] > 0
    assert rep[20:80, 40:60].all()                      # 手臂後方的身體輪廓補完整（舊：extend）
    assert not rep[20:80, 60:80].any()                  # 手臂另一側看得見的身體是 Visible，不是補圖範圍
    assert (own["owner"][20:80, 60:80] == own["names"].index("body")).all()  # 而且歸身體（舊路徑做不到：多邊形外）
    assert not rep[10:20, 40:60].any()                  # 身體圖層在那裡沒有內容


def test_extend_skips_pixels_that_are_the_occluder_itself():
    """舊：候選圖在被遮區畫的是手臂本身時不延伸。新：手臂圖層不屬於身體，身體的候選與完整輪廓都不含它。"""
    src, parts, hints, layers = scene_parts(box(slice(20, 80), slice(20, 44)))
    own = ownership.build(src, parts, hints, [(42, layers)])
    assert own["seeds"][42]["tags"]["body"] == ["topwear"]
    cand = own["seeds"][42]["candidate"]("body")
    assert not (cand[10:20, 40:60, 3] > 0).any()        # 手臂超出身體的部分不在身體的候選裡


def test_upper_part_pixels_outside_its_polygon_move_to_it_and_leg_is_repaired_there():
    src = np.zeros((H, W, 4), np.uint8)
    src[60:95, 30:50] = (120, 60, 30, 255)
    src[20:62, 20:80] = (200, 30, 40, 255)
    src[62:66, 30:50] = (250, 250, 250, 255)
    leg_l = np.zeros((H, W, 4), np.uint8); leg_l[60:95, 30:50] = (121, 61, 31, 255)
    skirt_l = np.zeros((H, W, 4), np.uint8); skirt_l[20:62, 20:80] = (199, 31, 40, 255); skirt_l[62:66, 30:50] = (248, 248, 248, 255)
    layers = {"footwear": (leg_l, np.full((H, W), 0.8, np.float32)), "bottomwear": (skirt_l, np.full((H, W), 0.5, np.float32))}
    parts = [{"name": "leg", "z": 1}, {"name": "skirt", "z": 2}]
    own = ownership.build(src, parts, {"leg": box(slice(60, 95), slice(30, 50)), "skirt": box(slice(20, 62), slice(20, 80))},
                          [(7, layers)])
    assert (own["owner"][62:66, 30:50] == own["names"].index("skirt")).all()
    assert own["moved"]["skirt"] == 80
    assert (own["repair"]["leg"][62:66, 30:50] > 0).all()  # 腿在蕾絲下方要補（舊路徑：腿的範圍不變、變成被遮住）


def test_occluder_rim_outside_its_mask_moves_to_it_but_only_near_the_edge():
    h, w = 120, 120
    src = np.zeros((h, w, 4), np.uint8)
    src[10:110, 10:110] = (200, 30, 40, 255)
    src[40:80, 40:80] = (150, 90, 40, 255)
    src[38:40, 40:80] = (90, 70, 20, 255)
    src[20:22, 40:80] = (60, 60, 60, 255)
    skirt_l = np.zeros_like(src); skirt_l[10:110, 10:110] = (201, 31, 40, 255)
    guitar_l = np.zeros_like(src); guitar_l[15:80, 40:80] = (152, 88, 40, 255)
    layers = {"bottomwear": (skirt_l, np.full((h, w), 0.6, np.float32)), "objects": (guitar_l, np.full((h, w), 0.3, np.float32))}
    skirt = np.zeros((h, w), bool); skirt[10:110, 10:110] = True
    guitar = np.zeros((h, w), bool); guitar[40:80, 40:80] = True
    own = ownership.build(src, [{"name": "skirt", "z": 1}, {"name": "guitar", "z": 2}], {"skirt": skirt, "guitar": guitar},
                          [(7, layers)])
    g = own["names"].index("guitar")
    assert (own["owner"][38:40, 40:80] == g).all()
    assert not (own["owner"][20:22, 40:80] == g).any()


def test_pixels_of_a_part_behind_drawn_inside_an_upper_polygon_go_back_to_it():
    src = np.zeros((H, W, 4), np.uint8)
    src[10:90, 10:90] = (30, 120, 60, 255)
    src[30:70, 30:70] = (240, 200, 180, 255)
    hair_l = np.zeros_like(src); hair_l[10:90, 10:90] = (31, 121, 60, 255)
    face_l = np.zeros_like(src); face_l[30:70, 30:70] = (241, 199, 180, 255)
    layers = {"back hair": (hair_l, np.full((H, W), 0.8, np.float32)), "face": (face_l, np.full((H, W), 0.3, np.float32))}
    own = ownership.build(src, [{"name": "hair_back", "z": 0}, {"name": "head", "z": 1}],
                          {"hair_back": box(slice(10, 90), slice(10, 90)), "head": box(slice(24, 76), slice(24, 76))}, [(7, layers)])
    hb, hd = own["names"].index("hair_back"), own["names"].index("head")
    assert (own["owner"][24:30, 24:76] == hb).all() and (own["owner"][30:70, 30:70] == hd).all()
    assert own["moved"].get("hair_back", 0) > 0


def test_a_part_no_layer_represents_keeps_its_polygon():
    src, layers = _scene()
    body = box(slice(20, 80), slice(20, 80))
    fan = box(slice(30, 50), slice(25, 45))
    own = ownership.build(src, [{"name": "body", "z": 1}, {"name": "fan", "z": 2}], {"body": body, "fan": fan},
                          [(42, {"topwear": layers["topwear"]})])
    f = own["names"].index("fan")
    fg = src[..., 3] > 0
    assert (own["owner"][fan & fg] == f).all()
    assert own["amodal"]["fan"] is None


def test_never_moves_pixels_both_parts_claim():
    src, layers = _scene()
    layers = {"topwear": layers["topwear"], "handwear": (layers["topwear"][0], layers["handwear"][1])}
    own = ownership.build(src, [{"name": "body", "z": 1}, {"name": "arm", "z": 2}],
                          {"body": box(slice(20, 80), slice(20, 80)), "arm": box(slice(10, 90), slice(40, 60))}, [(42, layers)])
    assert own["moved"] == {}


def test_owners_needs_both_directions():
    src = np.zeros((H, W, 4), np.uint8)
    src[10:60, 10:90] = (200, 30, 40, 255)
    src[60:90, 20:40] = (90, 40, 20, 255)
    src[60:90, 60:80] = (90, 40, 20, 255)
    shoe = np.zeros_like(src); shoe[60:90, 20:40] = shoe[60:90, 60:80] = (91, 41, 20, 255)
    skirt_l = np.zeros_like(src); skirt_l[10:60, 10:90] = (201, 31, 40, 255)
    d = np.zeros((H, W), np.float32)
    layers = {"footwear": (shoe, d), "bottomwear": (skirt_l, d)}
    skirt = box(slice(10, 90), slice(10, 90))
    leg_l, leg_r = box(slice(75, 90), slice(20, 40)), box(slice(75, 90), slice(60, 80))
    got = ownership.tag_owners(src, layers, {"skirt": skirt & ~leg_l & ~leg_r, "leg_l": leg_l, "leg_r": leg_r})
    assert got == {"skirt": ["bottomwear"], "leg_l": ["footwear"], "leg_r": ["footwear"]}


def test_shared_layer_is_split_between_left_and_right_parts():
    """兩隻腳共用鞋子圖層：完整輪廓與候選各自只拿自己那隻鞋（舊路徑沒有這一步，兩隻腳的候選都含兩隻鞋）。"""
    src = np.zeros((H, W, 4), np.uint8)
    src[60:90, 20:40] = src[60:90, 60:80] = (90, 40, 20, 255)
    src[55:70, 10:90] = (200, 30, 40, 255)  # 裙子擋住兩隻鞋的上半
    shoe = np.zeros_like(src); shoe[55:90, 20:40] = shoe[55:90, 60:80] = (91, 41, 20, 255)
    skirt_l = np.zeros_like(src); skirt_l[55:70, 10:90] = (201, 31, 40, 255)
    layers = {"footwear": (shoe, np.full((H, W), 0.8, np.float32)), "bottomwear": (skirt_l, np.full((H, W), 0.4, np.float32))}
    parts = [{"name": "leg_l", "z": 1}, {"name": "leg_r", "z": 1}, {"name": "skirt", "z": 2}]
    own = ownership.build(src, parts, {"leg_l": box(slice(60, 90), slice(15, 45)), "leg_r": box(slice(60, 90), slice(55, 85)),
                                       "skirt": box(slice(55, 70), slice(10, 90))}, [(7, layers)])
    assert (own["repair"]["leg_l"][55:70, 20:40] > 0).all() and not (own["repair"]["leg_l"][:, 50:] > 0).any()
    assert (own["repair"]["leg_r"][55:70, 60:80] > 0).all() and not (own["repair"]["leg_r"][:, :50] > 0).any()
