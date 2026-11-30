"""spec: project-lock「失敗還原只動自己會寫的檔案」；稽核 #1（overrides 在圖片旁、工作目錄外）；審查 #12（by_history）。"""
import hashlib
import json
import os
from pathlib import Path

from PIL import Image

from character_to_spine import load_json
from character_to_spine_assistant import service


def _green_arm(wd, out):
    im = Image.open(wd / "layers" / "arm_l.png").convert("RGBA")
    im.putpixel((im.width // 2, im.height // 2), (0, 255, 0, 255))
    im.save(out)
    return out


def _boom(*_a, **_k):
    raise service.C2SError("export 壞了")


def _files(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(d).rglob("*")) if p.is_file()} if Path(d).is_dir() else {}


def test_rollback_never_touches_files_outside_its_scope(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    (wd / "preview").mkdir(exist_ok=True)

    def export_then_fail(_wd):  # 交易進行中，使用者（或另一個程式）在工作目錄放了自己的檔案
        (wd / "我的筆記.txt").write_text("不要刪", encoding="utf-8")
        (wd / "preview" / "mine.gif").write_bytes(b"GIF89a")
        _boom()
    monkeypatch.setattr(service, "export", export_then_fail)
    r = service.replace_part(wd, "arm_l", _green_arm(wd, tmp_path / "g.png"))
    assert r["status"] == "FAIL" and "已還原到操作前" in r["message"], r
    assert (wd / "我的筆記.txt").read_text(encoding="utf-8") == "不要刪"
    assert (wd / "preview" / "mine.gif").read_bytes() == b"GIF89a"


def test_snapshot_only_reads_stage_outputs(workcopy):
    wd = workcopy("synth_a")
    (wd / "preview").mkdir(exist_ok=True)
    (wd / "preview" / "big.gif").write_bytes(b"x" * 10)
    (wd / "user.psd").write_bytes(b"x")
    rels = {p.relative_to(wd).as_posix() for p in service._snapshot(wd)}
    assert "parts.json" in rels and "layers/arm_l.png" in rels and "spine/character.json" in rels
    assert not {"preview/big.gif", "user.psd"} & rels
    assert not any(r.startswith("spine/history") or r.endswith("viewer_state.json") for r in rels)


def _sidecar_layout(workcopy, synth, tmp_path):
    """Assistant 的真實配置：parts.json 的來源是圖片旁的 <圖名>.parts.json，人工修補圖存在圖片旁的 <圖名>.overrides/。"""
    wd = workcopy("synth_a")
    img = tmp_path / "pics" / "synth_a.png"
    img.parent.mkdir()
    src_img, _ = synth("synth_a")
    img.write_bytes(src_img.read_bytes())
    side = img.with_name("synth_a.parts.json")
    doc = load_json(wd / "parts.json")
    side.write_text(json.dumps({k: v for k, v in doc.items() if k != "source"}), encoding="utf-8")
    doc["source"] = str(side)
    (wd / "parts.json").write_text(json.dumps(doc), encoding="utf-8")
    t = side.stat().st_mtime + 1  # 工作目錄的複本比來源新：prepare 不會要求重跑 analyze
    os.utime(wd / "parts.json", (t, t))
    return wd, img.with_name("synth_a.overrides")


def test_failed_replace_rolls_back_overrides_next_to_the_image(workcopy, synth, monkeypatch, tmp_path):
    wd, odir = _sidecar_layout(workcopy, synth, tmp_path)
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    before = _files(odir)
    monkeypatch.setattr(service, "export", _boom)
    r = service.replace_part(wd, "arm_l", _green_arm(wd, tmp_path / "g.png"))
    assert r["status"] == "FAIL" and "已還原到操作前" in r["message"], r
    assert _files(odir) == before  # 被拒絕的圖不會在下一次生成時回來


def test_restore_after_replace_also_restores_overrides_next_to_the_image(workcopy, synth, monkeypatch, tmp_path):
    wd, odir = _sidecar_layout(workcopy, synth, tmp_path)
    monkeypatch.setattr(service.viewer_bridge, "sample", lambda *a, **k: {"status": "PASS"})
    assert service.apply_params(wd)["status"] == "ok"  # 首次發佈
    before = _files(odir)
    assert service.replace_part(wd, "arm_l", _green_arm(wd, tmp_path / "g.png"))["status"] == "ok"
    assert _files(odir) != before
    assert service.restore(wd)["status"] == "ok"
    assert _files(odir) == before


def test_by_history_keeps_only_versions_still_in_history(workcopy):
    wd = workcopy("synth_a")
    hist = wd / "spine" / "history"
    (hist / "20260101-000000-000001").mkdir(parents=True)
    (wd / service.HISTORY).write_text(json.dumps({"published": {}, "by_history": {
        "20250101-000000-000000": {"happy": {"energy": 2}}, "20260101-000000-000001": {"happy": {"energy": 1.5}}}}),
        encoding="utf-8")
    (hist / "20260101-000000-000002").mkdir()
    service._mark_published(wd, hist / "20260101-000000-000002")
    by = load_json(wd / service.HISTORY)["by_history"]
    assert sorted(by) == ["20260101-000000-000001", "20260101-000000-000002"]
