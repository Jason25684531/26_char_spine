"""v1.5.2_v2 tasks 1.1／1.2：美術計分表（逐圖層量測、並列審查判定、兩版比較）。"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import art_scorecard  # noqa: E402

W = H = 64


def _block(boxes, alpha=255):
    a = np.zeros((H, W, 4), np.uint8)
    for x, y, w, h in boxes:
        a[y:y + h, x:x + w] = (200, 100, 50, alpha)
    return a


def _char(d, layers):
    """在 d 建一個角色資料夾：layers = {部件: RGBA 陣列}，z 依給的順序。"""
    (d / "layers").mkdir(parents=True)
    Image.fromarray(np.zeros((H, W, 4), np.uint8)).save(d / "source_rgba.png")
    for n, a in layers.items():
        Image.fromarray(a).save(d / "layers" / f"{n}.png")
    meta = {"parts": [{"name": n, "file": f"layers/{n}.png", "z": z, "x": 0, "y": 0} for z, n in enumerate(layers)]}
    (d / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")


def _fx():
    a = np.zeros((H, W, 4), np.uint8)
    a[5, 5, 3] = a[5, 6, 3] = 9  # 只有兩個幾乎透明的像素
    return a


def _root(tmp_path, head_extra=(50, 50, 3, 3)):
    root = tmp_path / "chars"
    _char(root / "G" / "c1", {"body": _block([(10, 10, 20, 20)]),
                              "head": _block([(5, 30, 30, 20), head_extra]),
                              "fx": _fx()})
    _char(root / "G" / "c2", {"body": _block([(0, 0, 40, 40)])})
    return root


def _tree(d):
    return {p.relative_to(d).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(Path(d).rglob("*")) if p.is_file()}


def _rows(doc):
    return {(r["character"], r["part"]): r for r in doc["layers"]}


def test_measures_empty_layer_and_detached_piece(tmp_path):
    root = _root(tmp_path)
    out = tmp_path / "out" / "card.json"
    assert art_scorecard.main([str(root), "--out", str(out)]) == 0
    rows = _rows(json.loads(out.read_text(encoding="utf-8")))

    assert len(rows) == 4
    fx = rows[("G/c1", "fx")]
    assert fx["opaque_px"] == 0 and fx["empty"] is True
    head = rows[("G/c1", "head")]
    assert (head["opaque_px"], head["empty"], head["detached_count"], head["detached_px"]) == (609, False, 1, 9)
    body = rows[("G/c1", "body")]
    assert (body["detached_count"], body["detached_px"], body["hard_edge"]) == (0, 0, 1.0)
    assert "fx" in out.with_suffix(".md").read_text(encoding="utf-8")


def test_empty_layer_uses_the_product_definition(tmp_path):
    """空圖層和產品（cleanliness.empty）同一個定義：40% 不透明的影子有內容，只有幾個幾乎透明的點才算空。"""
    root = tmp_path / "chars"
    _char(root / "c", {"body": _block([(0, 0, 40, 40)]), "shadow": _block([(5, 50, 40, 8)], alpha=100), "fx": _fx()})
    out = tmp_path / "card.json"
    assert art_scorecard.main([str(root), "--out", str(out)]) == 0
    rows = _rows(json.loads(out.read_text(encoding="utf-8")))
    assert rows[("c", "shadow")]["empty"] is False and rows[("c", "fx")]["empty"] is True


def test_review_verdicts_side_by_side_with_missing_parts(tmp_path):
    root = _root(tmp_path)
    review = tmp_path / "REVIEW.json"
    review.write_text(json.dumps({"characters": {
        "G/c1": {"parts": {"head": {"layer_quality": "FAIL"}, "body": {"layer_quality": "PASS"},
                           "tail": {"layer_quality": "FAIL"}}}}}), encoding="utf-8")
    out = tmp_path / "card.json"
    assert art_scorecard.main([str(root), "--review", str(review), "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    rows = _rows(doc)

    assert rows[("G/c1", "head")]["verdict"] == "FAIL"
    assert rows[("G/c2", "body")]["verdict"] is None
    assert doc["review"]["missing"] == ["G/c1/tail"]
    assert doc["review"]["groups"]["FAIL"]["detached_px"]["max"] == 9
    assert doc["review"]["groups"]["PASS"]["detached_px"]["max"] == 0


def test_rerun_is_identical_and_input_untouched(tmp_path):
    root = _root(tmp_path)
    before = _tree(root)
    a, b = tmp_path / "a" / "card.json", tmp_path / "b" / "card.json"
    assert art_scorecard.main([str(root), "--out", str(a)]) == 0
    assert art_scorecard.main([str(root), "--out", str(b)]) == 0

    assert _tree(root) == before
    for suffix in (".json", ".md"):
        text = a.with_suffix(suffix).read_text(encoding="utf-8")
        assert text == b.with_suffix(suffix).read_text(encoding="utf-8")
        assert str(tmp_path) not in text and tmp_path.as_posix() not in text


def test_compare_lists_only_the_changed_part(tmp_path):
    old = _root(tmp_path)
    new = tmp_path / "new"
    shutil.copytree(old, new)
    Image.fromarray(_block([(5, 30, 30, 20)])).save(new / "G" / "c1" / "layers" / "head.png")  # 拿掉離體塊
    out = tmp_path / "cmp.json"
    assert art_scorecard.main(["--compare", str(old), str(new), "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))

    assert [(c["character"], c["part"]) for c in doc["changed"]] == [("G/c1", "head")]
    assert doc["changed"][0]["verdict"] == {"empty": "same", "detached_count": "better", "detached_px": "better"}
    assert sorted(doc["unchanged"]) == ["G/c1/body", "G/c1/fx", "G/c2/body"]
    assert doc["added"] == [] and doc["removed"] == [] and doc["worse"] is False


def test_compare_bigger_detached_area_exits_nonzero(tmp_path):
    old = _root(tmp_path)
    new = _root(tmp_path / "v2", head_extra=(50, 50, 6, 6))
    out = tmp_path / "cmp.json"
    assert art_scorecard.main(["--compare", str(old), str(new), "--out", str(out)]) != 0
    doc = json.loads(out.read_text(encoding="utf-8"))

    assert doc["changed"][0]["verdict"]["detached_px"] == "worse"
    assert doc["worse"] is True


def test_compare_empty_layer_disappearing_is_better(tmp_path):
    old = _root(tmp_path)
    new = tmp_path / "new"
    shutil.copytree(old, new)
    (new / "G" / "c1" / "layers" / "fx.png").unlink()
    meta = json.loads((new / "G" / "c1" / "metadata.json").read_text(encoding="utf-8"))
    meta["parts"] = [e for e in meta["parts"] if e["name"] != "fx"]
    (new / "G" / "c1" / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    out = tmp_path / "cmp.json"
    assert art_scorecard.main(["--compare", str(old), str(new), "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))

    assert [(r["character"], r["part"], r["verdict"]) for r in doc["removed"]] == [("G/c1", "fx", "better")]
    assert doc["changed"] == []
