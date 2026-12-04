"""v1.5.2 最終交付：Developer Master 新版面、PoC 不含簡報、面試成果資料夾腳本。"""
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import assemble_v152  # noqa: E402
import interview_final  # noqa: E402
from test_release_scripts import _clean_audit, _dirs, _write, v152  # noqa: E402,F401  (fixture)


def _gif(path, n, vary=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    imgs = [Image.new("RGBA", (8, 8), (40 * i if vary else 9, 0, 0, 255)) for i in range(n)]
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=100, loop=0)


# ---- assemble_v152 ----
def test_developer_master_has_requested_layout_and_presentation(v152):
    commit, out = v152
    docs = assemble_v152.DOCS
    for n in assemble_v152.PRESENTATION:
        (docs / n).write_bytes(b"slide")
    s = assemble_v152.assemble(commit, out / "characters", audit=_clean_audit)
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


def test_missing_presentation_is_listed_not_replaced(v152):
    commit, out = v152
    s = assemble_v152.assemble(commit, out / "characters", audit=_clean_audit)
    dm, _ = _dirs(out)
    assert s["missing_presentation"] == list(assemble_v152.PRESENTATION)
    assert not (dm / "Interview-Presentation").exists()
    assert "Interview-Presentation.pptx" in (dm / "README.md").read_text(encoding="utf-8")


def test_poc_gets_the_public_architecture_document(v152):
    """PoC 操作版放給使用者看的公開版架構文件；開發者版（含模組與路徑）只在 Developer Master。"""
    commit, out = v152
    docs = assemble_v152.DOCS
    (docs / "Architecture.pdf").write_bytes(b"developer")
    (docs / "Architecture-Public.pdf").write_bytes(b"public")
    assemble_v152.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert (poc / "Documentation" / "Architecture.pdf").read_bytes() == b"public"
    assert (dm / "Documentation" / "Architecture.pdf").read_bytes() == b"developer"
    assert not (poc / "Documentation" / "Architecture-Public.pdf").exists()


def test_gate_table_lists_each_gate(v152):
    commit, out = v152
    _write(assemble_v152.ACC / "gates.json", {"release_status": "PoC RC", "release_commit": commit[:7],
                                              "gates": [{"id": "G01", "name": "回歸", "status": "PASS", "detail": "ok", "evidence": "Tests/x.json"}]})
    md = assemble_v152.release_gate_md(commit, "PoC RC")
    assert "| G01 | 回歸 | PASS | ok | Tests/x.json |" in md and "PoC RC" in md


@pytest.mark.parametrize("rel", ["Documentation/slides.pptx", "Interview-Presentation/Interview-Presentation.pdf"])
def test_poc_scan_flags_presentation(tmp_path, rel):
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_bytes(b"x")
    assert [h["path"] for h in assemble_v152.poc_scan(tmp_path)] == [rel]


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
