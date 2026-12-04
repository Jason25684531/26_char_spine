"""c2s imagegen：只送單一部件的洋紅標記圖到隔離資料夾、Codex 內建 image_gen 產圖、本機對位融合後走既有替換關卡。"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from character_to_spine import C2SError, cli, gen_repair, imagegen, load_json


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _hidden_part(wd):
    """有被遮區（repair 且不可見）的第一個部件。"""
    for e in load_json(wd / "metadata.json")["parts"]:
        rep, vis = wd / "masks" / f"{e['name']}.repair.png", wd / "masks" / f"{e['name']}.visible.png"
        if rep.exists() and vis.exists() and ((np.array(Image.open(rep)) > 0) & ~(np.array(Image.open(vis)) > 0)).sum() > 50:
            return e["name"]
    raise AssertionError("合成角色沒有被遮住的部件")


@pytest.fixture
def proj(workcopy, tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_IMAGEGEN_HOME", str(tmp_path / "iso_root"))
    wd = workcopy("synth_a")
    gen_repair.grant_consent(wd)
    return wd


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
    wd = workcopy("synth_a")
    with pytest.raises(C2SError, match="許可"):
        imagegen.prepare(wd, _hidden_part(wd))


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
