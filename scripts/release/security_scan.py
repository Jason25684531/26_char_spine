"""本機安全掃描（tasks 6.3）：原始碼不送出本機。

python scripts/release/security_scan.py <輸出資料夾> [--pip-audit <pip-audit 執行檔>]

(a) secrets.txt：版控內檔案的秘密樣式（API key、私鑰 PEM、密碼、token）與這台機器的路徑、使用者名稱
(b) pip_audit.txt：相依套件已知漏洞。只把 pip freeze 的「名稱==版本」交給 pip-audit 查 PyPI 漏洞資料庫，
    以 --no-deps --disable-pip 執行，不安裝任何東西；沒給 pip-audit 時記 BLOCKED
(c) dangerous_calls.txt：危險呼叫（shell=True、os.system、eval/exec、pickle、torch.load 沒有 weights_only、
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


def machine_patterns():
    user = os.environ.get("USERNAME") or os.environ.get("USER") or Path.home().name
    pats = {re.escape(str(Path.home())), re.escape(str(Path.home()).replace("\\", "/")), re.escape(str(ROOT.parent)),
            re.escape(str(ROOT.parent).replace("\\", "/")), rf"[\\/]{re.escape(user)}[\\/]"}
    return re.compile("|".join(pats), re.I)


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
    outdir = Path(argv[0])
    tool = argv[argv.index("--pip-audit") + 1] if "--pip-audit" in argv else None
    outdir.mkdir(parents=True, exist_ok=True)
    files = tracked()
    secrets = scan_lines(files, {**SECRETS, "machine_path": machine_patterns()})
    calls = scan_lines([f for f in files if f.parts[len(ROOT.parts)] in ("src", "scripts", "tools", "packaging")],
                       DANGEROUS, only_py=True)
    audit = pip_audit(tool, outdir)
    for name, lines in (("secrets.txt", secrets), ("dangerous_calls.txt", calls), ("pip_audit.txt", audit)):
        (outdir / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"版控檔案 {len(files)} 個；秘密與路徑 {len(secrets)} 筆；危險呼叫 {len(calls)} 筆；pip-audit：{audit[0]}")
    return 1 if secrets or calls or not audit[0].endswith(" 0") else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
