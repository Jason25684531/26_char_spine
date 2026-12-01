"""像素歸屬（ownership.py）與材質（material.py）：用合成的小圖驗證規格 ownership-map 的行為。"""
import numpy as np

from character_to_spine import material, ownership

RED, BLUE, YELLOW, BROWN, WHITE, GREEN = (200, 30, 30), (30, 60, 200), (230, 200, 60), (120, 60, 20), (250, 250, 250), (20, 200, 40)


def canvas(h=60, w=60):
    return np.zeros((h, w, 4), np.uint8)


def paint(img, ys, xs, color, alpha=255):
    img[ys, xs, :3] = color
    img[ys, xs, 3] = alpha


def layer(h, w, ys, xs, color, depth=0.5):
    lay = canvas(h, w)
    paint(lay, ys, xs, color)
    d = np.ones((h, w), np.float32)
    d[ys, xs] = depth
    return lay, d


def rect(h, w, ys, xs):
    m = np.zeros((h, w), bool)
    m[ys, xs] = True
    return m


def body_and_arm(arm_rows=slice(20, 30), body_hint=slice(10, 50)):
    """紅色身體（z=1）被藍色手臂（z=2）橫擋一條。身體圖層畫出完整的紅色方塊（含被擋住的部分）。"""
    src = canvas()
    paint(src, slice(10, 50), slice(10, 50), RED)
    paint(src, slice(20, 30), slice(5, 55), BLUE)
    parts = [{"name": "body", "z": 1}, {"name": "arm", "z": 2}]
    hints = {"body": rect(60, 60, body_hint, slice(10, 50)), "arm": rect(60, 60, arm_rows, slice(5, 55))}
    layers = {"topwear": layer(60, 60, slice(10, 50), slice(10, 50), RED, 0.7),
              "handwear": layer(60, 60, slice(20, 30), slice(5, 55), BLUE, 0.3)}
    return src, parts, hints, [(42, layers)]


def test_invariants_every_pixel_has_one_state_and_masks_nest():
    src, parts, hints, sets = body_and_arm()
    own = ownership.build(src, parts, hints, sets)
    fg = src[..., 3] > ownership.ALPHA_MIN
    assert ((own["owner"] >= 0) | own["unknown"])[fg].all()
    assert (own["owner"][~fg] == -1).all()
    total = sum(v.astype(int) for v in own["visible"].values())
    assert (total <= src[..., 3]).all()
    for n in own["names"]:
        vis, am, rep = own["visible"][n] > 0, own["amodal"][n] > 0, own["repair"][n] > 0
        assert not (vis & ~am).any(), f"{n}：Visible 不在 Amodal 裡"
        assert not (rep & vis).any() and not (rep & ~am).any()
    body = own["repair"]["body"] > 0
    assert body.sum() == 10 * 40 and body[20:30, 10:50].all()  # 被手臂擋住的那一條就是要補的範圍
    assert own["amodal"]["body"][10:50, 10:50].all()


def test_polygon_overreach_is_given_back_by_evidence_and_counted():
    src, parts, hints, sets = body_and_arm(arm_rows=slice(17, 33))  # 手臂多邊形多畫了上下各三列紅色身體
    own = ownership.build(src, parts, hints, sets)
    body = own["names"].index("body")
    assert (own["owner"][17:20, 10:50] == body).all() and (own["owner"][30:33, 10:50] == body).all()
    assert own["moved"]["body"] == 2 * 3 * 40


def test_amodal_ignores_the_polygon_shape():
    shapes = []
    for body_hint in (slice(10, 40), slice(10, 50), slice(5, 58)):  # 畫小、剛好、畫大
        src, parts, hints, sets = body_and_arm(body_hint=body_hint)
        own = ownership.build(src, parts, hints, sets)
        shapes.append(own["amodal"]["body"] > 0)
    assert (shapes[0] == shapes[1]).all() and (shapes[1] == shapes[2]).all()
    assert shapes[0][40:50, 10:50].all()  # 超出小多邊形的部分仍在完整輪廓裡


