"""spec: delivery-package（發佈資料夾）"""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
from package_deliverables import ROOT, package  # noqa: E402

DIRS = ["01_QuickStart", "02_Skill", "03_Characters", "04_Reports", "05_Evidence"]


def test_package_from_real_outputs(built, tmp_path):
    a, b = built("synth_a"), built("synth_b")
    evidence = tmp_path / "compare.md"
    evidence.write_text("# 比較表\n", encoding="utf-8")
    viewer = tmp_path / "viewer_evidence" / "synth_b"
    viewer.mkdir(parents=True)
    (viewer / "frame_000.png").write_bytes(b"png")
    args = ([a, b], tmp_path / "deliv")
    out = package(*args, reports=[tmp_path / "no_such_report.pdf"], evidence=[evidence], viewer_evidence=viewer.parent)
    assert sorted(p.name for p in out.iterdir()) == sorted(DIRS + ["README.md", "MANIFEST.json", "CHANGELOG.md", "LICENSES.md",
                                                                   "SHA256SUMS.txt"])

    # 檔案複製自實際輸出；每個角色含驗收報告，有 Viewer 證據的角色才有 viewer/
    char = out / "03_Characters" / "02_synth_b"
    assert (char / "spine" / "character.json").read_bytes() == (b / "spine" / "character.json").read_bytes()
    assert (char / "validation_report.json").read_bytes() == (b / "validation_report.json").read_bytes()
    assert (char / "viewer" / "frame_000.png").read_bytes() == b"png"
    assert not (out / "03_Characters" / "01_synth_a" / "viewer").exists()

    # SHA256SUMS.txt 列出其他每個檔案且全部相符；同層壓出 Character-to-Spine-v<版本>.zip
    sums = dict(reversed(ln.split("  ", 1)) for ln in (out / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines())
    assert set(sums) == {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"}
    assert all(hashlib.sha256((out / k).read_bytes()).hexdigest() == v for k, v in sums.items())
    import zipfile
    from package_deliverables import __version__
    with zipfile.ZipFile(out.parent / f"Character-to-Spine-v{__version__}.zip") as z:
        assert f"deliv/03_Characters/02_synth_b/validation_report.json" in z.namelist()
    assert list((char / "preview").glob("*_python_simulation_preview.gif")) and list((char / "layers").glob("*.png"))
    assert list((out / "02_Skill").glob("character-to-spine-skill-v*.zip"))
    assert (out / "05_Evidence" / "compare.md").read_text(encoding="utf-8") == "# 比較表\n"

    # 角色狀態：補圖的有效範圍、預覽是模擬；沒有 .spine 時不放替代檔
    status = (char / "STATUS.md").read_text(encoding="utf-8")
    assert "補圖只對這些動畫有效：" in status and "Python 模擬預覽" in status
    assert not list(out.rglob("*.spine")) and "沒有放任何替代檔" in status
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "01_QuickStart/QUICKSTART.md" in readme and "04_Reports/no_such_report.pdf" in readme  # 缺少的報告照實列出

    # 清單：每個檔案都有雜湊、大小；複製的檔案有專案相對的來源；重跑雜湊不變
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    listed = {f["path"]: f for f in manifest["files"]}
    assert set(listed) == {p.relative_to(out).as_posix() for p in out.rglob("*")
                           if p.is_file() and p.name not in ("MANIFEST.json", "SHA256SUMS.txt")}
    for path, f in listed.items():
        assert f["sha256"] == hashlib.sha256((out / path).read_bytes()).hexdigest() and f["size"] == (out / path).stat().st_size
    assert listed["02_Skill/" + next((out / "02_Skill").iterdir()).name]["source"].startswith("dist/")
    before = (out / "MANIFEST.json").read_bytes()
    package(*args, reports=[tmp_path / "no_such_report.pdf"], evidence=[evidence], viewer_evidence=viewer.parent)
    assert (out / "MANIFEST.json").read_bytes() == before


def test_package_rejects_absolute_developer_paths(built, tmp_path):
    leak = tmp_path / "notes.md"
    leak.write_text(f"輸出在 {ROOT}\\output\n", encoding="utf-8")
    out = tmp_path / "deliv"
    with pytest.raises(SystemExit, match="notes.md"):
        package([built("synth_a")], out, evidence=[leak])
    assert not out.exists()


def test_launcher_falls_back_when_skill_dir_is_read_only(tmp_path, monkeypatch):
    """Codex 沙盒中 .agents/skills/ 是唯讀的：執行環境改裝在目前專案的 .c2s-runtime/，不是失敗。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("c2s_launcher", Path(__file__).parents[1] / "skills/character-to-spine/scripts/c2s.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    monkeypatch.chdir(tmp_path)
    writable = tmp_path / "skill_ok"
    writable.mkdir()
    assert launcher.venv_dir(writable, "c2s.whl") == writable / ".venv"
    read_only = tmp_path / "no_such_dir" / "skill"  # 寫不進去
    assert launcher.venv_dir(read_only, "c2s.whl") == tmp_path / ".c2s-runtime" / ".venv"
