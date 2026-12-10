"""spec: partial-repair-isolation。v1.5.0 自然語言 (c)：只換 arm_l，body、leg_l、leg_r 也被改了。
根因：prepare 每次把所有圖層重寫成整個被遮區都補上的草稿、刪掉 expose/state.json，接著 expose 照「目前的動畫」
重算每一個部件的露出圈；動畫在上一次 expose 之後被改過（(b) 把幅度調成 1.2 卻沒重算），其他部件的圈就跟著變。"""
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from character_to_spine import cli, load_json
from character_to_spine.animation_builder import build_animations
from character_to_spine_assistant import service


def _green(wd, out, part="arm_l"):
    im = Image.open(wd / "layers" / f"{part}.png").convert("RGBA")
    im.putpixel((im.width // 2, im.height // 2), (0, 255, 0, 255))
    im.save(out)
    return out


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _per_part(wd):
    """{部件: 它的每個檔案與 metadata 紀錄的雜湊}，加上 rig.json、animations.json。"""
    meta = load_json(wd / "metadata.json")
    out = {"rig.json": _sha(wd / "rig.json"), "animations.json": _sha(wd / "animations.json")}
    for e in meta["parts"]:
        n = e["name"]
        files = [wd / "layers" / f"{n}.png", wd / "repair_masks" / f"{n}.png", *(wd / "masks").glob(f"{n}.*.png"),
                 *(wd / "expose" / "draft").glob(f"{n}.*.png"), *(wd / "gen_inputs").glob(f"{n}.png")]
        out[n] = {**{f.relative_to(wd).as_posix(): _sha(f) for f in files if f.exists()},
                  "metadata": json.dumps(e, sort_keys=True)}
    return out


def _changed(before, after):
    return sorted(k for k in before if before[k] != after.get(k))


def test_service_replace_changes_only_that_part(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    before = _per_part(wd)
    r = service.replace_part(wd, "arm_l", _green(wd, tmp_path / "g.png"))
    assert r["status"] == "ok" and r["affected"] == [], r
    assert _changed(before, _per_part(wd)) == ["arm_l"]
    assert r["steps"]["expose"]["check"]["mode"] == "fast"


def test_cli_replace_changes_only_that_part_and_exports(workcopy, monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    before, img = _per_part(wd), _sha(wd / "spine" / "images" / "arm_l.png")
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={_green(wd, tmp_path / 'g.png')}"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["affected"] == [] and out["check"]["mode"] == "fast", out
    assert _changed(before, _per_part(wd)) == ["arm_l"]
    assert _sha(wd / "spine" / "images" / "arm_l.png") != img  # 貼圖與匯出跟著更新


def test_stale_neighbours_are_listed_not_written_and_expand_writes_only_them(workcopy, monkeypatch, tmp_path):
    """(b)→(c) 的情境：幅度改了、動畫重建了，但露出範圍沒重算，接著只換 arm_l。"""
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    service.set_param(wd, "happy", "energy", 2.5)
    build_animations(wd, "happy")
    before = _per_part(wd)
    r = service.replace_part(wd, "arm_l", _green(wd, tmp_path / "g.png"))
    assert r["affected"] and "一併更新相鄰部件" in r["message"] + r.get("next", ""), r
    assert _changed(before, _per_part(wd)) == ["arm_l"]
    affected = r["affected"]
    before = _per_part(wd)
    r = service.replace_part(wd, "arm_l", _green(wd, tmp_path / "g.png"), expand=True)
    assert r["status"] == "ok" and r["steps"]["expose"]["expanded"] == affected, r
    changed = _changed(before, _per_part(wd))
    assert set(changed) <= {"arm_l", *affected} and set(affected) <= set(changed), (changed, affected)


def test_neighbour_showing_empty_area_is_not_reported_as_pass(workcopy, monkeypatch, tmp_path):
    """相鄰部件動畫會露出的那一圈沒有內容：只換 head 不能回報成沒問題，要指出部件與動畫並建議擴大；
    而且不發布（final-consolidation 4.4：已發布的圖層與 Spine 檔不變，換上的圖留在候選區）。"""
    wd = workcopy("synth_b")
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    meta = load_json(wd / "metadata.json")
    gone = max((e for e in meta["parts"] if e["name"] != "head" and e.get("exposed", {}).get("px")), key=lambda e: e["exposed"]["px"])
    ring = np.array(Image.open(wd / "masks" / f"{gone['name']}.exposed.png")) > 0
    lay = np.array(Image.open(wd / "layers" / f"{gone['name']}.png").convert("RGBA"))
    lay[ring[gone["y"]:gone["y"] + lay.shape[0], gone["x"]:gone["x"] + lay.shape[1]]] = 0
    Image.fromarray(lay).save(wd / "layers" / f"{gone['name']}.png")
    published = {p: _sha(p) for p in [*(wd / "layers").glob("*.png"), *(wd / "spine").rglob("*")] if p.is_file()}
    r = service.replace_part(wd, "head", _green(wd, tmp_path / "g.png", "head"))
    # Assistant 的回傳是給美術看的：狀態 BLOCKED、白話訊息點名部件；工程欄位（kind、animation）在 defects 裡
    assert r["status"] == "BLOCKED" and gone["name"] in r["message"] and "uncovered" not in r["message"], r
    assert any(d["kind"] == "uncovered" and d["part"] == gone["name"] and d["animation"] in ("idle", "happy")
               for d in r["defects"]), r
    assert {p: _sha(p) for p in published} == published
    blocked = list((wd / "candidates").glob("*/layers/head.png"))
    assert blocked and (blocked[0].parent.parent / "defects.png").exists()


def test_polluted_replacement_is_not_published_and_stays_as_a_candidate(workcopy, monkeypatch, tmp_path, capsys):
    """spec part-purity-gate「換上的圖有污染」：替換圖含另一個部件的原圖像素 → 結束碼非 0、列出部件、缺陷類型與位置；
    已發布的圖層、貼圖、Spine 檔雜湊不變；候選與缺陷標示圖留在候選區；交付不含候選。"""
    from character_to_spine.deliver import deliver
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    meta = load_json(wd / "metadata.json")
    parts = {e["name"]: e for e in meta["parts"] if "file" in e}
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    e = parts["arm_l"]
    full = np.zeros_like(src)
    lay = np.array(Image.open(wd / e["file"]).convert("RGBA"))
    full[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]] = lay
    near = cv2.dilate((full[..., 3] > 0).astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
    behind = [n for n in parts if parts[n]["z"] < e["z"]]
    steal = near & np.any([np.array(Image.open(wd / "masks" / f"{n}.visible.png")) > 0 for n in behind], axis=0) & (src[..., 3] == 255)
    assert steal.sum() > 100
    full[steal] = src[steal]  # 把後面部件看得見的原圖像素一起貼進手臂
    Image.fromarray(full).save(tmp_path / "polluted.png")
    published = {p: _sha(p) for p in [*(wd / "layers").glob("*.png"), *(wd / "spine").rglob("*")] if p.is_file()}
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={tmp_path / 'polluted.png'}"]) != 0
    out = json.loads(capsys.readouterr().out)  # 擋下時 stdout 是缺陷清單與候選位置（不是錯誤紀錄）
    assert out["status"] == "BLOCKED" and "arm_l" in out["message"], out
    assert any(d["part"] == "arm_l" and d["kind"] in ("foreign", "overfill") and len(d["bbox"]) == 4 for d in out["defects"]), out
    assert {p: _sha(p) for p in published} == published
    kept = list((wd / "candidates").glob("*"))
    assert len(kept) == 1 and (kept[0] / "layers" / "arm_l.png").exists() and (kept[0] / "defects.png").exists()
    assert {d["part"] for d in load_json(kept[0] / "defects.json")} == {"arm_l"}
    out = tmp_path / "delivered"
    deliver(wd, out)
    assert not [p for p in out.rglob("*") if "candidates" in p.parts]


def test_replace_that_shrinks_by_erasing_visible_pixels_is_blocked_and_keeps_the_rig(workcopy, monkeypatch, tmp_path, capsys):
    """換上的圖層左邊少三欄，擦掉的是原圖看得見的像素（protected）：不發布，圖層、骨架與匯出的附件尺寸都不變。
    （原本這個測試用同一張圖驗證外框變了骨架跟著變；v1.5.2 起 protected 會擋發布，骨架重建改由
    test_replacing_a_part_the_rig_does_not_have_yet_rebuilds_the_rig 直接驗 _rerig_if_resized。）"""
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    meta = load_json(wd / "metadata.json")
    e = next(p for p in meta["parts"] if p["name"] == "arm_l")
    layer = np.array(Image.open(wd / "layers" / "arm_l.png").convert("RGBA"))
    layer[:, :3, 3] = 0  # 左邊少三欄
    canvas = np.zeros((meta["canvas"][1], meta["canvas"][0], 4), np.uint8)
    canvas[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]] = layer
    Image.fromarray(canvas).save(tmp_path / "small.png")
    published = _sha(wd / "layers" / "arm_l.png")
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={tmp_path / 'small.png'}"]) == 1
    assert '"protected"' in capsys.readouterr().out
    assert _sha(wd / "layers" / "arm_l.png") == published
    assert next(p for p in load_json(wd / "metadata.json")["parts"] if p["name"] == "arm_l")["w"] == e["w"]
    assert load_json(wd / "rig.json")["attachments"]["arm_l"]["width"] == e["w"]
    assert load_json(wd / "spine" / "character.json")["skins"][0]["attachments"]["arm_l"]["arm_l"]["width"] == e["w"]


def test_image_that_can_never_be_placed_fails_before_cutting(workcopy, monkeypatch, tmp_path):
    """比畫布大、讀不到、整張畫布卻全透明的替換圖：在拆圖前就失敗，工作目錄一個檔都不動（舊流程跑完拆圖才失敗，報告已被刪）。"""
    import pytest
    from character_to_spine import C2SError, image_processor
    wd = workcopy("synth_a")
    w, h = load_json(wd / "metadata.json")["canvas"]
    Image.new("RGBA", (w + 1, h), (255, 0, 0, 255)).save(tmp_path / "big.png")
    Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(tmp_path / "clear.png")
    (tmp_path / "broken.png").write_bytes(b"not a png")
    monkeypatch.setattr(image_processor, "refine_masks", lambda *a: pytest.fail("拆圖不該開始"))
    before = {p: p.read_bytes() for p in wd.rglob("*") if p.is_file()}
    for png, words in (("big.png", "比畫布大"), ("clear.png", "全透明"), ("broken.png", "不是可讀取的圖片")):
        with pytest.raises(C2SError, match=words):
            image_processor.prepare(wd, replace={"arm_l": str(tmp_path / png)})
    assert {p: p.read_bytes() for p in wd.rglob("*") if p.is_file()} == before


def _all_files(wd):
    return {p.relative_to(wd).as_posix(): _sha(p) for p in wd.rglob("*") if p.is_file()}


def test_failed_replace_leaves_the_workdir_exactly_as_it_was(workcopy, monkeypatch, tmp_path, capsys):
    """審查重現：比畫布小、尺寸卻不對的替換圖通過事前檢查，拆圖後才失敗；舊流程已刪掉 expose/state.json 與報告，
    _only_these 失敗時仍寫回少了被替換部件的狀態，下一次 expose 拿已裁過的圖層蓋掉完整草稿。之後的步驟失敗也一樣要整個還原。"""
    from character_to_spine import pipeline
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    assert (wd / "validation_report.json").exists() and (wd / "quality" / "quality_report.json").exists()
    e = next(p for p in load_json(wd / "metadata.json")["parts"] if p["name"] == "body")
    Image.new("RGBA", (e["w"] + 1, e["h"]), (255, 0, 0, 255)).save(tmp_path / "wrong.png")
    before = _all_files(wd)
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"body={tmp_path / 'wrong.png'}"]) == 1
    assert "無法定位" in capsys.readouterr().err
    (wd / "c2s_error.log").unlink()  # 失敗的診斷紀錄是唯一允許多出來的檔案
    assert _all_files(wd) == before

    monkeypatch.setattr(pipeline, "expose_part", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("中途失敗")))
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={_green(wd, tmp_path / 'g.png')}"]) == 1
    capsys.readouterr()
    (wd / "c2s_error.log").unlink()
    assert _all_files(wd) == before