def test_pixels_without_evidence_are_unknown_not_given_to_the_nearest_part():
    src, parts, hints, sets = body_and_arm()
    paint(src, slice(52, 56), slice(52, 56), GREEN)  # 沒有任何圖層畫它，也沒有任何多邊形包它
    own = ownership.build(src, parts, hints, sets)
    assert own["unknown"][52:56, 52:56].all()
    assert (own["owner"][52:56, 52:56] == -1).all()
    for n in own["names"]:
        assert not (own["repair"][n][52:56, 52:56] > 0).any()


def test_unknown_inside_a_polygon_stays_out_of_repair():
    src, parts, hints, sets = body_and_arm(body_hint=slice(10, 58))
    paint(src, slice(52, 56), slice(20, 24), GREEN)  # 身體多邊形裡，但身體圖層沒畫到這裡：只有多邊形，證據不足
    own = ownership.build(src, parts, hints, sets)
    assert own["unknown"][52:56, 20:24].all()
    assert not (own["repair"]["body"][52:56, 20:24] > 0).any()


def test_unknown_pixel_left_on_a_front_part_still_gets_the_part_behind_repaired():
    """手臂下緣一列混色（反鋸齒）：誰的圖層都不相符，標 Unknown、留在手臂圖層上跟著手臂動。身體在那一列要補，否則手臂一動就露出洞。"""
    src, parts, hints, sets = body_and_arm(arm_rows=slice(20, 31))
    paint(src, slice(30, 31), slice(10, 50), (120, 40, 120))
    own = ownership.build(src, parts, hints, sets)
    assert own["unknown"][30, 10:50].all()
    assert (own["repair"]["body"][30, 10:50] > 0).all()


def candidate_with(own, name, seed, paint_rows, color):
    cand = own["seeds"][seed]["candidate"](name).copy()
    cand[paint_rows, :, :3] = np.where(cand[paint_rows, :, 3:4] > 128, color, cand[paint_rows, :, :3])
    return cand


def test_material_swap_replaces_only_what_was_copied_from_the_occluder():
    rng = np.random.default_rng(0)
    src, parts, hints, sets = body_and_arm()
    src[10:20, 10:50, :3] = np.clip(np.array(RED) + rng.integers(-12, 12, (10, 40, 3)), 0, 255)  # 身體有一點紋理
    src[30:50, 10:50, :3] = np.clip(np.array(RED) + rng.integers(-12, 12, (20, 40, 3)), 0, 255)
    own = ownership.build(src, parts, hints, sets)
    copied = candidate_with(own, "body", 42, slice(20, 30), BLUE)  # 身體圖層在被擋住的地方畫了手臂的藍色
    fixed, frac = own["seeds"][42]["cleaned"](copied, "body")
    assert fixed is not None and frac > 0.5
    assert not material.foreign(fixed[..., :3], rect(60, 60, slice(20, 30), slice(10, 50)),
                                material.palette(src[..., :3], rect(60, 60, slice(30, 50), slice(10, 50))))[20:30, 10:50].any()
    other = candidate_with(own, "body", 42, slice(20, 30), GREEN)  # 不像身體、也不像手臂：可能是被遮住的另一種材質，不換
    assert own["seeds"][42]["cleaned"](other, "body")[0] is None


def test_layer_that_covers_but_repaints_keeps_the_pixel_with_lower_confidence():
    """3D 臉部彩繪不會出現在臉的圖層（K-55）：圖層蓋著、顏色不同。形狀同意，像素仍歸這個部件，可信度較低但不是 Unknown。"""
    src, parts, hints, sets = body_and_arm()
    paint(src, slice(12, 16), slice(12, 16), GREEN)
    own = ownership.build(src, parts, hints, sets)
    assert (own["owner"][12:16, 12:16] == own["names"].index("body")).all()
    assert not own["unknown"][12:16, 12:16].any()
    assert own["confidence"][12:16, 12:16].max() < own["confidence"][40:44, 12:16].min()


