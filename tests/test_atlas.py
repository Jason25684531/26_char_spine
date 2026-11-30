import hashlib

import numpy as np
from PIL import Image

from character_to_spine import atlas


def _make(spine, sizes, seed=0):
    rng = np.random.default_rng(seed)
    (spine / "images").mkdir(parents=True)
    names = []
    for i, (w, h) in enumerate(sizes):
        a = rng.integers(0, 256, (h, w, 4), dtype=np.uint8)
        a[: h // 3, :, 3] = 0  # 一部分完全透明
        Image.fromarray(a, "RGBA").save(spine / "images" / f"p{i}.png")
        names.append(f"p{i}")
    return names


def _digest(d):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir())}


def _check_roundtrip(spine, names):
    regions = atlas.read(spine / "character.atlas")
    assert sorted(regions) == sorted(names)
    for n in names:
        src = np.asarray(Image.open(spine / "images" / f"{n}.png").convert("RGBA")).astype(int)
        r = regions[n]
        assert r["size"] == (src.shape[1], src.shape[0])
        x, y = r["xy"]
        page = np.asarray(Image.open(spine / r["page"]).convert("RGBA")).astype(int)
        got = page[y:y + src.shape[0], x:x + src.shape[1]]
        assert (got[..., 3] == src[..., 3]).all()
        a = src[..., 3]
        vis = a > 0
        # 預乘後還原：8 位元量化造成的顏色誤差按 alpha 縮放後 ≤ 1/255（alpha 很低時原色本來就看不見）
        restored = np.where(vis[..., None], got[..., :3] * 255.0 / np.maximum(a, 1)[..., None], 0)
        err = np.abs(restored - src[..., :3]) * a[..., None] / 255.0
        assert err[vis].max() <= 1.0
        # alpha = 255 的像素完全不變
        assert (got[a == 255][..., :3] == src[a == 255][..., :3]).all()


def test_single_page_roundtrip_and_images_untouched(tmp_path):
    spine = tmp_path / "人物 拷贝" / "spine"
    names = _make(spine, [(37, 50), (120, 20), (8, 8), (64, 90)])
    before = _digest(spine / "images")
    out = atlas.pack(spine, names)
    assert out["pages"] == [str(spine / "character.png")]
    assert _digest(spine / "images") == before
    text = (spine / "character.atlas").read_text(encoding="utf-8")
    assert "rotate: false" in text and "offset: 0, 0" in text and "\ncharacter.png\n" in text
    _check_roundtrip(spine, names)


def test_multi_page(tmp_path, monkeypatch):
    monkeypatch.setattr(atlas, "MAX_PAGE", 128)
    spine = tmp_path / "转场2" / "spine"
    names = _make(spine, [(100, 100), (100, 100), (60, 30), (100, 100)], seed=1)
    out = atlas.pack(spine, names)
    assert len(out["pages"]) >= 3
    regions = atlas.read(spine / "character.atlas")
    assert {r["page"] for r in regions.values()} == {p.split("\\")[-1].split("/")[-1] for p in out["pages"]}
    _check_roundtrip(spine, names)


def test_regions_do_not_overlap_and_have_gutter(tmp_path):
    spine = tmp_path / "预中奖" / "spine"
    names = _make(spine, [(30, 30)] * 12, seed=2)
    atlas.pack(spine, names)
    boxes = [(r["xy"][0] - 2, r["xy"][1] - 2, r["xy"][0] + r["size"][0] + 2, r["xy"][1] + r["size"][1] + 2)
             for r in atlas.read(spine / "character.atlas").values()]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
