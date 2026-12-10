"""spec release-v151「文件與指令一致」：SKILL.md、references 與 README 提到的每個 c2s 子命令、動作與選項都存在於 CLI；
版本號在套件、pyproject、Skill 與建置腳本之間一致。"""
import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

from character_to_spine import __version__, cli
from character_to_spine.analyzer import check_motion_overrides

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "character-to-spine"
DOCS = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md")), ROOT / "README.md"]


def cli_spec():
    """{子命令: (選項集合, 位置參數的可選值集合)}，直接取自 argparse。"""
    sub = next(a for a in cli._parser()._actions if a.dest == "command")
    spec = {}
    for name, p in sub.choices.items():
        choices = {c for a in p._actions if not a.option_strings and a.choices for c in a.choices}
        spec[name] = (set(p._option_string_actions), choices)
    return spec


def mentions(text):
    """反引號與程式碼區塊裡的 c2s 指令（含 python ".../c2s.py" 的寫法）與單獨寫出的 --選項。"""
    spans = re.findall(r"```[^\n]*\n(.*?)```", text, re.S) + re.findall(r"(?<!`)`([^`\n]+)`(?!`)", text)
    for span in spans:
        for line in span.splitlines():
            line = re.sub(r"""python\s+(["'])[^"']*c2s\.py\1""", "c2s", line)
            for cmd in re.findall(r"(?:^|[\s(→])c2s\s+([^→|；;，、]+)", line):
                yield "cmd", cmd.split()
            if re.fullmatch(r"--[a-z][a-z-]*", line.strip()):
                yield "flag", [line.strip()]


def problems():
    spec = cli_spec()
    every_flag = {f for opts, _ in spec.values() for f in opts}
    found = []
    for doc in DOCS:
        rel = doc.relative_to(ROOT).as_posix()
        for kind, tokens in mentions(doc.read_text(encoding="utf-8")):
            if kind == "flag":
                if tokens[0] not in every_flag | {"--version"}:
                    found.append((rel, None, tokens[0]))
                continue
            name = tokens[0]
            if name.startswith("<") or name in ("--version",):
                continue
            if name not in spec:
                found.append((rel, name, None))
                continue
            opts, choices = spec[name]
            if choices and len(tokens) > 1 and not tokens[1].startswith(("-", "<")) and tokens[1] not in choices:
                found.append((rel, name, tokens[1]))
            found += [(rel, name, t) for t in tokens[1:] if re.fullmatch(r"--?[a-z][a-z-]*", t) and t not in opts]
    return found


def test_every_documented_command_and_flag_exists():
    missing = problems()
    assert not missing, "\n".join(f"{d}：c2s {c or ''} {f or ''}" for d, c, f in missing)


def test_checker_catches_unknown_flags(tmp_path, monkeypatch):
    doc = tmp_path / "x.md"
    doc.write_text("`c2s export --format json` 與 `c2s run hero.png --spine-version 4.2`，`c2s viewer reload`，`--bogus`",
                   encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "DOCS", [doc])
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    assert {(c, f) for _, c, f in problems()} == {
        ("export", "--format"), ("run", "--spine-version"), ("viewer", "reload"), (None, "--bogus")}


def test_main_flow_is_short_and_advanced_options_live_in_references():
    """spec handoff-export「主要說明的長度」：日常情境各一條指令；生成式補圖的進階選項只在 references。"""
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    table = text.split("## 日常操作", 1)[1].split("\n\n", 2)[1]
    # spec skill-operation-routing：新角色、調參數、Mesh、只修一個部件、品質檢查、還原、匯出，各一列
    assert len([ln for ln in table.splitlines() if ln.startswith("| ") and "---" not in ln]) - 1 == 7
    assert "尚未併入" not in text
    for flag in ("--begin", "--reopen", "--rollback", "--unavailable", "--strategy", "--engine", "--reference", "--spine-exe"):
        assert flag not in text, flag
    assert "--spine-version" not in "".join(d.read_text(encoding="utf-8") for d in DOCS)