def test_semi_transparent_edge_keeps_its_alpha():
    src, parts, hints, sets = body_and_arm()
    src[10:50, 49, 3] = 120
    own = ownership.build(src, parts, hints, sets)
    assert (own["visible"]["body"][35:50, 49] == 120).all()
    total = sum(v.astype(int) for v in own["visible"].values())
    assert (total == np.where(own["owner"] >= 0, src[..., 3], 0)).all()


def test_no_layers_means_unknown_amodal_and_polygon_ownership():
    src, parts, hints, _ = body_and_arm()
    own = ownership.from_masks(src, parts, hints)
    assert all(a is None for a in own["amodal"].values())
    assert (own["owner"][20:30, 10:50] == own["names"].index("arm")).all()
    assert (own["repair"]["body"][20:30, 10:50] == 255).all()


def test_k60_strings_under_the_hand_polygon_belong_to_the_guitar():
    """手的多邊形蓋到手指之間的琴弦：吉他圖層在那裡畫對了、手的圖層沒蓋到，像素歸吉他，手的圖層不帶著它們動。"""
    src = canvas()
    paint(src, slice(30, 45), slice(10, 50), YELLOW)
    paint(src, slice(25, 45), slice(22, 28), BLUE)
    parts = [{"name": "guitar", "z": 2}, {"name": "arm", "z": 3}]
    hints = {"guitar": rect(60, 60, slice(30, 45), slice(10, 50)), "arm": rect(60, 60, slice(25, 45), slice(20, 30))}
    layers = {"objects": layer(60, 60, slice(30, 45), slice(10, 50), YELLOW, 0.5),
              "handwear": layer(60, 60, slice(25, 45), slice(22, 28), BLUE, 0.3)}
    own = ownership.build(src, parts, hints, [(7, layers)])
    g, a = own["names"].index("guitar"), own["names"].index("arm")
    strings = rect(60, 60, slice(30, 45), slice(20, 22)) | rect(60, 60, slice(30, 45), slice(28, 30))
    assert (own["owner"][strings] == g).all()
    assert not (own["visible"]["arm"][strings] > 0).any()
    assert own["moved"]["guitar"] == strings.sum()


def test_a_layer_that_copied_the_occluder_does_not_win_those_pixels():
    """鞋子圖層把裙子的蕾絲白點也畫了進去：白點和原圖相符，但不是鞋子的材質，不能因此改判給鞋子。"""
    src = canvas()
    paint(src, slice(30, 55), slice(10, 50), BROWN)
    paint(src, slice(25, 32), slice(5, 55), RED)
    specks = np.zeros((60, 60), bool)
    specks[30:32, 12:48:4] = True
    src[specks, :3], src[specks, 3] = WHITE, 255
    shoe = canvas()
    paint(shoe, slice(30, 55), slice(10, 50), BROWN)
    shoe[specks, :3] = WHITE
    d = np.where(shoe[..., 3] > 0, 0.6, 1).astype(np.float32)
    layers = {"footwear": (shoe, d), "bottomwear": layer(60, 60, slice(25, 30), slice(5, 55), RED, 0.4)}
    parts = [{"name": "leg", "z": 1}, {"name": "skirt", "z": 2}]
    hints = {"leg": rect(60, 60, slice(30, 55), slice(10, 50)), "skirt": rect(60, 60, slice(25, 32), slice(5, 55))}
    own = ownership.build(src, parts, hints, [(7, layers)])
    assert not (own["owner"][specks] == own["names"].index("leg")).any()


