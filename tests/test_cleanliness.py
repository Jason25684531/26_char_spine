"""spec（skill-v1-4-0-exposure-driven-pipeline）：layer-cleanliness"""
import numpy as np

from character_to_spine import cleanliness


def _blob(h=80, w=80):
    a = np.zeros((h, w), bool)
    a[20:60, 20:60] = True
    return a


def _rgba(mask, color=(200, 60, 60)):
    out = np.zeros(mask.shape + (4,), np.uint8)
    out[mask] = (*color, 255)
    return out


def test_measure_counts_islands_and_holes():
    mask = _blob()
    for y, x in ((5, 5), (5, 70), (70, 5)):  # 三個碎點
        mask[y:y + 2, x:x + 2] = True
    mask[30:32, 30:32] = False  # 兩個小洞
    mask[45:47, 45:47] = False
    m = cleanliness.measure(_rgba(mask))
    assert m["islands"] == 3 and m["pinholes"] == 2


def test_two_large_pieces_are_not_islands():
    mask = np.zeros((80, 160), bool)
    mask[20:60, 10:60] = True
    mask[20:60, 100:150] = True  # 被頭分成左右兩邊的後髮
    assert cleanliness.measure(_rgba(mask))["islands"] == 0


def test_absorb_islands_gives_specks_to_the_nearest_other_part():
    arm, guitar = _blob(), np.zeros((80, 80), bool)
    guitar[60:78, 10:70] = True
    arm[70:72, 40:42] = True  # 手臂的碎點落在吉他裡面
    guitar[70:72, 40:42] = False
    masks = {"arm": arm.copy(), "guitar": guitar.copy()}
    moved = cleanliness.absorb_islands(masks, ["arm", "guitar"])
    assert moved == {"arm": 4}
    assert masks["guitar"][70:72, 40:42].all() and not masks["arm"][70:72, 40:42].any()
    assert (masks["arm"] | masks["guitar"]).sum() == (arm | guitar).sum()  # 沒有像素被丟掉
    assert cleanliness.absorb_islands(masks, ["arm", "guitar"]) == {}  # 再跑一次不會再動


HAIR, SKIN = (70, 40, 20), (240, 200, 170)


def _rgb(*painted):
    """[(遮罩, 顏色)] 依序塗上的原圖 RGB。"""
    rgb = np.zeros(painted[0][0].shape + (3,), np.uint8)
    for m, c in painted:
        rgb[m] = c
    return rgb


def test_absorb_islands_moves_a_large_piece_only_when_it_touches_a_part_it_looks_like():
    """spec（v152v2-art-layer-quality）：頭髮圖層的大離體塊緊貼著頭、顏色是膚色（像頭不像頭髮）：歸頭。
    遠離所有部件的膚色大塊不搬（只列報告）。"""
    hair, head = np.zeros((80, 200), bool), np.zeros((80, 200), bool)
    hair[20:60, 10:60] = True
    hair[20:60, 100:140] = True
    hair[20:60, 170:195] = True
    head[10:70, 60:100] = True
    skin = np.zeros_like(hair)
    skin[20:60, 100:140] = skin[20:60, 170:195] = True
    rgb = _rgb((hair, HAIR), (head, SKIN), (skin, SKIN))
    masks = {"hair": hair.copy(), "head": head.copy()}
    touching = np.zeros_like(hair)
    touching[20:60, 100:140] = True
    assert cleanliness.absorb_islands(masks, ["hair", "head"], rgb=rgb) == {"hair": int(touching.sum())}
    assert (masks["hair"] == hair & ~touching).all() and (masks["head"] == head | touching).all()


def test_back_hair_split_by_the_head_keeps_both_pieces():
    """spec（v152v2-art-layer-quality）：後髮被頭隔成左右兩大塊，兩塊都像後髮：都留在後髮。"""
    hair, head = np.zeros((80, 160), bool), np.zeros((80, 160), bool)
    hair[20:60, 10:60] = True
    hair[20:60, 100:150] = True
    head[10:70, 60:100] = True
    masks = {"hair": hair.copy(), "head": head.copy()}
    assert cleanliness.absorb_islands(masks, ["hair", "head"], rgb=_rgb((hair, HAIR), (head, SKIN))) == {}
    assert (masks["hair"] == hair).all()


def test_hair_ring_around_the_face_goes_to_the_hair():
    """spec（v152v2-art-layer-quality）：頭的範圍外圍有一圈頭髮色、被瀏海隔開、緊貼頭髮的大塊：歸頭髮，像素一個都沒少。"""
    head = np.zeros((80, 80), bool)
    head[10:70, 20:60] = True
    bangs = np.zeros((80, 80), bool)
    bangs[24:30, 10:70] = True  # 頭髮在前，把頭的範圍切成上下兩塊
    ring = head.copy()
    ring[24:] = False
    rgb = _rgb((head, SKIN), (bangs, HAIR), (ring, HAIR))
    masks = {"head": head.copy(), "hair": bangs.copy()}
    assert cleanliness.absorb_islands(masks, ["head", "hair"], rgb=rgb) == {"head": int(ring.sum())}
    assert masks["hair"][ring].all() and not masks["head"][ring].any()
    assert ((masks["head"] | masks["hair"]) == (head | bangs)).all()


