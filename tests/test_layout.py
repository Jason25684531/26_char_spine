"""spec（skill-v1-4-0-exposure-driven-pipeline）：workspace-layout"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_layout", ROOT / "scripts" / "release" / "check_layout.py")
check_layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_layout)


GOOD_DESC = "本 Skill 把角色圖拆圖、補圖、綁骨架並做成 Spine 動畫（Idle、Happy）。當使用者要做 Spine 動畫時使用。"


def _skill(root, name="character-to-spine", desc=GOOD_DESC, body_lines=10, folder="character-to-spine"):
    d = root / "skills" / folder
    (d / "references").mkdir(parents=True, exist_ok=True)
    head = f"---\nname: {name}\ndescription: {desc}\nmetadata:\n  version: \"1.0.0\"\n---\n"
    (d / "SKILL.md").write_text(head + "內容\n" * body_lines, encoding="utf-8")
    return d


def _project(tmp_path):
    for d in ("src/pkg", "tests", "scripts/release", "scripts/dev", "docs", "output/v1.4.0/acceptance/a"):
        (tmp_path / d).mkdir(parents=True)
    _skill(tmp_path)
    (tmp_path / "scripts/release/gate.py").write_text("print('gate')", encoding="utf-8")
    (tmp_path / "README.md").write_text("執行 `python scripts/release/gate.py`", encoding="utf-8")
    return tmp_path


def test_skill_main_file_over_200_lines_fails(tmp_path):
    root = _project(tmp_path)
    _skill(root, body_lines=200)
    assert check_layout.check(root) == {"Skill 不符合規範": ["skills/character-to-spine/SKILL.md 有 206 行，超過 200 行"]}


def test_skill_name_not_lowercase_hyphenated_fails(tmp_path):
    root = _project(tmp_path)
    _skill(root, name="Character_To_Spine")
    problems = check_layout.check(root)["Skill 不符合規範"]
    assert len(problems) == 1 and "name「Character_To_Spine」" in problems[0]


def test_skill_description_missing_trigger_words_or_when_fails(tmp_path):
    root = _project(tmp_path)
    _skill(root, desc="我可以把角色圖做成動畫。")
    problems = check_layout.check(root)["Skill 不符合規範"]
    assert any("缺少觸發詞：拆圖、補圖、綁骨架、Spine 動畫、Idle、Happy" in p for p in problems)
    assert any("何時用" in p for p in problems)
    assert any("第三人稱" in p for p in problems)


def test_skill_folder_with_extra_items_fails(tmp_path):
    root = _project(tmp_path)
    (root / "skills/character-to-spine/notes.txt").write_text("x", encoding="utf-8")
    (root / "skills/character-to-spine/.venv").mkdir()  # 執行期產物不算
    assert check_layout.check(root) == {"Skill 不符合規範": [
        "skills/character-to-spine 有規範外的項目 notes.txt（只允許 SKILL.md、install.ps1、references、scripts、seethrough-requirements.txt）"]}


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
    for d in ("v1.5.2_v2/characters", "v1.5.2_v2/Character-to-Spine-v1.5.2_v2-PoC", "work/anything"):  # 交付標籤與交付項目
        (root / "output" / d).mkdir(parents=True)
    assert check_layout.check(root) == {"output/ 裡不符合命名規範的資料夾": ["output/v1.4.0/tmp_stuff", "output/v131"]}


def test_this_repository_follows_its_own_conventions():
    problems = check_layout.check(ROOT)
    problems.pop("output/ 裡不符合命名規範的資料夾", None)  # output/ 不在版控內，各台機器不同
    assert problems == {}
