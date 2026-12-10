"""人工補畫素材包（manual_kit.py）：與原圖同座標、可見像素不變、要畫的範圍正確、部件不再需要人工時素材包移除。"""
import numpy as np
from PIL import Image

from character_to_spine import manual_kit


def setup(tmp_path):
    wd = tmp_path / "w"
    (wd / "masks").mkdir(parents=True)
    src = np.zeros((80, 60, 4), np.uint8)
    src[20:60, 10:50] = (200, 40, 40, 255)
    src[30:40, 5:55] = (40, 60, 200, 255)  # 前面的部件擋住一條
    Image.fromarray(src).save(wd / "source_rgba.png")
    vis = np.zeros((80, 60), np.uint8)
    vis[20:60, 10:50] = 255
    vis[30:40] = 0
    rep = np.zeros((80, 60), np.uint8)
    rep[30:40, 10:50] = 255
    Image.fromarray(vis).save(wd / "masks" / "body.visible.png")
    Image.fromarray(rep).save(wd / "masks" / "body.repair.png")
    Image.fromarray(np.maximum(vis, rep)).save(wd / "masks" / "body.amodal.png")
    return wd, src


def test_kit_is_pixel_exact_and_explains_how_to_put_it_back(tmp_path):
    wd, src = setup(tmp_path)
    entries = [{"name": "body", "status": "needs_manual", "reason": "被遮擋面積超過上限"}]
    out = manual_kit.write(wd, entries, [60, 80], tmp_path / "o", {"parts": {}})
    d = wd / "manual" / "body"
    assert out == {"body": str(d)}
    for f in ("source_crop.png", "visible.png", "repair_mask.png", "amodal_outline.png", "README.md"):
        assert (d / f).exists(), f
    readme = (d / "README.md").read_text(encoding="utf-8")
    x0, y0 = 0, 0  # 部件四周留白 24px 會超出畫布左上：裁切框從 0 開始
    assert "x=0" in readme and "--replace body=" in readme
    crop = np.array(Image.open(d / "source_crop.png"))
    assert (crop == src[y0:y0 + crop.shape[0], x0:x0 + crop.shape[1]]).all()
    mask = np.array(Image.open(d / "repair_mask.png"))
    assert mask[30:40, 10:50].all() and not mask[20:30].any()
    vis = np.array(Image.open(d / "visible.png"))
    assert (vis[30:40, ..., 3] == 0).all() and (vis[20:30, 10:50] == src[20:30, 10:50]).all()


def test_kit_is_removed_when_the_part_no_longer_needs_manual_work(tmp_path):
    wd, _ = setup(tmp_path)
    manual_kit.write(wd, [{"name": "body", "status": "needs_manual"}], [60, 80], tmp_path / "o", {"parts": {}})
    manual_kit.write(wd, [{"name": "body", "status": "st_repaired"}], [60, 80], tmp_path / "o", {"parts": {}})
    assert not (wd / "manual" / "body").exists()


def test_cleanup_keeps_files_the_artist_saved_in_the_kit(tmp_path):
    """素材包 README 叫美術在資料夾裡工作：不再需要人工時只刪素材包自己的檔，美術的工作檔與資料夾留著。"""
    wd, _ = setup(tmp_path)
    manual_kit.write(wd, [{"name": "body", "status": "needs_manual"}], [60, 80], tmp_path / "o", {"parts": {}})
    psd = wd / "manual" / "body" / "body.psd"
    psd.write_bytes(b"artist work")
    manual_kit.write(wd, [{"name": "body", "status": "replaced"}], [60, 80], tmp_path / "o", {"parts": {}})
    assert psd.read_bytes() == b"artist work"
    assert [p.name for p in psd.parent.iterdir()] == ["body.psd"]