def test_failed_cli_replace_restores_the_other_files_when_one_is_locked_and_names_it(workcopy, monkeypatch, tmp_path, capsys):
    """命令列與 Assistant 用同一套還原：一個檔案被其他程式開著時繼續還原其他檔案，保留原本的錯誤並列出那個檔案。"""
    from character_to_spine import pipeline
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    before = _all_files(wd)
    monkeypatch.setattr(pipeline, "expose_part", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("中途失敗")))
    real = Path.write_bytes

    def locked(self, data):
        if self.name == "arm_l.png" and self.parent.name == "layers":
            raise PermissionError("被影像編輯器開著")
        return real(self, data)
    monkeypatch.setattr(Path, "write_bytes", locked)
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={_green(wd, tmp_path / 'g.png')}"]) == 1
    monkeypatch.setattr(Path, "write_bytes", real)
    err = capsys.readouterr().err
    assert "中途失敗" in err and "layers/arm_l.png" in err, err
    (wd / "c2s_error.log").unlink()
    after = _all_files(wd)
    assert [k for k in before if before[k] != after.get(k)] == ["layers/arm_l.png"]


def test_replacing_a_part_the_rig_does_not_have_yet_rebuilds_the_rig(tmp_path, monkeypatch):
    from character_to_spine import pipeline, save_json
    save_json(tmp_path / "rig.json", {"preset": "p", "bones": [], "attachments": {}})
    save_json(tmp_path / "metadata.json", {"origin": [0, 0], "parts": [{"name": "new", "x": 0, "y": 0, "w": 4, "h": 4}]})
    save_json(tmp_path / "animations.json", {"idle": {}, "happy": {}})
    calls = []
    monkeypatch.setattr(pipeline, "build_rig", lambda wd, preset: calls.append(preset))
    monkeypatch.setattr(pipeline, "build_animations", lambda wd, motions: calls.append(motions))
    pipeline._rerig_if_resized(tmp_path, ["other"])
    assert calls == []
    pipeline._rerig_if_resized(tmp_path, ["new"])
    assert calls == ["p", "idle,happy"]