def test_motion_overrides_example_is_valid():
    text = (SKILL / "references" / "parts-format.md").read_text(encoding="utf-8")
    example = re.search(r'"motion_overrides": (\{.*\})\n', text).group(1)
    assert check_motion_overrides(json.loads(example)) == []


def test_versions_agree():
    sys.path.insert(0, str(ROOT / "scripts" / "release"))
    import build_assistant
    import build_skill
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" in pyproject["project"]["dynamic"]
    assert pyproject["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "character_to_spine.__version__"}
    assert build_skill.skill_version(SKILL / "SKILL.md") == __version__ == build_assistant.version()
    assert build_skill.ZIP_NAME == f"character-to-spine-v{__version__}.zip"
    assert "/DAppVersion" in (ROOT / "packaging" / "assistant.iss").read_text(encoding="utf-8")  # 安裝包版本由建置腳本傳入


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_docs_reference_existing_skill_files(doc):
    for ref in re.findall(r"references/[\w.-]+\.md", doc.read_text(encoding="utf-8")):
        assert (SKILL / ref).is_file(), f"{doc.name} 提到不存在的 {ref}"


def test_report_format_is_short_and_says_to_optimize():
    """使用者要求：回報結論先行、5 點內、表格；否定用語改「待優化」並附下一步；不寫能不能交付（由使用者判斷）。"""
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    fmt = text.split("## 回報格式", 1)[1].split("\n## ", 1)[0]
    for must in ("結論先行", "5", "待優化", "待處理", "尚未檢查", "下一步", "繁體中文", "希望對你有幫助", "好的"):
        assert must in fmt, must
    example = fmt.split("```", 2)[1]
    rows = [ln for ln in example.splitlines() if ln.startswith("| ") and "---" not in ln]
    assert 2 <= len(rows) <= 6, rows  # 表頭＋最多 5 列
    assert "待優化" in example.strip().splitlines()[0], example  # 第一句就說有幾項待優化
    for banned in ("可交付", "交付前還需", "不能交付", "未通過", "FAIL"):
        assert banned not in example, banned
    assert "逐項列出" not in text and "可交付" not in text and "交付前還需" not in text


def test_skill_paths_are_single_quoted():
    """C1 S-06：PowerShell 會展開雙引號裡的 $() 與反引號，Skill 指引的路徑一律用單引號。"""
    for doc in (SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))):
        text = doc.read_text(encoding="utf-8")
        assert not re.search(r'"<SKILL_DIR>', text), doc.name


def test_imagegen_is_mandatory_for_safe_parts_and_repo_launch_is_refused():
    """2026-12-03 使用者決定：所有角色一律走 Codex 產圖，但只限道具與後方頭髮；Agent 在本產品原始碼 repo 裡啟動要停止。"""
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    flow = text.split("## 流程（新角色）", 1)[1].split("## 回報格式", 1)[0]
    step4 = flow.split("4. ", 1)[1].split("\n5. ", 1)[0]
    for must in ("c2s consent", "c2s imagegen plan", "c2s imagegen prepare"):
        assert must in step4, must
    assert "使用者主動要求" not in text and "只有使用者明確同意後" not in text
    assert "src/character_to_spine" in text
    gen = (SKILL / "references" / "generative-repair.md").read_text(encoding="utf-8")
    assert "只有使用者主動要求時" not in gen
    # v1.5.2_v2：挑部件只靠 c2s imagegen plan，規則不再重複寫在文件裡
    for doc in ("SKILL.md", "references/generative-repair.md", "references/providers-and-limits.md"):
        body = (SKILL / doc).read_text(encoding="utf-8")
        assert "c2s imagegen plan" in body and "比所有 head" not in body, doc
    # 舊的整張圖流程不在全面授權內：不能同時寫「直接 consent」
    old = gen.split("## 流程（舊", 1)[1].split("\n## ", 1)[0]
    assert "全面授權，直接執行" not in old
    # APP 的還原、重新補圖、人工替換已開放：Skill 不能再說「尚未開放」
    for doc in ("SKILL.md", "references/providers-and-limits.md"):
        assert "尚未開放" not in (SKILL / doc).read_text(encoding="utf-8"), doc
