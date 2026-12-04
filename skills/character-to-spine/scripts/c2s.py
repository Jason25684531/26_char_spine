"""Character-to-Spine Skill 的啟動器：找到已安裝的 c2s、核對版本與本 Skill 相同後，把參數轉給它。只用 Python 標準函式庫，
不建立執行環境、不下載也不建置核心。

python scripts/c2s.py <c2s 參數...>      例：python scripts/c2s.py run hero.png

找 c2s 的順序：環境變數 C2S_CLI（一條指令，開發時可寫成 python -m character_to_spine.cli）→ 安裝程式登記的
%LOCALAPPDATA%/character-to-spine/cli.json（{"cli": "<c2s.exe 絕對路徑>", "version": "<版本>"}）→ PoC 交付資料夾的固定位置
（本 Skill 在 <根>/Skills/character-to-spine 時，可攜版是 <根>/APP/Portable/c2s.exe）。不會掃描其他資料夾：來源不明的 c2s.exe 不執行。
"""
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
HOW = ("請先安裝 Character-to-Spine APP（安裝檔會登記 %LOCALAPPDATA%/character-to-spine/cli.json），"
       "或使用 PoC 交付資料夾的可攜版（Skills/character-to-spine 與 APP/Portable/c2s.exe 的相對位置不能變）；"
       "也可以自行指定：設定環境變數 C2S_CLI 為 c2s.exe 的完整路徑（開發時可寫成 python -m character_to_spine.cli）")


def skill_version(skill=SKILL):
    m = re.search(r'^\s*version:\s*"([^"]+)"', (Path(skill) / "SKILL.md").read_text(encoding="utf-8"), re.M)
    return m and m.group(1)


def registry():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "character-to-spine" / "cli.json"


def find_cli(skill=SKILL):
    """(指令, 登記的版本或 None, 從哪裡找到的)；找不到時 None。"""
    env = os.environ.get("C2S_CLI")
    if env:
        return [t.strip('"') for t in shlex.split(env, posix=False)], None, "環境變數 C2S_CLI"
    try:
        raw = registry().read_bytes()
        try:
            reg = json.loads(raw.decode("utf-8-sig"))
        except UnicodeDecodeError:  # 安裝程式用系統字碼頁寫檔：安裝路徑含中文時不是 UTF-8
            reg = json.loads(raw.decode("mbcs" if os.name == "nt" else "utf-8", "replace"))
        if Path(reg["cli"]).is_file():
            return [reg["cli"]], reg.get("version"), str(registry())
    except (OSError, ValueError, KeyError, TypeError):
        pass
    skill = Path(skill).resolve()
    exe = skill.parents[1] / "APP" / "Portable" / "c2s.exe"
    if skill.parent.name == "Skills" and exe.is_file():
        return [str(exe)], None, f"可攜版 {exe}"
    return None


def main(argv):
    found = find_cli()
    if not found:
        print(f"找不到已安裝的 c2s。{HOW}", file=sys.stderr)
        return 1
    cmd, have, where = found
    want = skill_version()
    try:
        # 安裝程式登記的版本與 c2s.exe 同時寫入，直接用；其他來源問 c2s 本身
        have = have or subprocess.run([*cmd, "--version"], capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=300).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"{where} 的 c2s 無法執行（{e}）。{HOW}", file=sys.stderr)
        return 1
    if have != want:
        print(f"版本不符，沒有執行：本 Skill 是 {want}，{where} 的 c2s 是 {have or '（讀不到版本）'}。"
              "請安裝同一版的 Character-to-Spine（APP 或可攜版），再用同一個發布資料夾裡 Skills/character-to-spine/ 的 install.ps1 更新 Skill。",
              file=sys.stderr)
        return 1
    return subprocess.run([*cmd, *argv]).returncode


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # Windows 管線預設 cp950，Agent 讀到的中文會變亂碼
    sys.exit(main(sys.argv[1:]))