def _polluted_arm(wd, out):
    """arm_l 的圖層加上後面部件看得見的原圖像素（純度關卡會擋：foreign／overfill）。"""
    parts = {e["name"]: e for e in load_json(wd / "metadata.json")["parts"] if "file" in e}
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    e = parts["arm_l"]
    full = np.zeros_like(src)
    lay = np.array(Image.open(wd / e["file"]).convert("RGBA"))
    full[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]] = lay
    near = cv2.dilate((full[..., 3] > 0).astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
    behind = [n for n in parts if parts[n]["z"] < e["z"]]
    steal = near & np.any([np.array(Image.open(wd / "masks" / f"{n}.visible.png")) > 0 for n in behind], axis=0) & (src[..., 3] == 255)
    assert steal.sum() > 100
    full[steal] = src[steal]
    Image.fromarray(full).save(out)
    return out


def _beside_source(wd, tmp_path, inside=True):
    """正式專案的配置：parts.json 的來源在 <工作目錄>/src/（inside=False：工作目錄外），人工修補資料夾在來源旁
    （<圖名>.overrides/），裡面已有一張人工修補圖。"""
    src = (wd if inside else tmp_path) / "src"
    src.mkdir()
    doc = load_json(wd / "parts.json")
    doc["source"] = str(src / "synth_a.parts.json")
    (src / "synth_a.parts.json").write_text(json.dumps(doc), encoding="utf-8")
    (wd / "parts.json").write_text(json.dumps(doc), encoding="utf-8")  # 後寫：工作目錄的複本不比來源舊
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={_green(wd, tmp_path / 'first.png')}"]) == 0
    odir = next(src.glob("*.overrides"))
    assert _sha(odir / "arm_l.png") == _sha(tmp_path / "first.png")
    return odir


def _tree(d):
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file()}


