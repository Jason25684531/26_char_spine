"""spec（skill-v1-4-0-exposure-driven-pipeline）：workspace-layout"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_layout", ROOT / "scripts" / "release" / "check_layout.py")
check_layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_layout)


def _project(tmp_path):
    for d in ("src/pkg", "tests", "scripts/release", "scripts/dev", "docs", "skills/x", "output/v1.4.0/acceptance/a"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "scripts/release/gate.py").write_text("print('gate')", encoding="utf-8")
    (tmp_path / "README.md").write_text("執行 `python scripts/release/gate.py`", encoding="utf-8")
    return tmp_path


def test_clean_project_passes(tmp_path):
    assert check_layout.check(_project(tmp_path)) == {}


def test_script_nobody_refers_to_is_reported(tmp_path):
    root = _project(tmp_path)
    (root / "scripts/dev/old_experiment.py").write_text("x = 1", encoding="utf-8")
    assert check_layout.check(root) == {"沒有任何引用的腳本": ["scripts/dev/old_experiment.py"]}


def test_document_pointing_at_a_missing_path_is_reported(tmp_path):
    root = _project(tmp_path)
    (root / "docs/USAGE.md").write_text("執行 `python scripts/release/gone.py --name x`", encoding="utf-8")
    assert check_layout.check(root) == {"文件提到的路徑不存在": ["docs/USAGE.md 提到 scripts/release/gone.py"]}


def test_output_outside_the_convention_is_reported(tmp_path):
    root = _project(tmp_path)
    (root / "output/v131").mkdir()
    (root / "output/v1.4.0/tmp_stuff").mkdir()
    (root / "output/_archive/anything").mkdir(parents=True)
    (root / "output/test_runs").mkdir()
    assert check_layout.check(root) == {"output/ 裡不符合命名規範的資料夾": ["output/v1.4.0/tmp_stuff", "output/v131"]}


def test_this_repository_follows_its_own_conventions():
    problems = check_layout.check(ROOT)
    problems.pop("output/ 裡不符合命名規範的資料夾", None)  # output/ 不在版控內，各台機器不同
    assert problems == {}
