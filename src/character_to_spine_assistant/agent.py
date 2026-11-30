"""Agent Adapter：以官方非互動模式呼叫 Claude Code（claude -p）或 Codex（codex exec）。不讀取也不保存任何 Token。"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

from character_to_spine import C2SError
from character_to_spine.analyzer import analyze

from . import service

AGENTS = ("claude", "codex")
PARTS_PROMPT = ("看圖片 {image}（實際尺寸：寬 {width}、高 {height} 像素，座標以此為準），依下面的格式說明寫出 {target}。只寫這一個檔，不要修改或建立其他檔案。{hint}\n\n"
                "===== parts.json 格式說明 =====\n{spec}")
MOTION_PROMPT = ("把這段動作描述換成參數倍率，只輸出一段 JSON，不要其他文字、不要改任何檔案。"
                 "格式：{{\"<動作>\": {{\"energy\": 數字, \"hair\": 數字, \"body\": 數字, \"speed\": 數字}}}}。"
                 "動作只能是 {motions}；energy 動作幅度、hair 頭髮擺動、body 身體彈性 0～2.5，speed 動畫速度 0.5～2.0，1 為預設。"
                 "目前的參數：{current}。描述：{text}")


def parts_format():
    """parts.json 的格式說明：安裝版在 bundle 的 skill/，開發時在 repo 的 skills/。直接放進提示，不依賴 Agent 端有沒有裝 Skill。"""
    base = Path(getattr(sys, "_MEIPASS", "")) / "skill" if getattr(sys, "frozen", False) else         Path(__file__).resolve().parents[2] / "skills" / "character-to-spine"
    path = base / "references" / "parts-format.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def detect(run=subprocess.run, which=None):
    which = which or shutil.which
    out = {}
    for name in AGENTS:
        path = which(name)
        if not path:
            out[name] = {"available": False, "path": None, "version": None, "detail": f"找不到 {name} 指令（未安裝或不在 PATH）"}
            continue
        try:
            r = run([path, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=30)
            ver = (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr).strip() else ""
            ok = r.returncode == 0
            out[name] = {"available": ok, "path": path, "version": ver or None,
                         "detail": f"{name} {ver}" if ok else f"{name} --version 失敗（exit={r.returncode}）"}
        except (OSError, subprocess.TimeoutExpired) as e:
            out[name] = {"available": False, "path": path, "version": None, "detail": f"{name} --version 無法執行：{e}"}
    return out


def _pick(which, run):
    found = detect(run)
    order = [which] if which else list(AGENTS)
    for name in order:
        if found.get(name, {}).get("available"):
            return name, found[name]["path"]
    return None, "；".join(found[n]["detail"] for n in order if n in found)


UNSAFE = set('&|<>^%"' + chr(13) + chr(10))  # npm 安裝的 claude／codex 是 .cmd，argv 會經過 cmd.exe 解析


def command(agent, exe, cwd, write_file=None):
    """非互動指令；提示一律走 stdin（不放 argv：.cmd 經過 cmd.exe，換行會截斷、& | % 會被當成指令）。Claude：只允許讀檔與寫入指定的一個檔（--allowedTools 的路徑規則）、拒絕 Bash 與 NotebookEdit；
    檔案權限檢查只認 Edit(路徑)，Write(路徑) 會被忽略（結束碼 0 卻沒寫檔），所以用 Edit 規則放行寫檔。
    Codex：唯讀沙箱（只要它輸出文字時）或 workspace-write 沙箱、工作目錄限定為圖片所在資料夾。不用略過權限檢查的旗標。"""
    if agent == "claude":
        tools = ["Read"] + ([f"Edit({Path(write_file).as_posix()})"] if write_file else [])
        return [exe, "-p", "--allowedTools", *tools, "--disallowedTools", "Bash", "NotebookEdit",
                "--permission-mode", "dontAsk", "--add-dir", str(cwd)]
    return [exe, "exec", "--skip-git-repo-check", "-C", str(cwd),
            "--sandbox", "workspace-write" if write_file else "read-only", "-"]


def _call(agent, exe, prompt, cwd, write_file, timeout, run):
    for path in (cwd, write_file):
        if path and UNSAFE & set(str(path)):
            return None, (f"路徑含有 & | < > ^ % \" 或換行，無法安全交給 {agent}：{path}。"
                          "請把圖片移到檔名與資料夾名稱單純的位置後重試")
    try:
        # 提示從 stdin 送入並關閉：CLI 不會等輸入而卡住
        r = run(command(agent, exe, cwd, write_file), input=prompt, cwd=str(cwd), capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f"{agent} 超過 {timeout} 秒沒有完成"
    except OSError as e:
        return None, f"{agent} 無法執行：{e}"
    if r.returncode != 0:
        return None, f"{agent} 結束碼 {r.returncode}：{(r.stderr or r.stdout).strip()[-500:]}"
    return r, None


def make_parts(image, workdir=None, hint="", which=None, timeout=600, run=subprocess.run):
    image = Path(image).resolve()
    target = image.with_name(image.stem + ".parts.json")
    agent, exe = _pick(which, run)
    if not agent:
        return {"status": "BLOCKED", "message": f"沒有可用的 Agent：{exe}", "next": "安裝並登入 Claude Code 或 Codex，或手動提供 parts.json"}
    try:
        with Image.open(image) as im:
            width, height = im.size
    except OSError as e:
        return {"status": "FAIL", "message": f"無法讀取圖片：{e}", "next": "確認檔案是 PNG 或 JPG"}
    prompt = PARTS_PROMPT.format(image=image, width=width, height=height, target=target,
                                 hint=f"使用者補充：{hint}" if hint else "", spec=parts_format())
    stamp = lambda: (target.stat().st_mtime_ns, target.read_bytes()) if target.is_file() else None
    before = stamp()  # 圖片旁已有舊的 parts.json 時，Agent 沒寫（結束碼 0）不能當成功
    r, err = _call(agent, exe, prompt, image.parent, target, timeout, run)
    if err:
        return {"status": "FAIL", "message": err, "next": "重試一次，或手動提供 parts.json", "agent": agent}
    if not target.is_file() or stamp() == before:
        tail = "\n".join((r.stderr or r.stdout or "").strip().splitlines()[-5:])
        return {"status": "FAIL", "message": f"{agent} 沒有寫出 {target.name}" + (f"：\n{tail}" if tail else ""),
                "next": "重試一次，或手動提供 parts.json", "agent": agent}
    wd = Path(workdir) if workdir else Path(service.new_project(image)["workdir"])
    try:
        a = analyze(image, wd)
    except C2SError as e:
        return {"status": "FAIL", "message": f"parts.json 驗證失敗：{e}", "next": "重試一次，或手動修正 parts.json",
                "agent": agent, "parts_file": str(target)}
    if a["status"] != "ok":
        reasons = a.get("parts_errors") or [f"缺少必要部件：{', '.join(a.get('missing_required', []))}"] or [a.get("reason", "")]
        return {"status": "FAIL", "message": "parts.json 驗證失敗：" + "；".join(reasons), "next": "重試一次，或手動修正 parts.json",
                "agent": agent, "parts_file": str(target)}
    return {"status": "ok", "message": f"{agent} 已寫出 {target.name} 並通過檢查", "agent": agent, "parts_file": str(target),
            "workdir": str(wd)}


def _parse(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("沒有 JSON")
    data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("不是物件")
    return data


def adjust_motion(workdir, text, which=None, timeout=300, run=subprocess.run, motion=None):
    """motion：使用者在介面選取的動畫；需求沒有點名其他動畫時只改這一段。"""
    wd = Path(workdir)
    if motion:
        text = f"（目前選取的動畫：{motion}；需求沒有點名其他動畫時只調整 {motion}）{text}"
    agent, exe = _pick(which, run)
    if not agent:
        return {"status": "BLOCKED", "message": f"沒有可用的 Agent：{exe}", "next": "安裝並登入 Claude Code 或 Codex，或直接拉滑桿"}
    current = service.get_params(wd)
    prompt = MOTION_PROMPT.format(motions="、".join(current), current=json.dumps(current, ensure_ascii=False), text=text)
    r, err = _call(agent, exe, prompt, wd, None, timeout, run)
    if err:
        return {"status": "FAIL", "message": err, "next": "重試一次，或直接拉滑桿", "agent": agent}
    try:
        data = _parse(r.stdout)
    except ValueError as e:
        return {"status": "FAIL", "message": f"{agent} 的輸出不是預期的 JSON（{e}）", "next": "換個說法再試，或直接拉滑桿", "agent": agent}
    changes = []
    for motion, table in data.items():
        if motion not in current or not isinstance(table, dict):
            continue
        for name, value in table.items():
            if name in service.PARAMS and isinstance(value, (int, float)) and not isinstance(value, bool):
                r = service.set_param(wd, motion, name, value)
                if r["status"] != "ok":
                    return {**r, "agent": agent, "changes": changes}
                changes.append({"motion": motion, "name": name, "value": r["params"][motion][name]})
    if not changes:
        return {"status": "FAIL", "message": f"{agent} 沒有給出可用的參數", "next": "換個說法再試，或直接拉滑桿", "agent": agent}
    return {"status": "ok", "message": f"已更新 {len(changes)} 個參數，按「套用」重算動畫", "agent": agent, "changes": changes,
            "params": service.get_params(wd)}