@pytest.mark.parametrize("inside", [True, False])
def test_blocked_cli_replace_leaves_the_overrides_beside_the_source_untouched(workcopy, monkeypatch, tmp_path, capsys, inside):
    """f_final 重現：被純度關卡擋下的替換圖留在來源旁的 overrides，之後重新產生會讀到它。擋下後 overrides 與工作目錄都要和呼叫前一樣。"""
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    odir = _beside_source(wd, tmp_path, inside)
    kept = lambda: {k: v for k, v in _all_files(wd).items() if not k.startswith(("candidates/", "expose/cache/"))}  # 不在交易範圍
    overrides, published = _tree(odir), kept()
    capsys.readouterr()
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={_polluted_arm(wd, tmp_path / 'polluted.png')}"]) != 0
    assert json.loads(capsys.readouterr().out)["status"] == "BLOCKED"
    assert _tree(odir) == overrides
    assert kept() == published


def test_blocked_service_replace_leaves_the_overrides_beside_the_source_untouched(workcopy, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    wd = workcopy("synth_a")
    odir = _beside_source(wd, tmp_path)
    overrides = _tree(odir)
    r = service.replace_part(wd, "arm_l", _polluted_arm(wd, tmp_path / "polluted.png"))
    assert r["status"] == "BLOCKED", r
    assert _tree(odir) == overrides


def test_successful_replace_updates_the_overrides_beside_the_source(workcopy, monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    odir = _beside_source(wd, tmp_path)
    im = Image.open(tmp_path / "first.png")
    im.putpixel((im.width // 2 + 1, im.height // 2), (0, 255, 0, 255))
    im.save(tmp_path / "second.png")
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={tmp_path / 'second.png'}"]) == 0
    assert _sha(odir / "arm_l.png") == _sha(tmp_path / "second.png")
    assert [_sha(p) for p in odir.glob("arm_l.*.png.bak")] == [_sha(tmp_path / "first.png")]  # 上一張人工修補圖留作備份


def test_replace_that_fails_midway_before_any_exposure_leaves_the_overrides_untouched(workcopy, monkeypatch, tmp_path, capsys):
    """還沒裁過露出圈的專案（整體 prepare）：替換圖寫進 overrides 之後的步驟失敗，overrides 也要回到呼叫前。"""
    from character_to_spine import image_processor
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    odir = _beside_source(wd, tmp_path)
    (wd / "expose" / "state.json").unlink()
    overrides = _tree(odir)
    monkeypatch.setattr(image_processor, "write_reports", lambda wd: (_ for _ in ()).throw(RuntimeError("中途失敗")))
    assert cli.main(["prepare", "-w", str(wd), "--replace", f"arm_l={_green(wd, tmp_path / 'g2.png')}"]) == 1
    assert _tree(odir) == overrides
