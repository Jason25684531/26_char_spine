"""spec release-v151、path-portability：Skill 安裝包的檔名、版本與內容掃描。"""
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "release"))
import build_skill  # noqa: E402
import scan_paths  # noqa: E402

from character_to_spine import __version__  # noqa: E402


def _zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def test_scan_flags_machine_paths_caches_and_weights(tmp_path):
    whl = io.BytesIO()
    with zipfile.ZipFile(whl, "w") as w:
        w.writestr("character_to_spine/x.py", "JAR = r'C:\\Software\\spine\\viewer.jar'")
        w.writestr("character_to_spine/__pycache__/x.cpython-312.pyc", b"")
    bad = _zip(tmp_path / "bad.zip", {
        "character-to-spine/SKILL.md": f"見 {Path.home()}\\proj",
        "character-to-spine/core/c.whl": whl.getvalue(),
        "character-to-spine/model.onnx": b"x",
        "character-to-spine/notes.md": "D:\\Project\\char\\out",
    })
    problems = "\n".join(scan_paths.scan(bad))
    for needle in ("SKILL.md", "c.whl!/character_to_spine/x.py", "__pycache__", "model.onnx", "notes.md"):
        assert needle in problems, needle
    clean = _zip(tmp_path / "clean.zip", {"character-to-spine/SKILL.md": "python \"<SKILL_DIR>/scripts/c2s.py\" run hero.png"})
    assert scan_paths.scan(clean) == []


def test_portable_app_zip_is_scanned_like_the_app_folder(tmp_path, monkeypatch):
    """可攜版本來就含 exe 與 DLL：解開後交給資料夾的掃描規則，不套 Skill 包「不得有第三方程式」的規則。"""
    app = "Character-to-Spine-Assistant"
    seen = []
    monkeypatch.setattr(scan_paths, "scan_onedir", lambda d: seen.append(sorted(p.name for p in d.rglob("*"))) or [])
    files = {f"{app}/{app}.exe": b"MZ", f"{app}/_internal/Qt6Core.dll": b"MZ"}
    assert scan_paths.scan(_zip(tmp_path / "app.zip", files)) == []
    assert seen == [[f"{app}.exe", "Qt6Core.dll", "_internal"]]


def test_build_produces_versioned_zip_that_passes_the_scan(tmp_path):
    dist = tmp_path / "中文 與 空白"
    out, zip_path = build_skill.build(dist)
    assert zip_path.name == f"character-to-spine-v{__version__}.zip"
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        assert f'version: "{__version__}"' in z.read("character-to-spine/SKILL.md").decode("utf-8")
    # 輕量版（D6）：c2s 由 APP 或可攜版提供，Skill 不帶核心的 wheel 或任何 Python 套件
    assert not [n for n in names if "/core/" in n or n.endswith((".whl", ".pyc", ".pyd", ".jar")) or "__pycache__" in n or "/.venv/" in n]
    assert {"character-to-spine/scripts/c2s.py", "character-to-spine/install.ps1"} <= set(names)
    assert scan_paths.scan(zip_path) == []
