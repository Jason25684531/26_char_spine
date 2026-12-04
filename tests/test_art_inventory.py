"""缺陷盤點量測：圖層帶進別的部件的原圖像素要被找到，位置與對方部件正確。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from character_to_spine import load_json

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import art_inventory  # noqa: E402


def test_copied_foreign_finds_arm_pixels_pasted_into_body(workcopy):
    wd = workcopy("synth_a")
    found = lambda: [r for r in art_inventory.measure(wd)[0]
                     if (r["part"], r["kind"], r["other_part"]) == ("body", "copied_foreign", "arm_l")]
    assert found() == []
    # 合成角色：body 是 x 105～195，arm_l（x 72～110）蓋在它前面；x 105～107 是 body 被手臂遮住的區域
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == "body")
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    p = wd / e["file"]
    lay = np.array(Image.open(p).convert("RGBA"))
    lay[185 - e["y"]:276 - e["y"], 105 - e["x"]:108 - e["x"]] = src[185:276, 105:108]
    Image.fromarray(lay).save(p)
    (rec,) = found()
    assert rec["px"] == 3 * 91
    assert rec["bbox"] == [105, 185, 3, 91]