def test_debleed_recolours_edge_pixels_that_took_the_neighbours_colour():
    """腿的邊緣有一排帶著裙子顏色的像素：換回腿自己的顏色，內部像素不變。"""
    rgb = np.zeros((60, 60, 3), np.uint8)
    leg = np.zeros((60, 60), bool)
    leg[10:50, 10:40] = True
    skirt = np.zeros((60, 60), bool)
    skirt[10:50, 40:55] = True
    rgb[leg], rgb[skirt] = (230, 180, 150), (150, 40, 160)
    rgb[10:50, 38:40] = (190, 110, 155)  # 交界處兩排混色，歸在腿
    before = cleanliness.bleed_ratio(rgb, leg, skirt)
    out = cleanliness.debleed(rgb, leg, skirt)
    assert before > 0.5 and cleanliness.bleed_ratio(out, leg, skirt) < 0.05
    assert np.abs(out[10:50, 38:40].astype(int) - (230, 180, 150)).max() <= 12
    inner = np.zeros((60, 60), bool)
    inner[13:47, 13:35] = True
    assert (out[inner] == rgb[inner]).all()
    assert (out[~leg] == rgb[~leg]).all()


def test_debleed_leaves_a_clean_edge_alone():
    rgb = np.zeros((60, 60, 3), np.uint8)
    leg = np.zeros((60, 60), bool)
    leg[10:50, 10:40] = True
    skirt = np.zeros((60, 60), bool)
    skirt[10:50, 40:55] = True
    rgb[leg], rgb[skirt] = (230, 180, 150), (150, 40, 160)
    assert cleanliness.bleed_ratio(rgb, leg, skirt) == 0
    assert (cleanliness.debleed(rgb, leg, skirt) == rgb).all()


def test_fringe_is_the_average_soft_edge_width():
    mask = _blob()
    hard = _rgba(mask)
    soft = hard.copy()
    ring = np.zeros_like(mask)
    ring[16:64, 16:64] = True
    ring &= ~mask
    soft[ring] = (200, 60, 60, 90)  # 外面多一圈 4px 的半透明
    assert cleanliness.measure(hard)["fringe_px"] == 0
    assert 3 <= cleanliness.measure(soft)["fringe_px"] <= 5


def test_problems_names_the_part_and_the_measure():
    bad = {"islands": 9, "pinholes": 0, "fringe_px": 0.0, "bleed": 0.0}
    assert cleanliness.problems("arm_l", {"islands": 2, "pinholes": 2, "fringe_px": 3.5, "bleed": 0.1}) == []  # 剛好在門檻上
    out = cleanliness.problems("arm_l", bad)
    assert out and "arm_l" in out[0] and "零碎小島" in out[0]
    assert cleanliness.problems("arm_l", {"islands": 0, "pinholes": 0, "fringe_px": 0.0, "bleed": 0.0}) == []


def test_absorb_islands_uses_what_is_visible_when_part_ranges_overlap():
    """後髮的範圍整個墊在身體後面：手臂落在身體上的碎點要歸給身體（看得見的鄰居），不是歸給壓在底下的後髮。"""
    hair = np.zeros((80, 80), bool)
    hair[5:75, 5:75] = True  # 最後面，範圍涵蓋身體
    body = _blob()
    arm = np.zeros((80, 80), bool)
    arm[62:78, 20:60] = True
    arm[40:42, 40:42] = True  # 碎點在身體中間
    masks = {"hair": hair.copy(), "body": body.copy(), "arm": arm.copy()}
    assert cleanliness.absorb_islands(masks, ["hair", "body", "arm"]) == {"arm": 4}
    assert masks["body"][40:42, 40:42].all() and not masks["arm"][40:42, 40:42].any()


def test_gaps_that_are_transparent_in_the_source_are_not_pinholes():
    mask = _blob()
    mask[30:32, 30:32] = False  # 捲髮之間本來就看得到背景
    source_fg = np.ones(mask.shape, bool)
    source_fg[30:32, 30:32] = False
    assert cleanliness.measure(_rgba(mask))["pinholes"] == 1
    assert cleanliness.measure(_rgba(mask), source_fg=source_fg)["pinholes"] == 0


def test_floating_specks_stay_with_their_part():
    """沒有貼著任何部件的小島（飄在旁邊的亮點）不搬給別人。"""
    arm, guitar = _blob(), np.zeros((80, 80), bool)
    guitar[66:78, 10:70] = True
    arm[5:8, 5:8] = True  # 遠離吉他的亮點
    masks = {"arm": arm.copy(), "guitar": guitar.copy()}
    assert cleanliness.absorb_islands(masks, ["arm", "guitar"]) == {}
    assert masks["arm"][5:8, 5:8].all()


