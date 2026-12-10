"""交付組裝：Developer Master 版面、PoC 不含簡報、面試成果資料夾腳本。"""
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import assemble  # noqa: E402
import deliver  # noqa: E402
import interview_final  # noqa: E402
from test_release_scripts import _clean_audit, _dirs, _write, proj  # noqa: E402,F401  (fixture)


def _gif(path, n, vary=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    imgs = [Image.new("RGBA", (8, 8), (40 * i if vary else 9, 0, 0, 255)) for i in range(n)]
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=100, loop=0)


# ---- assemble ----
def test_developer_master_has_requested_layout_and_presentation(proj):
    commit, out = proj
    docs = assemble.DOCS
    for n in assemble.PRESENTATION:
        (docs / n).write_bytes(b"slide")
    s = assemble.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    for rel in ("Interview-Presentation/Interview-Presentation.pptx", "Interview-Presentation/Interview-Presentation.pdf",
                "RELEASE_GATE.md", "BUILD_MANIFEST.json", "Documentation/Architecture.pdf", "Characters/Additional/hero"):
        assert (dm / rel).exists(), rel
    assert not (dm / "Build-Manifest.json").exists() and s["missing_presentation"] == []
    assert not (dm / "Documentation" / "source" / "Interview-Presentation.pptx").exists()
    gate = (dm / "RELEASE_GATE.md").read_text(encoding="utf-8")
    assert "PoC Completed" in gate and commit in gate and "| 編號 |" in gate
    # PoC 不含簡報
    assert [p for p in poc.rglob("*") if p.suffix.lower() == ".pptx" or "Interview-Presentation" in p.name] == []


def test_missing_presentation_is_listed_not_replaced(proj):
    commit, out = proj
    s = assemble.assemble(commit, out / "characters", audit=_clean_audit)
    dm, _ = _dirs(out)
    assert s["missing_presentation"] == list(assemble.PRESENTATION)
    assert not (dm / "Interview-Presentation").exists()
    assert "Interview-Presentation.pptx" in (dm / "README.md").read_text(encoding="utf-8")


def test_poc_gets_the_public_architecture_document(proj):
    """PoC 放 docs/ARCHITECTURE.md 印的公開版；完整版（ARCHITECTURE_INTERNAL.md，含模組與路徑）只在 Developer Master。"""
    commit, out = proj
    docs = assemble.ROOT / "docs"
    (docs / "ARCHITECTURE_INTERNAL.pdf").write_bytes(b"developer")
    (docs / "ARCHITECTURE.pdf").write_bytes(b"public")
    (docs / "USER_GUIDE.pdf").write_bytes(b"guide")
    assemble.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert (poc / "Documentation" / "Architecture.pdf").read_bytes() == b"public"
    assert (dm / "Documentation" / "Architecture.pdf").read_bytes() == b"developer"
    assert (poc / "Documentation" / "User-Guide.pdf").read_bytes() == (dm / "Documentation" / "User-Guide.pdf").read_bytes() == b"guide"


def test_extras_are_copied_into_poc_and_listed_separately(proj):
    """PoC-extras/ 的內容在 PoC 掃描之後原樣帶入；雜湊另列，說明文件有一節列出，和組裝產物同名的不帶入。"""
    commit, out = proj
    extras = assemble.EXTRAS
    _write(extras / "回信.txt", "謝謝")
    (extras / "video").mkdir()
    (extras / "video" / "demo.mp4").write_bytes(b"mp4")
    (extras / "Interview-Presentation.pdf").write_bytes(b"slides")  # 面試素材：使用者附加的不受 PoC 掃描限制
    _write(extras / "README.md", "user readme")
    s = assemble.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert s["app_in_poc"] and (poc / "APP").is_dir()
    assert (poc / "video" / "demo.mp4").read_bytes() == b"mp4" and (poc / "Interview-Presentation.pdf").read_bytes() == b"slides"
    assert (poc / "回信.txt").read_text(encoding="utf-8") == "謝謝"
    sums = (poc / "SHA256SUMS.txt").read_text(encoding="utf-8")
    extra = (poc / "SHA256SUMS-extras.txt").read_text(encoding="utf-8")
    assert "video/demo.mp4" in extra and "回信.txt" in extra and "README.md" not in extra
    assert "video/demo.mp4" not in sums and "SHA256SUMS-extras.txt" not in sums and "README.md" in sums
    readme = (poc / "README.md").read_text(encoding="utf-8")
    assert "user readme" not in readme
    section = readme.split("## 使用者附加", 1)[1]
    assert all(f"`{n}`" in section for n in ("video/", "回信.txt", "Interview-Presentation.pdf", "README.md"))
    assert deliver.sums_problems(poc) == []


