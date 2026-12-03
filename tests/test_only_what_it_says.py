"""v1.5.2 面試前收斂：指令只動它說要動的東西，其餘用雜湊鎖住。
1. 高品質專案（沒有 expose/state.json）上 prepare --replace 只換指定部件。
2. refine 沒帶 --motion 沿用專案現有的動畫清單。
3. viewer sync --restore 之後 export 匯出的是還原後的版本。
4. Mesh 全角色面數上限 3000；舊專案存了更大的目標值時夾到 3000 並說明。"""
import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from character_to_spine import NeedsInput, cli, incremental, load_json, mesh, save_json, viewer_bridge as vb
from character_to_spine.animation_builder import build_animations

OK = {"java": "C:/java/bin/java.exe", "java_version": "17", "jar": "C:/v/skeletonViewer-3.8.99.jar", "jar_ok": True}


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _locked(wd, free_layers=()):
    """不該被動到的檔案：其他部件的圖層與遮罩、原圖、動畫、調整值。"""
    files = [*(wd / "layers").glob("*.png"), *(wd / "masks").glob("*.png"),
             wd / "source_rgba.png", wd / "animations.json", wd / "tuning.json"]
    return {f.relative_to(wd).as_posix(): _sha(f) for f in files
            if f.is_file() and f.name.split(".")[0] not in free_layers}


def _c2s(capsys, wd, *args):
    rc = cli.main([*args, "-w", str(wd)])
    out = capsys.readouterr().out
    return rc, json.loads(out) if out.strip().startswith("{") else out