def test_occluder_tips_inside_the_part_polygon_go_to_the_occluder():
    """腳的多邊形包住了蕾絲尖端、鞋子圖層也把白點畫了進去：多邊形與圖層都說是腳，但邊緣上不像腳的內部、像緊鄰的裙子，歸裙子。"""
    src = canvas()
    paint(src, slice(30, 55), slice(10, 50), BROWN)
    paint(src, slice(22, 30), slice(5, 55), WHITE)  # 裙子的蕾絲邊
    specks = np.zeros((60, 60), bool)
    specks[30:32, 12:48:4] = True
    src[specks, :3] = WHITE
    shoe = canvas()
    paint(shoe, slice(28, 55), slice(10, 50), BROWN)
    shoe[specks, :3] = WHITE
    layers = {"footwear": (shoe, np.where(shoe[..., 3] > 0, 0.6, 1).astype(np.float32)),
              "bottomwear": layer(60, 60, slice(22, 30), slice(5, 55), WHITE, 0.4)}
    parts = [{"name": "leg", "z": 1}, {"name": "skirt", "z": 2}]
    hints = {"leg": rect(60, 60, slice(30, 55), slice(10, 50)), "skirt": rect(60, 60, slice(22, 30), slice(5, 55))}
    own = ownership.build(src, parts, hints, [(7, layers)])
    assert (own["owner"][specks] == own["names"].index("skirt")).all()
    assert (own["repair"]["leg"][specks] > 0).all()  # 腳在那裡要補
    assert (own["owner"][40:50, 15:45] == own["names"].index("leg")).all()  # 腳的內部不受影響


def test_pixels_seen_through_occluder_holes_go_to_the_occluder():
    """鏤空蕾絲的孔裡看得到後面的腳（被蕾絲陰影壓暗）：這些小點留在腳的圖層上會變成一圈點狀殘留。
    被前面部件包圍的極小像素島歸前面的部件（看起來就是蕾絲的孔），腳在那裡由補圖接手；較大的露出區塊不動。"""
    src = canvas()
    paint(src, slice(30, 55), slice(10, 50), BROWN)
    paint(src, slice(25, 40), slice(5, 55), WHITE)  # 蕾絲擋住腳的上半
    holes = np.zeros((60, 60), bool)
    holes[30:32, 14:46:6] = True  # 2x1 的孔
    big = rect(60, 60, slice(33, 38), slice(20, 28))  # 一塊較大的露出區
    src[holes | big, :3] = (90, 45, 15)  # 透過孔看到的、被壓暗的腳
    shoe = canvas()
    paint(shoe, slice(25, 55), slice(10, 50), BROWN)
    layers = {"footwear": (shoe, np.where(shoe[..., 3] > 0, 0.6, 1).astype(np.float32)),
              "bottomwear": layer(60, 60, slice(25, 40), slice(5, 55), WHITE, 0.4)}
    parts = [{"name": "leg", "z": 1}, {"name": "skirt", "z": 2}]
    hints = {"leg": rect(60, 60, slice(30, 55), slice(10, 50)), "skirt": rect(60, 60, slice(25, 40), slice(5, 55))}
    src[holes | big, :3] = BROWN  # 先用和圖層相符的顏色（被認得的腳）：結果仍要把孔給裙子
    own = ownership.build(src, parts, hints, [(7, layers)])
    skirt, leg = own["names"].index("skirt"), own["names"].index("leg")
    assert (own["owner"][holes] == skirt).all()
    assert (own["repair"]["leg"][holes] > 0).all()
    assert (own["owner"][big] == leg).all()


def legs_scene(leg_r_poly, touching=False):
    """兩條腿共用 legwear 圖層，被裙子擋住上半。leg_r 的多邊形可能畫歪、蓋到左腳。"""
    src = canvas(60, 80)
    paint(src, slice(30, 58), slice(15, 35), BROWN)
    paint(src, slice(30, 58), slice(35 if touching else 45, 65), BROWN)
    paint(src, slice(10, 40), slice(5, 75), RED)
    legs = canvas(60, 80)
    paint(legs, slice(20, 58), slice(15, 35), BROWN)
    paint(legs, slice(20, 58), slice(35 if touching else 45, 65), BROWN)
    layers = {"legwear": (legs, np.where(legs[..., 3] > 0, 0.6, 1).astype(np.float32)),
              "bottomwear": layer(60, 80, slice(10, 40), slice(5, 75), RED, 0.3)}
    parts = [{"name": "leg_l", "z": 1}, {"name": "leg_r", "z": 2}, {"name": "skirt", "z": 3}]
    hints = {"leg_l": rect(60, 80, slice(30, 58), slice(12, 38)), "leg_r": leg_r_poly, "skirt": rect(60, 80, slice(10, 40), slice(5, 75))}
    return src, parts, hints, [(7, layers)]