def test_poc_readme_has_a_line_for_every_top_level_item(proj):
    """沒看過專案的人：這是什麼、怎麼試、每個頂層項目放什麼、已知限制、發布狀態、程式版本與交付標籤。"""
    commit, out = proj
    _write(assemble.EXTRAS / "回信.txt", "謝謝")
    (assemble.EXTRAS / "video").mkdir()
    (assemble.EXTRAS / "video" / "demo.mp4").write_bytes(b"mp4")
    assemble.assemble(commit, out / "characters", audit=_clean_audit)
    _, poc = _dirs(out)
    lines = (poc / "README.md").read_text(encoding="utf-8").splitlines()
    for p in poc.iterdir():
        name = f"`{p.name}/`" if p.is_dir() else f"`{p.name}`"
        assert any(line.startswith(("- ", "| ")) and name in line for line in lines), p.name
    text = "\n".join(lines)
    for heading in ("## 這是什麼", "## 五分鐘試用", "## 資料夾裡有什麼", "## 已知限制", "## 版本與發布狀態"):
        assert heading in text, heading
    assert commit in text and "1.5.2.post9" in text and assemble.LABEL in text and "install.ps1" in text
    limits = text.split("## 已知限制", 1)[1].split("\n## ", 1)[0]
    assert 3 <= sum(line.startswith("- ") for line in limits.splitlines()) <= 5


def test_flat_viewer_captures_are_checked_not_listed_as_missing(tmp_path):
    """現行擷取平放在 <角色>/<動畫>.gif 與 <動畫>_rep.png：長度符合就放進交付，不符就列為不合格並附原因，不算缺。"""
    wd, viewer = tmp_path / "chars" / "hero", tmp_path / "viewer"
    one_sec = {"bones": {"b": {"rotate": [{"time": 0}, {"time": 1.0}]}}}
    _write(wd / "deliver" / "spine" / "character.json", {"animations": {"idle": one_sec, "happy": one_sec}})
    _gif(viewer / "hero" / "idle.gif", 10)  # 10 × 100 ms＝動畫長度
    _gif(viewer / "hero" / "happy.gif", 4)
    Image.new("RGBA", (4, 4)).save(viewer / "hero" / "idle_rep.png")
    lacking, rejected = assemble.ha_character(wd, tmp_path / "a", viewer)
    got = tmp_path / "a" / "previews" / "skeleton-viewer"
    assert (got / "idle" / "idle.gif").is_file() and (got / "idle" / "idle_rep.png").is_file()
    assert not (got / "happy").exists()
    assert [r for r in rejected if "happy.gif" in r and "長度" in r] and "官方 Viewer 擷取（動畫）" not in lacking
    (viewer / "hero" / "idle.gif").unlink()  # 只剩不合格的擷取：仍是不合格，不是缺
    lacking, rejected = assemble.ha_character(wd, tmp_path / "b", viewer)
    assert any("happy.gif" in r for r in rejected) and "官方 Viewer 擷取（動畫）" not in lacking


def test_gate_table_lists_each_gate(proj):
    commit, out = proj
    _write(assemble.ACC / "gates.json", {"release_status": "PoC RC", "release_commit": commit[:7],
                                              "gates": [{"id": "G01", "name": "回歸", "status": "PASS", "detail": "ok", "evidence": "Tests/x.json"}]})
    md = assemble.release_gate_md(commit, "PoC RC")
    assert "| G01 | 回歸 | PASS | ok | Tests/x.json |" in md and "PoC RC" in md


@pytest.mark.parametrize("rel", ["Documentation/slides.pptx", "Interview-Presentation/Interview-Presentation.pdf"])
def test_poc_scan_flags_presentation(tmp_path, rel):
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_bytes(b"x")
    assert [h["path"] for h in assemble.poc_scan(tmp_path)] == [rel]