def _green(wd, out, part="arm_l"):
    im = Image.open(wd / "layers" / f"{part}.png").convert("RGBA")
    im.putpixel((im.width // 2, im.height // 2), (0, 255, 0, 255))
    im.save(out)
    return out


def _as_high(wd):
    """High Quality 專案的樣子：metadata 標 high、沒有露出圈狀態（hq.reconstruct 結束時就是這樣）。"""
    meta = load_json(wd / "metadata.json")
    save_json(wd / "metadata.json", {**meta, "quality": "high"})
    (wd / "expose" / "state.json").unlink()


@pytest.mark.parametrize("high", [False, True], ids=["standard", "high"])
def test_replace_touches_only_that_part(workcopy, tmp_path, capsys, monkeypatch, high):
    """通用保護：只換 arm_l，其他部件的圖層、遮罩與無關檔案逐檔雜湊不變。"""
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    if high:
        _as_high(wd)
    before, png = _locked(wd, {"arm_l"}), _sha(wd / "layers" / "arm_l.png")
    rc, out = _c2s(capsys, wd, "prepare", "--replace", f"arm_l={_green(wd, tmp_path / 'g.png')}")
    assert rc == 0, out
    after = _locked(wd, {"arm_l"})
    assert sorted(k for k in before if before[k] != after.get(k)) == []
    assert _sha(wd / "layers" / "arm_l.png") != png
    assert "export" in out  # 換完接著輸出
    if high:
        assert load_json(wd / "metadata.json")["quality"] == "high"
        assert not (wd / "expose" / "state.json").exists()  # High 沒有露出圈：不能被裁成露出圈


def test_mesh_on_larger_replacement_updates_exported_attachment_size(workcopy, tmp_path, capsys, monkeypatch):
    """High 專案、Mesh 開著，換上外框較大的圖層：匯出的附件尺寸跟著新圖層。"""
    from character_to_spine import pipeline
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pipeline, "BLOCKING", set())  # 加出來的色塊會被純度關卡擋下（overfill）；這裡只驗尺寸
    wd = workcopy("synth_a")
    assert _c2s(capsys, wd, "mesh", "--on", "--target", "800")[0] == 0
    _as_high(wd)
    e = {e["name"]: e for e in load_json(wd / "metadata.json")["parts"]}["arm_l"]
    canvas = Image.new("RGBA", load_json(wd / "metadata.json")["canvas"], (0, 0, 0, 0))
    canvas.paste(Image.open(wd / "layers" / "arm_l.png").convert("RGBA"), (e["x"], e["y"]))
    canvas.paste((200, 120, 90, 255), (e["x"], e["y"] + e["h"], e["x"] + e["w"], e["y"] + e["h"] + 6))  # 往下長 6px
    canvas.save(tmp_path / "big.png")
    rc, out = _c2s(capsys, wd, "prepare", "--replace", f"arm_l={tmp_path / 'big.png'}")
    assert rc == 0, out
    skel = json.loads((wd / "spine" / "character.json").read_text(encoding="utf-8"))
    att = skel["skins"][0]["attachments"]["arm_l"]["arm_l"]
    assert (att["width"], att["height"]) == Image.open(wd / "layers" / "arm_l.png").size


def test_mesh_change_touches_no_layer_or_animation(workcopy, capsys):
    wd = workcopy("synth_a")
    before = _locked(wd)
    rc, out = _c2s(capsys, wd, "mesh", "--on", "--target", "800")
    assert rc == 0, out
    assert _locked(wd) == before


def test_refine_without_motion_keeps_existing_animations(workcopy, capsys):
    wd = workcopy("synth_a")
    build_animations(wd, "happy,walk,shake")
    names = set(load_json(wd / "animations.json"))
    assert {"walk", "shake"} & names  # synth_a 是全身角色，至少做得出其中一段
    rc, out = _c2s(capsys, wd, "refine")
    assert rc == 0, out
    assert set(load_json(wd / "animations.json")) == names


def test_export_after_restore_exports_the_restored_version(workcopy, monkeypatch, capsys):
    wd = workcopy("synth_a")
    monkeypatch.setattr(vb, "sample", lambda path, fps=60, env=None: {"animations": {}})
    monkeypatch.setattr(vb, "detect", lambda: dict(OK))
    anims = lambda: json.loads((wd / "spine" / "character.json").read_text(encoding="utf-8"))["animations"]
    assert _c2s(capsys, wd, "viewer", "sync")[0] == 0
    v1 = anims()
    incremental.write_overrides(wd, {"happy": {"speed": 1.5}})
    assert _c2s(capsys, wd, "update")[0] == 0 and _c2s(capsys, wd, "viewer", "sync")[0] == 0
    assert anims() != v1
    assert _c2s(capsys, wd, "viewer", "sync", "--restore")[0] == 0
    assert anims() == v1
    assert _c2s(capsys, wd, "export")[0] == 0
    assert anims() == v1  # 還原後匯出的就是還原後的版本


def test_mesh_target_capped_at_3000(workcopy):
    assert mesh.MAX_TARGET == 3000
    wd = workcopy("synth_a")
    with pytest.raises(NeedsInput, match="3000"):
        mesh.configure(wd, True, 3001)
    assert "3000" in cli._parser()._subparsers._group_actions[0].choices["mesh"].format_help()


def test_old_project_with_larger_target_is_clamped_with_a_note(workcopy, capsys):
    """舊專案存了 10000：開啟（status）、改設定、export、validate 都不壞，照 3000 做並說明。"""
    wd = workcopy("synth_a")
    save_json(wd / "parts.json", {**load_json(wd / "parts.json"), "mesh": {"enabled": True, "target": 10000, "mode": "uniform"}})
    rc, out = _c2s(capsys, wd, "export")
    assert rc == 0, out
    st = mesh.status(wd)
    assert st["target"] == 3000 and st["triangles"] <= 3000
    assert any("3000" in w and "10000" in w for w in st["warnings"]), st["warnings"]
    rc, out = _c2s(capsys, wd, "mesh", "--mode", "adaptive")  # 只改配置：沿用舊目標值也不能被拒絕
    assert rc == 0, out
    assert out["target"] == 3000
    rc, out = _c2s(capsys, wd, "validate")
    assert isinstance(out, dict) and "checks" in out, out  # 驗證跑完（出錯時 stdout 沒有 JSON）