def test_left_and_right_share_a_layer_and_split_it_by_position():
    """K-59：leg_r 的多邊形畫歪、蓋住大半個左腳（z 又比較高），左腳只剩一點點看得見的提示。
    成對的 _l／_r 共用圖層，依區塊靠近哪個多邊形的中心分左右，每隻腳只拿自己那一塊。"""
    src, parts, hints, sets = legs_scene(rect(60, 80, slice(30, 58), slice(20, 68)))
    own = ownership.build(src, parts, hints, sets)
    ll, lr = own["names"].index("leg_l"), own["names"].index("leg_r")
    assert (own["owner"][45:58, 15:35] == ll).all() and (own["owner"][45:58, 45:65] == lr).all()
    assert (own["repair"]["leg_l"][20:30, 15:35] > 0).all() and not (own["repair"]["leg_l"][:, 40:] > 0).any()
    assert (own["repair"]["leg_r"][20:30, 45:65] > 0).all() and not (own["repair"]["leg_r"][:, :40] > 0).any()


def test_crossed_legs_are_split_by_their_own_visible_pixels_not_a_straight_line():
    """交叉的兩條腿（一條斜著擋在另一條前面）黏成一塊：兩邊都看得到不少，就依各自看得見的像素分，不沿中垂線切出直線。"""
    src = canvas(60, 80)
    legs = canvas(60, 80)
    for img in (src, legs):
        for y in range(20, 58):  # 左腿往右下斜、右腿直立，下半段交疊
            x0 = 15 + (y - 20) // 2
            paint(img, slice(y, y + 1), slice(x0, x0 + 18), BROWN)
        paint(img, slice(20, 58), slice(40, 56), BROWN)
    layers = {"legwear": (legs, np.where(legs[..., 3] > 0, 0.6, 1).astype(np.float32))}
    parts = [{"name": "leg_l", "z": 1}, {"name": "leg_r", "z": 2}]
    lpoly = np.zeros((60, 80), bool)
    for y in range(20, 58):
        lpoly[y, 15 + (y - 20) // 2: 15 + (y - 20) // 2 + 18] = True
    rpoly = rect(60, 80, slice(20, 58), slice(40, 56))
    own = ownership.build(src, parts, {"leg_l": lpoly & ~rpoly, "leg_r": rpoly}, [(7, layers)])
    ll = own["names"].index("leg_l")
    left_only = lpoly & ~rpoly & (src[..., 3] > 0)
    assert (own["owner"][left_only] == ll).mean() > 0.97


def test_touching_legs_are_split_along_the_line_between_their_centres():
    src, parts, hints, sets = legs_scene(rect(60, 80, slice(30, 58), slice(38, 68)), touching=True)
    own = ownership.build(src, parts, hints, sets)
    ll, lr = own["names"].index("leg_l"), own["names"].index("leg_r")
    assert (own["owner"][45:58, 15:30] == ll).all() and (own["owner"][45:58, 42:65] == lr).all()
    assert not ((own["repair"]["leg_l"] > 0) & (own["repair"]["leg_r"] > 0)).any()


def test_stray_strokes_hanging_on_a_thin_line_are_not_part_of_the_amodal():
    """圖層在被擋住的地方留了幾段描邊弧線，只靠 1px 細線連到部件：不算完整輪廓，不會被補進部件。"""
    src, parts, hints, sets = body_and_arm()
    topwear = sets[0][1]["topwear"][0]
    topwear[50:58, :, :] = 0
    topwear[50:55, 30:31] = (*RED, 255)  # 1px 細線往下連
    topwear[55:57, 25:45] = (*RED, 255)  # 一段 2px 的弧線
    paint(src, slice(50, 58), slice(5, 55), BLUE)  # 原圖那裡被手臂（藍）擋住
    hints["arm"] = hints["arm"] | rect(60, 60, slice(50, 58), slice(5, 55))
    sets[0][1]["handwear"][0][50:58, 5:55] = (*BLUE, 255)
    own = ownership.build(src, parts, hints, sets)
    assert not (own["amodal"]["body"][55:57, 25:45] > 0).any()
    assert (own["amodal"]["body"][20:30, 10:50] > 0).all()  # 主體被擋住的部分照樣在


def test_fallback_range_is_the_v121_definition_not_the_amodal():
    """沒有採用圖層候選時，原有引擎只在多邊形內被擋住的地方補（v1.2.1），不拿完整輪廓去補（範圍變大會補得更差）。"""
    src, parts, hints, sets = body_and_arm(body_hint=slice(10, 40))
    own = ownership.build(src, parts, hints, sets)
    fb = own["fallback"]["body"]
    assert fb[20:30, 10:50].all()                     # 多邊形內被手臂擋住的地方
    assert not fb[40:50, 10:50][~(own["owner"][40:50, 10:50] == 0)].any()
    assert (own["repair"]["body"][20:30, 10:50] > 0).all() and (own["amodal"]["body"][40:50, 10:50] > 0).all()


def test_thin_notch_in_the_layer_is_closed_in_amodal_and_candidate():
    """（取代 D-82）圖層在被擋住的地方留了一道窄縫：完整輪廓要封起來、候選圖在縫裡要有內容，否則上層一動就露出一道縫。"""
    src, parts, hints, sets = body_and_arm()
    topwear = sets[0][1]["topwear"][0]
    topwear[20:30, 29:32, 3] = 0  # 3px 寬的縫，正好在被手臂擋住的地方
    own = ownership.build(src, parts, hints, sets)
    assert (own["amodal"]["body"][20:30, 29:32] > 0).all()
    assert (own["repair"]["body"][20:30, 29:32] > 0).all()
    cand = own["seeds"][42]["candidate"]("body")
    assert (cand[20:30, 29:32, 3] > 128).all()
    assert np.abs(cand[20:30, 29:32, :3].astype(int) - RED).max() < 30


def test_foreign_and_resynthesis_use_only_the_part_material():
    rgb = np.zeros((40, 40, 3), np.uint8)
    rgb[:, :] = BROWN
    rgb[:, ::4] = (90, 40, 10)  # 條紋紋理
    fill = rect(40, 40, slice(15, 25), slice(15, 25))
    rgb[fill] = (230, 180, 160)  # 補圖候選在這裡畫了一塊膚色
    source = ~fill
    pal = material.palette(rgb, source)
    assert material.foreign(rgb, fill, pal)[fill].all()
    assert not material.foreign(rgb, source, pal)[source].any()
    out = material.resynthesize(rgb, fill, source)
    assert out is not None and not material.foreign(out, fill, pal)[fill].any()
    assert (out[source] == rgb[source]).all()


def test_foreign_without_enough_samples_has_no_opinion():
    rgb = np.zeros((10, 10, 3), np.uint8)
    assert material.palette(rgb, rect(10, 10, slice(0, 2), slice(0, 2))) is None
    assert not material.foreign(rgb, np.ones((10, 10), bool), None).any()


SKIN, DARK_SKIN = (240, 200, 170), (200, 150, 120)


def face_scene(extra_parts=(), extra_hints=None, extra_layers=None, edit=None):
    """80×80：後髮（背層，z0，棕色）在頭（z1，膚色，y20..60、x20..60）後面，後髮圖層連臉後面都畫成棕色。
    臉上有一塊和後髮同色的深色妝（眼眶，y30..38、x28..36），臉的圖層蓋著整張臉，但眼眶畫成別的顏色。"""
    src = canvas(80, 80)
    paint(src, slice(5, 75), slice(5, 75), BROWN)
    paint(src, slice(20, 60), slice(20, 60), SKIN)
    paint(src, slice(30, 38), slice(28, 36), BROWN)
    face = canvas(80, 80)
    paint(face, slice(20, 60), slice(20, 60), SKIN)
    paint(face, slice(30, 38), slice(28, 36), DARK_SKIN)
    if edit:
        edit(src, face)
    layers = {"back hair": layer(80, 80, slice(5, 75), slice(5, 75), BROWN, 0.9),
              "face": (face, np.where(face[..., 3] > 0, 0.5, 1).astype(np.float32)), **(extra_layers or {})}
    parts = [{"name": "hair_back", "z": 0, "role": "hair"}, {"name": "head", "z": 1}, *extra_parts]
    hints = {"hair_back": rect(80, 80, slice(5, 75), slice(5, 75)), "head": rect(80, 80, slice(20, 60), slice(20, 60)),
             **(extra_hints or {})}
    return src, ownership.build(src, parts, hints, [(7, layers)])


def test_face_features_enclosed_by_the_head_do_not_go_to_the_back_hair():
    """臉上和後髮同色的深色妝（眼眶、嘴）被頭包住、頭的圖層也蓋著：屬於頭，後髮在那裡不含臉部像素（由補圖接手）。
    v1.4.1 的角色為此多拆一個五官部件繞過。"""
    src, own = face_scene()
    head, hair = own["names"].index("head"), own["names"].index("hair_back")
    eye = rect(80, 80, slice(30, 38), slice(28, 36))
    assert (own["owner"][eye] == head).all()
    assert not (own["visible"]["hair_back"][20:60, 20:60] > 0).any()   # 後髮看得見的範圍不含臉上任何像素
    assert (own["repair"]["hair_back"][eye] > 0).all()                 # 後髮在臉後面是補圖範圍
    assert not own["unknown"][eye].any()
    assert (own["owner"][5:20, 5:75] == hair).all()                    # 頭外面的後髮不受影響


def test_back_hair_at_the_edge_of_the_face_stays_back_hair():
    """頭的多邊形與臉的圖層都多蓋到的後髮（髮際線）：一側連著外面的後髮，沒有被頭包住，仍歸後髮。"""
    strip = rect(80, 80, slice(20, 60), slice(54, 60))

    def edit(src, face):
        paint(src, slice(20, 60), slice(54, 60), BROWN)
        paint(face, slice(20, 60), slice(54, 60), DARK_SKIN)
    src, own = face_scene(edit=edit)
    assert (own["owner"][strip] == own["names"].index("hair_back")).all()


def test_part_in_front_of_the_face_keeps_its_pixels_inside_the_head():
    """真的蓋在臉前面的部件（z 在頭之上：前髮、手、飾品）仍然分開：臉中間、被頭整圈包住的一塊也是它的，不因為在頭裡面就歸頭；
    臉上的深色妝照樣歸頭。"""
    patch = rect(80, 80, slice(44, 52), slice(40, 50))

    def edit(src, face):
        paint(src, slice(44, 52), slice(40, 50), BLUE)
        paint(face, slice(44, 52), slice(40, 50), SKIN)   # 臉的圖層畫的是它底下的皮膚
    src, own = face_scene(extra_parts=[{"name": "charm", "z": 2}], extra_hints={"charm": rect(80, 80, slice(44, 50), slice(40, 50))},
                          extra_layers={"earwear": layer(80, 80, slice(44, 52), slice(40, 50), BLUE, 0.2)}, edit=edit)
    assert (own["owner"][patch] == own["names"].index("charm")).all()   # 含多邊形沒畫到的兩列
    assert (own["owner"][30:38, 28:36] == own["names"].index("head")).all()
    assert not (own["visible"]["hair_back"][20:60, 20:60] > 0).any()
