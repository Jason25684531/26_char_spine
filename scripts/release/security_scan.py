"""本機安全掃描（tasks 6.3）：原始碼不送出本機。

python scripts/release/security_scan.py <輸出資料夾> [--pip-audit <pip-audit 執行檔>]
python scripts/release/security_scan.py --redact   → 只改 docs/ 底下版控內的文字檔，把開發機路徑換成佔位字

(a) secrets.txt：版控內檔案的秘密樣式（API key、私鑰 PEM、密碼、token）與開發機路徑、使用者名稱。
    使用者名稱來自環境變數與 docs/ 內「Users\\<名稱>」的實際內容，專案根來自含 char_spine 的絕對路徑，程式裡不寫任何名稱
(b) pip_audit.txt：相依套件已知漏洞。只把 pip freeze 的「名稱==版本」交給 pip-audit 查 PyPI 漏洞資料庫，
    以 --no-deps --disable-pip 執行，不安裝任何東西；沒給 pip-audit 時記 BLOCKED
(c) dangerous_calls.txt：危險呼叫（shell 為真、os.system、eval/exec、pickle、torch.load 沒有 weights_only、
    yaml.load、extractall、tempfile.mktemp）
有發現時結束碼 1；每一行是「檔案:行號: 類別: 內容」，給人逐條判讀（是否為誤報寫在 findings.json）。
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".jar", ".exe", ".dll", ".ttf", ".otf",
               ".mp4", ".npz", ".pt", ".pth", ".safetensors", ".onnx")
SECRETS = {
    "private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "anthropic_key": re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
    "openai_key": re.compile(r"sk-(proj-)?[A-Za-z0-9]{32,}"),
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "aws_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "google_key": re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    "hf_token": re.compile(r"hf_[A-Za-z0-9]{30,}"),
    "slack_token": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "password_assign": re.compile(r"(?i)\b(password|passwd|secret|api_key|apikey|token)\s*[=:]\s*['\"][^'\"\s]{8,}['\"]"),
}
DANGEROUS = {
    "shell_true": re.compile(r"shell\s*=\s*True"),
    "os_system": re.compile(r"\bos\.(system|popen)\s*\("),
    "eval_exec": re.compile(r"(?<![.\w])(eval|exec)\s*\("),
    "pickle": re.compile(r"\b(pickle|cPickle|dill|joblib)\.loads?\s*\("),
    "torch_load": re.compile(r"\btorch\.load\s*\((?![^)]*weights_only\s*=\s*True)"),
    "yaml_load": re.compile(r"\byaml\.(load|unsafe_load)\s*\((?![^)]*SafeLoader)"),
    "extractall": re.compile(r"\.extractall\s*\("),
    "mktemp": re.compile(r"\btempfile\.mktemp\s*\("),
}


def tracked():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [ROOT / n for n in out.decode("utf-8").split("\0") if n and not n.lower().endswith(SKIP_SUFFIX)]


SEP = r"(?:\\\\|\\|/)+"  # 一般、JSON 跳脫與正斜線
COMP = r"[^\\/\s\"'`<>|*?:]+"
CS = r"[^\\/\s\"'`<>|*?:]*char_spine[^\\/\s\"'`<>|*?:]*"  # 名稱含 char_spine 的資料夾
DRIVE = r"(?<![A-Za-z0-9])(?:[A-Za-z]:|/[a-zA-Z](?=/))"
NOT_NAMES = {"public", "default", "all users", "…", "..."}


def _docs_text():
    for f in tracked():
        if f.parts[len(ROOT.parts)] == "docs":
            try:
                yield f, f.open(encoding="utf-8", newline="").read()
            except (UnicodeDecodeError, OSError):
                continue


def machine_rules():
    """[(樣式, 佔位字)]：使用者目錄 → <使用者目錄>、專案根 → <專案根>、單獨出現的使用者名稱 → <使用者>。"""
    names = {os.environ.get("USERNAME") or os.environ.get("USER") or Path.home().name}
    tops = {f"{ROOT.drive}|{ROOT.parts[1]}"} if ROOT.drive and len(ROOT.parts) > 1 else set()
    for _, text in _docs_text():
        names |= {m for m in re.findall(DRIVE + SEP + "Users" + SEP + f"({COMP})", text, re.I) if m.lower() not in NOT_NAMES}
        tops |= {f"{d}|{c}" for d, c in re.findall(f"({DRIVE}){SEP}({COMP})(?:{SEP}{COMP})*?{SEP}{CS}", text, re.I)
                 if c.lower() != "users"}
    names = sorted(n for n in names if len(n) >= 3 and not n.startswith("<"))
    rules = [(re.compile(DRIVE + SEP + "Users" + SEP + "(?:" + "|".join(map(re.escape, names)) + r")(?![\w.-])", re.I),
              "<使用者目錄>")] if names else []
    for top in sorted(tops):
        d, c = top.split("|")
        rules.append((re.compile(rf"(?<![A-Za-z0-9]){re.escape(d)}{SEP}{re.escape(c)}(?:{SEP}{CS})*(?![\w.-])", re.I),
                      "<專案根>"))
    if names:
        rules.append((re.compile(r"(?<![\w.-])(?:" + "|".join(map(re.escape, names)) + r")(?![\w-])", re.I), "<使用者>"))
    return rules


def machine_patterns():
    return re.compile("|".join(rx.pattern for rx, _ in machine_rules()) or r"(?!x)x", re.I)


def redact():
    """只改 docs/ 底下版控內的文字檔；程式與測試裡的假路徑不動。回傳 {檔案: 替換數}。"""
    rules, changed = machine_rules(), {}
    for f, text in _docs_text():
        new, total = text, 0
        for rx, place in rules:
            new, n = rx.subn(place, new)
            total += n
        if total:
            with f.open("w", encoding="utf-8", newline="") as fh:
                fh.write(new)
            changed[f.relative_to(ROOT).as_posix()] = total
    return changed


def scan_lines(files, rules, only_py=False):
    hits = []
    for f in files:
        if only_py and f.suffix != ".py" or not f.is_file():
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for kind, rx in rules.items():
                if rx.search(line):
                    hits.append(f"{f.relative_to(ROOT).as_posix()}:{i}: {kind}: {line.strip()[:160]}")
    return hits


def pip_audit(tool, outdir):
    if not tool:
        return ["BLOCKED：沒有提供 pip-audit（--pip-audit <執行檔>）"]
    freeze = subprocess.run([sys.executable, "-m", "pip", "freeze", "--exclude-editable"],
                            capture_output=True, text=True, check=True).stdout
    reqs = outdir / "requirements_frozen.txt"
    reqs.write_text("".join(l + "\n" for l in freeze.splitlines() if "==" in l), encoding="utf-8")
    r = subprocess.run([tool, "-r", str(reqs), "--no-deps", "--disable-pip", "--progress-spinner", "off"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return [f"pip-audit 結束碼 {r.returncode}", r.stdout, r.stderr]


def main(argv):
    if argv == ["--redact"]:
        changed = redact()
        print("\n".join(f"{n}\t{f}" for f, n in changed.items()) + f"\n共 {len(changed)} 個檔、{sum(changed.values())} 處")
        return 0
    outdir = Path(argv[0])
    tool = argv[argv.index("--pip-audit") + 1] if "--pip-audit" in argv else None
    outdir.mkdir(parents=True, exist_ok=True)
    files = tracked()
    secrets = scan_lines(files, {**SECRETS, "machine_path": machine_patterns()})
    calls = scan_lines([f for f in files if f.parts[len(ROOT.parts)] in ("src", "scripts", "tools", "packaging")],
                       DANGEROUS, only_py=True)
    audit = pip_audit(tool, outdir)
    rules = machine_rules()
    for name, lines in (("secrets.txt", secrets), ("dangerous_calls.txt", calls), ("pip_audit.txt", audit)):
        text = "\n".join(lines) + "\n"
        for rx, place in rules:  # 報告本身也會被交付：命中的路徑同樣遮蔽
            text = rx.sub(place, text)
        (outdir / name).write_text(text, encoding="utf-8")
    print(f"版控檔案 {len(files)} 個；秘密與路徑 {len(secrets)} 筆；危險呼叫 {len(calls)} 筆；pip-audit：{audit[0]}")
    return 1 if secrets or calls or not audit[0].endswith(" 0") else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
