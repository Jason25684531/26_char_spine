"""輸入邊界（spec security-audit）：專案資料是不受信任的輸入，不能讓寫入越出專案或吃光記憶體。
對外傳送的同意檢查已由既有測試涵蓋（見 docs/acceptance/v1.5.2/security/findings.json 的 S-09）。"""
import json
import os
import shutil
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from character_to_spine import C2SError, inside, load_json, project_lock
from character_to_spine.analyzer import MAX_PIXELS, analyze, load_rgba
from character_to_spine.deliver import deliver
from character_to_spine.image_processor import _read_override


def _link_dir(link, target):
    """Windows 用 junction（不需要系統管理員權限），其他平台用符號連結。"""
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def _png_header_only(path, w, h):
    """宣告 w×h、實際沒有像素資料的 PNG：讀檔頭就知道尺寸，解碼才會配置記憶體。"""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(b"\0" * 16)) + chunk(b"IEND", b""))
    return path


def test_inside_accepts_project_paths_and_rejects_escapes(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    assert inside(root, "layers/head.png") == (root / "layers" / "head.png").resolve()
    for bad in ("../evil.png", "layers/../../evil.png", str(tmp_path / "evil.png")):
        with pytest.raises(C2SError, match="專案資料夾之外"):
            inside(root, bad)


def test_project_with_a_folder_linked_outside_is_refused_before_any_write(tmp_path):
    wd, outside = tmp_path / "proj", tmp_path / "victim"
    wd.mkdir()
    outside.mkdir()
    (outside / "keep.txt").write_text("x", encoding="utf-8")
    _link_dir(wd / "layers", outside)
    with pytest.raises(C2SError, match="layers"):
        with project_lock(wd, "test"):
            (wd / "layers" / "head.png").write_bytes(b"should not happen")
    assert sorted(p.name for p in outside.iterdir()) == ["keep.txt"]
    assert not (wd / ".c2s.lock").exists() or sys.platform != "win32"  # 拒絕後鎖照常釋放


def test_metadata_layer_path_outside_the_project_is_refused(tmp_path):
    wd = tmp_path / "proj"
    wd.mkdir()
    (wd / "metadata.json").write_text(json.dumps({"parts": [{"name": "head", "file": "../../evil.png"}]}), encoding="utf-8")
    with pytest.raises(C2SError, match="evil.png"):
        with project_lock(wd, "test"):
            pass


def test_ordinary_project_still_opens(tmp_path):
    wd = tmp_path / "proj"
    (wd / "layers").mkdir(parents=True)
    (wd / "metadata.json").write_text(json.dumps({"parts": [{"name": "head", "file": "layers/head.png"}]}), encoding="utf-8")
    with project_lock(wd, "test"):
        (wd / "layers" / "head.png").write_bytes(b"ok")


def test_deeply_nested_json_is_a_plain_input_error(tmp_path):
    p = tmp_path / "parts.json"
    p.write_text("[" * 200000 + "]" * 200000, encoding="utf-8")
    with pytest.raises(C2SError) as e:
        load_json(p)
    assert isinstance(e.value, ValueError)  # 既有呼叫端以 ValueError 判定「不是合法的 JSON」


def test_deep_json_sidecar_is_reported_not_crashed(synth, tmp_path):
    img = tmp_path / "hero.png"
    shutil.copy(synth("synth_a")[0], img)
    img.with_suffix(".parts.json").write_text("{\"parts\":" + "[" * 200000, encoding="utf-8")
    r = analyze(img, tmp_path / "wd")
    assert r["status"] == "needs_parts" and r["parts_errors"]


def test_oversized_image_is_refused_before_decoding(tmp_path):
    big = _png_header_only(tmp_path / "big.png", 10000, 10000)
    assert 10000 * 10000 > MAX_PIXELS
    with pytest.raises(C2SError, match="上限"):
        load_rgba(big)


def test_candidate_png_bigger_than_canvas_is_refused_before_decoding(tmp_path):
    big = _png_header_only(tmp_path / "head.png", 10000, 10000)
    with pytest.raises(C2SError, match="比畫布大"):
        _read_override(big, (400, 600))


def test_filename_with_shell_characters_is_processed_as_data(synth, tmp_path):
    img = tmp_path / "a'b;c&d $(x) %PATH%.png"
    shutil.copy(synth("synth_a")[0], img)
    r = analyze(img, tmp_path / "wd")
    assert r["status"] in ("ok", "needs_parts")
    assert np.array(Image.open(tmp_path / "wd" / "source_rgba.png")).shape[2] == 4
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([img.name, "wd"])  # 沒有多出任何指令產生的檔案


def test_deliver_never_copies_from_or_writes_outside_via_atlas_page_names(tmp_path):
    wd = tmp_path / "a" / "b" / "proj"
    (wd / "spine").mkdir(parents=True)
    (tmp_path / "a" / "secret.png").write_bytes(b"secret")
    (wd / "spine" / "character.json").write_text(json.dumps({"skeleton": {}, "animations": {}}), encoding="utf-8")
    (wd / "spine" / "character.atlas").write_text("../../../secret.png\nsize: 1,1\nhead\n  xy: 0, 0\n  size: 1, 1\n",
                                                   encoding="utf-8")
    with pytest.raises(C2SError, match="專案資料夾之外"):
        deliver(wd)
    assert not (tmp_path / "a" / "b" / "secret.png").exists()
    assert not (wd / "deliver").exists() or not any((wd / "deliver").rglob("*"))


def test_redaction_rules_cover_escaped_and_slash_forms_without_touching_other_paths(monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "release"))
    import security_scan
    monkeypatch.setenv("USERNAME", "zz_tester")
    text = ('"C:\\Users\\zz_tester\\x.png" C:/Users/zz_tester/y /c/Users/zz_tester/z by zz_tester '
            'C:\\Program Files\\Java')
    for rx, place in security_scan.machine_rules():
        text = rx.sub(place, text)
    assert text == ('"<使用者目錄>\\x.png" <使用者目錄>/y <使用者目錄>/z by <使用者> C:\\Program Files\\Java')
