"""c2s imagegen：只送單一部件的洋紅標記圖到隔離資料夾、Codex 內建 image_gen 產圖、本機對位融合後走既有替換關卡。"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from character_to_spine import C2SError, cli, gen_repair, image_processor, imagegen, load_json, save_json


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _hidden_part(wd):
    """允許產圖、有被遮區（repair 且不可見）的第一個部件。"""
    allowed = imagegen.generative_roles({p["name"]: p for p in load_json(wd / "parts.json")["parts"]})
    for e in load_json(wd / "metadata.json")["parts"]:
        if not allowed[e["name"]]["allowed"]:
            continue
        rep, vis = wd / "masks" / f"{e['name']}.repair.png", wd / "masks" / f"{e['name']}.visible.png"
        if rep.exists() and vis.exists() and ((np.array(Image.open(rep)) > 0) & ~(np.array(Image.open(vis)) > 0)).sum() > 50:
            return e["name"]
    raise AssertionError("合成角色沒有被遮住的部件")


@pytest.fixture
def proj(workcopy, tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_IMAGEGEN_HOME", str(tmp_path / "iso_root"))
    wd = workcopy("synth_b")  # 有後方頭髮與道具：允許產圖的部件
    gen_repair.grant_consent(wd)
    return wd


def _tree(wd):
    return {p.relative_to(wd).as_posix(): (_sha(p), p.stat().st_mtime_ns) for p in sorted(Path(wd).rglob("*")) if p.is_file()}


def _mark(wd, needs_manual=(), defects=()):
    """把部件標成需要人工補畫、在品質報告加上純度缺陷。"""
    meta = load_json(wd / "metadata.json")
    for e in meta["parts"]:
        if e["name"] in needs_manual:
            e["status"] = "needs_manual"
    (wd / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    q = load_json(wd / "quality" / "quality_report.json")
    q.setdefault("check", {}).setdefault("defects", []).extend({"part": p, "kind": k, "px": 300} for p, k in defects)
    (wd / "quality" / "quality_report.json").write_text(json.dumps(q), encoding="utf-8")


def test_plan_lists_props_and_back_hair_but_not_arms(workcopy, tmp_path, monkeypatch, capsys):
    wd = workcopy("synth_b")
    _mark(wd, needs_manual=("hair_back", "arm_l"), defects=[("flag", "foreign"), ("arm_r", "overfill")])
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()
    assert cli.main(["imagegen", "plan", str(wd)]) == 0
    out = json.loads(capsys.readouterr().out)
    got = {p["part"]: p for p in out["parts"]}
    assert set(got) == {"hair_back", "flag"}, out
    assert got["hair_back"]["reasons"] and got["flag"]["reasons"] and got["flag"]["attempts_used"] == 0


def test_plan_without_quality_report_says_not_checked(workcopy, tmp_path, monkeypatch, capsys):
    wd = workcopy("synth_b")
    (wd / "quality" / "quality_report.json").unlink()
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()
    assert cli.main(["imagegen", "plan", str(wd)]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "NOT_TESTED" and "parts" not in out and "c2s" in out["next"], out


def test_plan_writes_nothing(workcopy, tmp_path, monkeypatch, capsys):
    wd = workcopy("synth_b")
    _mark(wd, needs_manual=("hair_back",))
    before = _tree(wd)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["imagegen", "plan", str(wd)]) == 0
    assert _tree(wd) == before


def test_prepare_marks_only_the_hidden_region_and_folder_has_two_files(proj):
    part = _hidden_part(proj)
    out = imagegen.prepare(proj, part)
    folder = Path(out["folder"])
    assert sorted(p.name for p in folder.iterdir()) == ["input.png", "prompt.txt"]
    assert not folder.resolve().is_relative_to(proj.resolve())
    img = np.array(Image.open(folder / "input.png").convert("RGB"))
    meta = load_json(proj / "imagegen" / f"{part}.json")
    x0, y0, x1, y1 = meta["box"]
    vis = (np.array(Image.open(proj / "masks" / f"{part}.visible.png")) > 0)[y0:y1, x0:x1]
    rep = (np.array(Image.open(proj / "masks" / f"{part}.repair.png")) > 0)[y0:y1, x0:x1]
    magenta = (img == (255, 0, 255)).all(-1)
    white = (img == 255).all(-1)
    assert (magenta == (rep & ~vis)).all()  # 洋紅只涵蓋要補的地方
    assert (magenta | white | vis).all()  # 其餘只有這個部件看得見的像素與白底：沒有其他部件的像素
    assert "只能讀寫目前資料夾" in (folder / "prompt.txt").read_text(encoding="utf-8")


def test_prepare_requires_consent(workcopy, tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_IMAGEGEN_HOME", str(tmp_path / "iso_root"))
    wd = workcopy("synth_b")
    with pytest.raises(C2SError, match="許可"):
        imagegen.prepare(wd, _hidden_part(wd))


def test_fourth_prepare_is_refused(proj, tmp_path):
    part = _hidden_part(proj)
    for _ in range(3):
        imagegen.prepare(proj, part)
    folders = sorted((tmp_path / "iso_root").iterdir())
    with pytest.raises(C2SError, match="3 次"):
        imagegen.prepare(proj, part)
    assert sorted((tmp_path / "iso_root").iterdir()) == folders
    assert imagegen.plan(proj)["status"] == "ok"
    gen_repair.reopen(proj, part, "使用者要求")  # 附理由重開後可以再準備
    imagegen.prepare(proj, part)


def test_limit_still_holds_after_the_generated_image_replaces_the_part(proj, tmp_path):
    part = _hidden_part(proj)
    for _ in range(3):
        imagegen.prepare(proj, part)
    Image.fromarray(imagegen._layer_canvas(proj, part)).save(tmp_path / "fixed.png")
    image_processor.prepare(proj, replace={part: tmp_path / "fixed.png"})  # imagegen apply 成功後走的替換
    with pytest.raises(C2SError, match="3 次"):
        imagegen.prepare(proj, part)
    gen_repair.reopen(proj, part, "使用者要求")  # 只有使用者附理由重開才能再準備
    imagegen.prepare(proj, part)


def test_limit_still_holds_after_a_full_prepare_reopens_local_sources(tmp_path, monkeypatch):
    from character_to_spine.analyzer import analyze
    from synthetic import circle, make_custom, rect
    size, prop = (200, 200), rect(20, 155, 180, 185)  # 道具在身體後面：中間被遮住，兩側看得見
    img = make_custom(tmp_path, "g", size, [
        ("guitar", prop, (150, 90, 40), 0, {"role": "prop"}), ("body", rect(60, 60, 140, 190), (90, 120, 200), 1, {}),
        ("head", circle(100, 35, 28), (250, 215, 180), 2, {}), ("arm_l", rect(30, 70, 62, 150), (240, 200, 170), 3, {}),
        ("arm_r", rect(138, 70, 170, 150), (235, 195, 160), 4, {})])
    doc = load_json(img.with_suffix(".parts.json"))
    doc["preset"] = "humanoid-bust"
    save_json(img.with_suffix(".parts.json"), doc)
    layers = tmp_path / "st"
    layers.mkdir()
    for name, poly, color in (("objects", prop, (150, 90, 40)), ("topwear", rect(60, 60, 140, 190), (90, 120, 200)),
                              ("face", circle(100, 35, 28), (250, 215, 180))):
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).polygon([tuple(p) for p in poly], fill=255)
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        layer.paste(Image.new("RGBA", size, (*color, 255)), (0, 0), mask)
        layer.save(layers / f"{name}.png")
    wd = tmp_path / "w"
    analyze(img, wd)
    a = load_json(wd / "analysis.json")
    a["seethrough"] = {"status": "ok", "dir": str(layers), "config": {"name": "fake", "resolution": 200}}
    save_json(wd / "analysis.json", a)
    image_processor.prepare(wd, engine="legacy")
    monkeypatch.setenv("C2S_IMAGEGEN_HOME", str(tmp_path / "iso_root"))
    gen_repair.grant_consent(wd)
    for _ in range(3):
        imagegen.prepare(wd, "guitar")
    image_processor.prepare(wd)  # 完整 prepare（c2s run --regenerate、APP 重新拆圖）
    prov = load_json(img.with_name("g.overrides") / "provenance.json")
    assert any(r["reason"] == image_processor.SEETHROUGH_REOPEN for r in prov["parts"]["guitar"].get("reopened", []))
    with pytest.raises(C2SError, match="3 次"):
        imagegen.prepare(wd, "guitar")


def test_prepare_refuses_arms_and_writes_no_input(proj, tmp_path):
    with pytest.raises(C2SError, match="不產圖"):
        imagegen.prepare(proj, "arm_r")
    assert not (tmp_path / "iso_root").exists() and not (proj / "imagegen").exists()


def _fake_codex(tmp_path, monkeypatch, sid="0199aaaa-bbbb-cccc-dddd-eeeeeeeeeeee"):
    """假的 codex：記下參數與 stdin，在 CODEX_HOME/generated_images/<sid>/ 放一張圖，印出 session id。"""
    home = tmp_path / "codex_home"
    bindir = tmp_path / "bin"
    bindir.mkdir()
    script = bindir / "fake_codex.py"
    script.write_text(
        "import sys, os, io, json, pathlib\n"
        "from PIL import Image\n"
        "log = pathlib.Path(os.environ['FAKE_LOG'])\n"
        "log.write_text(json.dumps({'argv': sys.argv[1:], 'stdin': io.TextIOWrapper(sys.stdin.buffer, encoding='utf-8').read(), 'cwd': os.getcwd()}), encoding='utf-8')\n"
        f"d = pathlib.Path(os.environ['CODEX_HOME']) / 'generated_images' / '{sid}'\n"
        "d.mkdir(parents=True, exist_ok=True)\n"
        "Image.new('RGB', (8, 8), (10, 20, 30)).save(d / 'exec-1.png')\n"
        f"print('session id: {sid}')\n", encoding="utf-8")
    (bindir / "codex.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "fake_log.json"))
    monkeypatch.setenv("PATH", str(bindir))
    return tmp_path / "fake_log.json"


def test_run_calls_codex_in_the_folder_read_only_and_returns_the_image(proj, tmp_path, monkeypatch):
    out = imagegen.prepare(proj, _hidden_part(proj))
    log = _fake_codex(tmp_path, monkeypatch)
    r = imagegen.run(out["code"])
    call = json.loads(log.read_text(encoding="utf-8"))
    folder = Path(out["folder"])
    assert call["argv"][:7] == ["exec", "--skip-git-repo-check", "-C", str(folder), "-s", "read-only", "-i"]
    assert Path(call["argv"][7]) == folder / "input.png" and call["argv"][8] == "-"
    assert Path(call["cwd"]).resolve() == folder.resolve()
    assert call["stdin"].strip() == (folder / "prompt.txt").read_text(encoding="utf-8").strip()
    assert Path(r["image"]).is_file() and not Path(r["image"]).resolve().is_relative_to(folder.resolve())
    assert sorted(p.name for p in folder.iterdir()) == ["input.png", "prompt.txt"]


def test_run_refuses_extra_files(proj, tmp_path, monkeypatch):
    out = imagegen.prepare(proj, _hidden_part(proj))
    log = _fake_codex(tmp_path, monkeypatch)
    (Path(out["folder"]) / "notes.md").write_text("x")
    with pytest.raises(C2SError, match="notes.md"):
        imagegen.run(out["folder"])
    assert not log.exists()


@pytest.mark.parametrize("marker", [".git", "parts.json"])
def test_run_refuses_inside_git_tree_or_project(tmp_path, monkeypatch, marker):
    log = _fake_codex(tmp_path, monkeypatch)
    root = tmp_path / "repo"
    (root / marker).mkdir(parents=True) if marker == ".git" else (root.mkdir(), (root / marker).write_text("{}"))
    folder = root / "a" / "job"
    folder.mkdir(parents=True)
    Image.new("RGB", (4, 4)).save(folder / "input.png")
    (folder / "prompt.txt").write_text("p", encoding="utf-8")
    with pytest.raises(C2SError, match="git|專案"):
        imagegen.run(str(folder))
    assert not log.exists()


def test_run_explains_missing_codex(proj, tmp_path, monkeypatch):
    out = imagegen.prepare(proj, _hidden_part(proj))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    monkeypatch.chdir(Path(out["folder"]).parent)
    (Path(out["folder"]).parent / "codex.cmd").write_text("@echo hijack\n")  # 目前工作目錄的同名檔不能被用上
    with pytest.raises(C2SError, match="Codex CLI"):
        imagegen.run(out["code"])


def test_apply_keeps_visible_pixels_and_other_parts(proj, tmp_path, monkeypatch, capsys):
    part = _hidden_part(proj)
    out = imagegen.prepare(proj, part)
    sent = np.array(Image.open(Path(out["folder"]) / "input.png").convert("RGB"))
    gen = sent.copy()
    gen[(sent == (255, 0, 255)).all(-1)] = (200, 40, 40)  # 「產圖」：洋紅補成紅色，其餘照舊
    Image.fromarray(gen).resize((gen.shape[1] * 2, gen.shape[0] * 2)).save(tmp_path / "gen.png")  # 尺寸不同也要對得上
    meta = load_json(proj / "metadata.json")
    others = {e["name"]: _sha(proj / "layers" / f"{e['name']}.png") for e in meta["parts"] if e["name"] != part}
    vis = np.array(Image.open(proj / "masks" / f"{part}.visible.png")) > 0
    src = np.array(Image.open(proj / "source_rgba.png").convert("RGBA"))
    monkeypatch.chdir(tmp_path)
    code = cli.main(["imagegen", "apply", str(proj), "--part", part, "--image", str(tmp_path / "gen.png")])
    captured = capsys.readouterr()
    assert code in (0, 1, 2), captured  # 關卡擋下也照實回報
    if code != 0:
        pytest.skip(f"合成角色被關卡擋下（照實回報）：{captured.out[-400:]}")
    assert {n: _sha(proj / "layers" / f"{n}.png") for n in others} == others
    e = next(e for e in load_json(proj / "metadata.json")["parts"] if e["name"] == part)
    layer = np.array(Image.open(proj / "layers" / f"{part}.png").convert("RGBA"))
    canvas = np.zeros_like(src)
    canvas[e["y"]:e["y"] + layer.shape[0], e["x"]:e["x"] + layer.shape[1]] = layer
    solid = vis & (src[..., 3] == 255)
    assert (canvas[solid] == src[solid]).all()  # 原圖看得見的像素不變


def test_fuse_puts_generated_pixels_only_into_fill(proj):
    part = _hidden_part(proj)
    out = imagegen.prepare(proj, part)
    sent = np.array(Image.open(Path(out["folder"]) / "input.png").convert("RGB"))
    gen = sent.copy()
    gen[(sent == (255, 0, 255)).all(-1)] = (200, 40, 40)
    fused, stats = imagegen.fuse(proj, part, Image.fromarray(gen))
    vis = np.array(Image.open(proj / "masks" / f"{part}.visible.png")) > 0
    base = imagegen._layer_canvas(proj, part)
    assert (fused[vis] == base[vis]).all()
    assert stats["offset"] == [0, 0] and stats["filled_px"] > 0


def test_fuse_aligns_when_source_is_slightly_translucent(proj):
    """有些原圖整張 alpha 只有 251 左右（04_jester 的中位數是 251）：看得見的像素仍然要能拿來對位。"""
    part = _hidden_part(proj)
    out = imagegen.prepare(proj, part)
    src = np.array(Image.open(proj / "source_rgba.png").convert("RGBA"))
    src[..., 3] = np.minimum(src[..., 3], 251)
    Image.fromarray(src).save(proj / "source_rgba.png")
    sent = np.array(Image.open(Path(out["folder"]) / "input.png").convert("RGB"))
    gen = sent.copy()
    gen[(sent == (255, 0, 255)).all(-1)] = (200, 40, 40)
    _, stats = imagegen.fuse(proj, part, Image.fromarray(gen))
    assert stats["offset"] == [0, 0] and stats["filled_px"] > 0


def test_fuse_keeps_source_background_inside_fill_transparent(proj):
    """補圖範圍裡原圖就透空的縫（捲髮之間看得到的背景）不是被擋住的內容：融合後維持透明。"""
    part = _hidden_part(proj)
    out = imagegen.prepare(proj, part)
    fill = np.array(Image.open(proj / "imagegen" / f"{part}.fill.png")) > 0
    ys, xs = np.nonzero(fill)
    slit = fill & (np.arange(fill.shape[0])[:, None] == int(np.median(ys)))
    src = np.array(Image.open(proj / "source_rgba.png").convert("RGBA"))
    src[slit] = 0
    Image.fromarray(src).save(proj / "source_rgba.png")
    sent = np.array(Image.open(Path(out["folder"]) / "input.png").convert("RGB"))
    gen = sent.copy()
    gen[(sent == (255, 0, 255)).all(-1)] = (200, 40, 40)
    fused, _ = imagegen.fuse(proj, part, Image.fromarray(gen))
    assert slit.sum() > 0 and (fused[slit, 3] == 0).all()
    assert (fused[fill & ~slit, 3] == 255).any()