# ---- interview_final ----
@pytest.fixture
def world(tmp_path):
    chars, orig, docs = tmp_path / "chars", tmp_path / "orig", tmp_path / "docs"
    for n in ("甲", "乙"):
        wd = chars / "Interview" / n
        (wd / "layers").mkdir(parents=True)
        Image.new("RGBA", (4, 4)).save(wd / "layers" / "arm.png")
        (wd / "review").mkdir()
        Image.new("RGBA", (4, 4)).save(wd / "review" / "exploded.png")
        (wd / "review" / "mesh_compare.png").write_bytes((wd / "review" / "exploded.png").read_bytes())
        (wd / "review" / "parts").mkdir()
        Image.new("RGBA", (4, 4)).save(wd / "review" / "parts" / "dark.png")
        _write(wd / "rig.json", {})
        _write(wd / "animations.json", {})
        _write(wd / "spine" / "character.json", {"note": "C:\\Users\\bob\\x"})
        (wd / "spine" / "character.atlas").write_text("a", encoding="utf-8")
        Image.new("RGBA", (4, 4)).save(wd / "spine" / "character.png")
        _gif(wd / "preview" / "idle.gif", 3)
        orig.mkdir(exist_ok=True)
        Image.new("RGBA", (4, 4)).save(orig / f"{n}.png")
    (chars / "Additional" / "他").mkdir(parents=True)  # 不是面試角色
    docs.mkdir()
    (docs / "Interview-Presentation.pptx").write_bytes(b"p")
    return chars, orig, docs, tmp_path / "out"


def test_interview_final_layout_and_no_dev_paths(world):
    chars, orig, docs, out = world
    r = interview_final.build(chars, orig, docs, out)
    for n in ("甲", "乙"):
        for rel in (f"Original/{n}.png", f"Character-Layers/{n}/arm.png", f"Layer-Reconstruction/{n}/exploded.png",
                    f"Layer-Reconstruction/{n}/parts/dark.png", f"Rig-and-Mesh/{n}/rig.json", f"Rig-and-Mesh/{n}/mesh_compare.png",
                    f"Animation-Previews/{n}/idle.gif", f"Spine-Assets/{n}/character.json", f"Spine-Assets/{n}/character.atlas",
                    f"Spine-Assets/{n}/character.png"):
            assert (out / rel).is_file(), rel
        assert r[n]["缺"] == []
    assert not (out / "Original" / "他.png").exists()
    assert (out / "Presentation" / "Interview-Presentation.pptx").is_file()
    assert r["_presentation_missing"] == ["Interview-Presentation.pdf"]
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "Interview-Presentation.pdf" in readme and "不是 Spine" in readme
    assert (out / "SHA256SUMS.txt").is_file() and not list(out.rglob("*.zip"))
    for f in out.rglob("*"):
        if f.suffix in (".md", ".json", ".txt", ".atlas"):
            assert "C:\\Users" not in f.read_text(encoding="utf-8") and "bob" not in f.read_text(encoding="utf-8"), f


def test_interview_final_rejects_bad_animation_and_lists_missing(world):
    chars, orig, docs, out = world
    wd = chars / "Interview" / "甲"
    _gif(wd / "preview" / "one.gif", 1)
    _gif(wd / "preview" / "same.gif", 3, vary=False)
    (wd / "preview" / "fake.gif").write_bytes(b"not a gif")
    (orig / "乙.png").unlink()
    r = interview_final.build(chars, orig, docs, out)
    bad = " ".join(r["甲"]["不合格"])
    assert "one.gif：只有 1 個影格" in bad and "same.gif" in bad and "Users" not in bad and "fake.gif：無法解碼" in bad
    assert not (out / "Animation-Previews" / "甲" / "one.gif").exists() and (out / "Animation-Previews" / "甲" / "idle.gif").is_file()
    assert r["乙"]["缺"] == ["原圖"]
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "one.gif" in readme and "原圖" in readme


def test_interview_final_separates_viewer_captures_and_stops_if_exists(world, tmp_path):
    chars, orig, docs, out = world
    _gif(tmp_path / "viewer" / "甲" / "idle" / "cap.gif", 2)
    interview_final.build(chars, orig, docs, out, tmp_path / "viewer")
    assert (out / "Animation-Previews" / "甲" / "viewer" / "idle" / "cap.gif").is_file()
    with pytest.raises(SystemExit, match="已存在"):
        interview_final.build(chars, orig, docs, out)