def test_islands_are_judged_on_real_pixels_not_on_the_drawn_range():
    """部件範圍畫到背景上時，範圍看起來連在一起；實際像素分開、又貼著別的部件的那一小塊要歸給它。"""
    arm = np.zeros((80, 80), bool)
    arm[20:60, 20:70] = True  # 範圍：一整塊
    fg = np.zeros((80, 80), bool)
    fg[20:60, 20:50] = True  # 手臂實際的像素
    fg[40:42, 60:62] = True  # 另一小塊，中間隔著背景
    guitar = np.zeros((80, 80), bool)
    guitar[42:50, 55:70] = True
    arm &= ~guitar
    fg |= guitar
    masks = {"arm": arm.copy(), "guitar": guitar.copy()}
    assert cleanliness.absorb_islands(masks, ["arm", "guitar"], fg) == {"arm": 4}
    assert masks["guitar"][40:42, 60:62].all()


def test_drop_dust_removes_only_tiny_detached_specks():
    mask = _blob()
    mask[5, 5] = True  # 1 px 碎屑
    mask[70:73, 70:73] = True  # 9 px：不是碎屑
    out = cleanliness.drop_dust(_rgba(mask))
    assert out[5, 5, 3] == 0 and out[71, 71, 3] == 255 and (out[20:60, 20:60, 3] == 255).all()
    clean = _rgba(_blob())
    assert cleanliness.drop_dust(clean) is clean


def test_close_holes_extends_a_part_under_what_covers_it():
    """身體的範圍在吉他弦經過的地方有小洞：補進身體的範圍（變成被遮區），弦移開時才不會露出破洞。"""
    body = _blob()
    body[40:42, 30:35] = False  # 弦蓋住的一小段
    string = np.zeros((80, 80), bool)
    string[40:42, 10:70] = True
    masks = {"body": body.copy(), "string": string.copy()}
    assert cleanliness.close_holes(masks, ["body", "string"]) == {"body": 10}
    assert masks["body"][40:42, 30:35].all() and (masks["string"] == string).all()


def test_close_holes_takes_in_foreground_that_belongs_to_nobody():
    """洞裡是沒有歸給任何部件的前景（證據不足的零星像素）：補進包住它的部件。背景的洞不補。"""
    head = _blob()
    head[30:32, 30:32] = False  # 沒有歸屬的前景
    head[45:47, 45:47] = False  # 原圖本來就透明
    fg = _blob()
    fg[45:47, 45:47] = False
    masks = {"head": head.copy()}
    assert cleanliness.close_holes(masks, ["head"], fg) == {"head": 4}
    assert masks["head"][30:32, 30:32].all() and not masks["head"][45:47, 45:47].any()


def test_fill_pinholes_only_where_allowed():
    mask = _blob()
    mask[30:32, 30:32] = False
    mask[45:47, 45:47] = False
    layer = _rgba(mask)
    allowed = np.zeros(mask.shape, bool)
    allowed[30:32, 30:32] = True
    out = cleanliness.fill_pinholes(layer, allowed)
    assert (out[30:32, 30:32, 3] == 255).all() and np.abs(out[30:32, 30:32, :3].astype(int) - (200, 60, 60)).max() <= 2
    assert (out[45:47, 45:47, 3] == 0).all()
    assert cleanliness.fill_pinholes(layer, np.zeros(mask.shape, bool)) is layer


def test_validate_fails_an_existing_project_with_an_empty_layer(workcopy):
    """spec（v152v2-art-layer-quality）：既有專案的圖層只剩兩個幾乎透明的像素，驗收不通過並指出部件與「空圖層」。"""
    from PIL import Image
    from character_to_spine import load_json
    from character_to_spine.validator import validate
    wd = workcopy("synth_a")
    skin = load_json(wd / "spine" / "character.json")["skins"][0]["attachments"]
    slot, att = next((s, a) for s, atts in skin.items() for a in atts.values())
    path = wd / "spine" / "images" / f"{att.get('path', slot)}.png"
    faint = np.zeros((att["height"], att["width"], 4), np.uint8)
    faint[0, :2] = (255, 255, 255, 9)
    Image.fromarray(faint).save(path)
    check = next(c for c in validate(wd, save=False)["checks"] if c["check"] == "image_references")
    assert check["status"] == "FAIL" and f"{slot} 空圖層" in check["detail"]


def test_close_holes_does_not_cover_what_shows_through_from_behind():
    """洞裡看得到的是後面的部件（鏤空）：不補，否則前面的部件會把它蓋掉。"""
    lace = _blob()
    lace[40:42, 40:42] = False
    shoe = np.zeros((80, 80), bool)
    shoe[30:50, 30:50] = True
    masks = {"shoe": shoe.copy(), "lace": lace.copy()}
    assert cleanliness.close_holes(masks, ["shoe", "lace"]) == {}
    assert not masks["lace"][40:42, 40:42].any()
