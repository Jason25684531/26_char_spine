"""Agent Adapter：以官方非互動模式呼叫 Claude Code（claude -p）或 Codex（codex exec）。不讀取也不保存任何 Token。
兩個 Agent 一律只讀：結果從標準輸出讀回，由本機程式驗證後寫檔（Agent 拿不到圖片資料夾的寫入權限）。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from character_to_spine import C2SError, load_json, save_json
from character_to_spine.analyzer import analyze

from . import service

AGENTS = ("claude", "codex")
NAMES = {"claude": "Claude Code", "codex": "Codex"}
PROMPT_VERSION = "2"  # parts 提示或輸出方式改變時遞增：解析快取跟著失效
PARTS_PROMPT = ("看圖片 {image}（實際尺寸：寬 {width}、高 {height} 像素，座標以此為準），依下面的格式說明寫出這張圖的 parts.json 內容。"
                "只輸出那一段 JSON，不要其他文字；不要建立或修改任何檔案。{hint}\n\n"
                "===== parts.json 格式說明 =====\n{spec}")
MOTION_PROMPT = ("把這段動作描述換成參數倍率，只輸出一段 JSON，不要其他文字、不要改任何檔案。"
                 "格式：{{\"<動作>\": {{\"energy\": 數字, \"hair\": 數字, \"body\": 數字, \"speed\": 數字}}}}。"
                 "動作只能是 {motions}；energy 動作幅度、hair 頭髮擺動、body 身體彈性 0～2.5，speed 動畫速度 0.5～2.0，1 為預設。"
                 "目前的參數：{current}。描述：{text}")
LOGIN = {"claude": ["auth", "status"], "codex": ["login", "status"]}  # 各 CLI 自己的非互動登入檢查
INSTALL_HELP = {"claude": "到 Claude Code 官網安裝並登入後，按「重新檢查」",
                "codex": "到 Codex 官網安裝並登入後，按「重新檢查」"}
LOGIN_HELP = "開啟它登入一次後，回到這裡按「重新檢查」"
# Claude Code 沒有不花額度就列出模型的指令：用 `claude --help` 的 --model 說明列出的別名（2.1.334 實測）
CLAUDE_MODELS = ("fable", "opus", "sonnet")
NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}  # 安裝版不跳出命令列視窗
UNSAFE = set('&|<>^%"' + chr(13) + chr(10))  # npm 安裝的 claude／codex 是 .cmd，argv 會經過 cmd.exe 解析


class _Timeout(Exception):
    pass


def parts_format():
    """parts.json 的格式說明：安裝版在 bundle 的 skill/，開發時在 repo 的 skills/。直接放進提示，不依賴 Agent 端有沒有裝 Skill。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", "")) / "skill"
    else:
        base = Path(__file__).resolve().parents[2] / "skills" / "character-to-spine"
    path = base / "references" / "parts-format.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _probe(run, cmd):
    try:
        return run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                   timeout=30, **NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _logged_in(r):
    """只看結束碼與 loggedIn 布林值；輸出可能含帳號資訊，不保存、不記錄。"""
    if r is None or r.returncode != 0:
        return False
    try:
        return json.loads(r.stdout).get("loggedIn") is not False
    except (ValueError, AttributeError):
        return True


def codex_models(text):
    """Codex 模型目錄 JSON（models_cache.json 或 codex debug models 的輸出，{"models": [{slug, visibility, priority}]}）
    → 給人選的模型名稱，依 priority 排序。visibility 不是 list 的是 Codex 內部用的（例如 codex-auto-review），不列出；
    名稱含不能放進指令的字元也不列。讀不懂就回空清單。"""
    try:
        rows = json.loads(text).get("models")
    except (ValueError, AttributeError):
        return []
    rows = [m for m in rows if isinstance(m, dict) and isinstance(m.get("slug"), str) and m["slug"]
            and service.MODEL_NAME.fullmatch(m["slug"]) and m.get("visibility", "list") == "list"] if isinstance(rows, list) else []
    return [m["slug"] for m in sorted(rows, key=lambda m: m["priority"] if isinstance(m.get("priority"), int) else 999)]


def models(name):
    """這個 AI 可選的模型（不含「預設」）。Codex 讀它自己存在本機的模型目錄（不連網、不啟動模型；
    CODEX_HOME 或使用者家目錄的 .codex），讀不到回空清單；Claude Code 用 CLI 說明裡的別名。"""
    if name == "claude":
        return list(CLAUDE_MODELS)
    try:
        return codex_models((Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "models_cache.json")
                            .read_text(encoding="utf-8"))
    except OSError:
        return []


def detect(run=subprocess.run, which=None, names=AGENTS):
    """{名稱: {installed, available（已安裝且已登入）, path, version, detail（白話）, models（能執行時：可選的模型）}}。"""
    which = which or shutil.which
    out = {}
    for name in names:
        label, path = NAMES[name], which(name)
        if not path:
            out[name] = {"installed": False, "available": False, "path": None, "version": None,
                         "detail": f"{label} 未安裝：{INSTALL_HELP[name]}"}
            continue
        r = _probe(run, [path, "--version"])
        text = (r.stdout or r.stderr or "").strip() if r else ""
        ver = text.splitlines()[0] if text else None
        if r is None or r.returncode != 0:
            out[name] = {"installed": True, "available": False, "path": path, "version": ver,
                         "detail": f"{label} 已安裝但無法執行：重新安裝後按「重新檢查」"}
            continue
        ok = _logged_in(_probe(run, [path, *LOGIN[name]]))
        out[name] = {"installed": True, "available": ok, "path": path, "version": ver, "models": models(name),
                     "detail": f"{label}（{ver}）：可以使用" if ok else f"{label} 已安裝但尚未登入：{LOGIN_HELP}"}
    return out


def _candidates(which, run):
    """指定的 Agent 只用它（失敗不改用另一家）；自動選擇依序列出所有可用的。回傳 ([(名稱, 路徑)], 不可用的說明)。"""
    names = [which] if which else list(AGENTS)
    found = detect(run, names=names)
    return [(n, found[n]["path"]) for n in names if found[n]["available"]], "；".join(found[n]["detail"] for n in names)


def command(agent, exe, cwd, image=None, model=None):
    """非互動、只讀的指令；提示一律走 stdin（不放 argv：.cmd 經過 cmd.exe，換行會截斷、& | % 會被當成指令）。
    cwd 是只放了這次要給它的圖片（或什麼都沒有）的暫存資料夾。Claude：有圖片時只能讀 cwd（只給 Read 會讓它讀得到整顆硬碟，實測），
    沒有圖片時連 Read 都不給；拒絕寫檔與 Bash。Codex：唯讀沙箱，圖片以附件交給它。不用略過權限檢查的旗標。"""
    if agent == "claude":
        return [exe, "-p", *(["--allowedTools", "Read(./**)"] if image else []), "--disallowedTools", "Bash", "Edit", "Write",
                "NotebookEdit", *([] if image else ["Read"]), "--permission-mode", "dontAsk", *(["--model", model] if model else [])]
    return [exe, "exec", *(["-i", str(image)] if image else []), "--skip-git-repo-check", "-C", str(cwd),
            "--sandbox", "read-only", *(["-m", model] if model else []), "-"]


def _unsafe(*paths):
    bad = next((p for p in paths if p and UNSAFE & set(str(p))), None)
    return (f"圖片的檔名或資料夾名稱含有 & | < > ^ % \" 等符號，無法安全交給 AI：{Path(bad).name}。"
            "請把圖片移到名稱單純的資料夾後重試") if bad else None


def _run_tree(cmd, input=None, timeout=None, capture_output=True, **k):
    """subprocess.run，但逾時時結束整棵行程樹：npm 安裝的 CLI 是 .cmd，只結束 cmd.exe 的話真正的子行程還握著輸出管線，
    run 要等它自己結束才回來（實測等待上限 2 秒、12 秒後才回）。
    shortcut: 只有 Windows 結束整棵樹（taskkill /T）；其他平台只結束直接的子行程，要支援時改用行程群組。"""
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **k) as p:
        try:
            out, err = p.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, **NO_WINDOW)
            p.kill()
            raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def _call(agent, exe, prompt, timeout, run, image=None, model=None):
    """回傳 (標準輸出, 錯誤說明, 給進階紀錄的細節)；逾時丟 _Timeout（逾時不自動重試，交給使用者決定）。
    送圖的唯一出口：使用者沒有同意交給這個 Agent 就不送（呼叫者忘了檢查也一樣）。
    Agent 在新的暫存資料夾執行，裡面只有這張圖的複本（提示裡的圖片路徑換成複本）：讀不到圖片旁與工作目錄的其他檔案。"""
    if image is not None and not service.consented([agent]):
        return "", _no_consent([agent]), ""
    with tempfile.TemporaryDirectory(prefix="c2s-ai-", ignore_cleanup_errors=True) as cwd:
        if image is not None:
            copy = Path(cwd) / Path(image).name
            shutil.copyfile(image, copy)
            prompt, image = prompt.replace(str(image), str(copy)), copy
        if agent != "claude" and UNSAFE & set(str(cwd)):  # Codex 的 argv 帶暫存路徑（-i、-C）；Claude 的不帶
            return "", "暫存資料夾的路徑含有 & | % 等符號（通常來自 Windows 帳號名稱），無法安全交給 AI", str(cwd)
        try:
            r = (_run_tree if run is subprocess.run else run)(
                command(agent, exe, cwd, image, model), input=prompt, cwd=cwd, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout, **NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise _Timeout(f"{NAMES[agent]} 超過 {timeout} 秒沒有完成，已停止；專案沒有變更") from None
        except OSError as e:
            return "", f"{NAMES[agent]} 無法執行", str(e)
        tail = "\n".join((r.stderr or r.stdout or "").strip().splitlines()[-5:])
        if r.returncode != 0:
            return "", f"{NAMES[agent]} 執行失敗", f"exit={r.returncode}\n{tail}"
        return r.stdout or "", None, tail


def _no_consent(names):
    return f"還沒有同意把圖片交給 {'、'.join(NAMES[n] for n in names)}，沒有把圖片送給它"


def _check(image, doc):
    """在暫存資料夾以核心 analyze 驗證（不動工作目錄與圖片旁的舊檔）。通過回 None，否則回白話原因。"""
    with tempfile.TemporaryDirectory() as tmp:
        cand = Path(tmp) / "candidate.parts.json"
        save_json(cand, doc)
        try:
            a = analyze(image, Path(tmp) / "wd", parts_path=cand)
        except C2SError as e:
            return f"AI 給的部件設定沒有通過檢查：{e}"
    if a["status"] == "ok":
        return None
    if a["status"] == "unsupported":
        return f"這張圖超出支援範圍：{a['reason']}"
    reasons = a.get("parts_errors") or [f"缺少必要部件：{'、'.join(a.get('missing_required') or []) or '（未列出）'}"]
    return "AI 給的部件設定沒有通過檢查：" + "；".join(reasons)


def _save_parts(image, target, doc, workdir, result):
    """寫 <圖片>.parts.json（核心與 CLI 認的正式來源）。重新解析時保留工作目錄已調整的動畫參數。"""
    wd = Path(workdir) if workdir else Path(service.new_project(image)["workdir"])
    try:
        cur = load_json(wd / "parts.json").get("motion_overrides") if (wd / "parts.json").is_file() else None
    except (OSError, ValueError, AttributeError):
        cur = None
    if cur and "motion_overrides" not in doc:
        doc = {**doc, "motion_overrides": cur}
    try:
        save_json(target, doc)
    except OSError:
        return {**result, "status": "FAIL", "message": "部件設定無法存到圖片所在的資料夾（可能是唯讀）",
                "next": "把圖片複製到「文件」等可以寫入的資料夾後重試"}
    return {**result, "status": "ok", "parts_file": str(target), "workdir": str(wd)}


def make_parts(image, workdir=None, hint="", which=None, timeout=600, run=subprocess.run, model=None, retries=0,
               refresh=False):
    """請 Agent 看圖輸出 parts.json 內容 → 核心驗證 → 寫 <圖片>.parts.json 並存入解析快取。
    which：None＝自動（依序嘗試可用的）；指定時只用它。refresh＝重新解析（略過快取）。
    回傳含 agent_calls（這次呼叫 Agent 的次數，含失敗重試）、cache（hit／miss）、agent。"""
    image = Path(image).resolve()
    target = image.with_name(image.stem + ".parts.json")
    base = {"agent": None, "agent_calls": 0, "cache": "miss"}
    bad = _unsafe(image)
    if bad:
        return {**base, "status": "FAIL", "message": bad, "next": "移動圖片後重試"}
    try:
        with Image.open(image) as im:
            width, height = im.size
    except OSError:
        return {**base, "status": "FAIL", "message": "無法讀取這張圖片", "next": "確認檔案是 PNG 或 JPG"}
    key = service.analysis_key(image, which or "auto", model, PROMPT_VERSION, hint)
    doc = None if refresh else service.cache_get(key)
    if doc is not None:
        return _save_parts(image, target, doc, workdir, {**base, "cache": "hit",
                                                         "message": "這張圖分析過了：沿用上次的結果，沒有呼叫 AI"})
    order, why = _candidates(which, run)
    # 偵測是現在做的，可能多出啟動後才登入、使用者沒同意過的 AI：只交給同意過的
    refused = [n for n, _ in order if not service.consented([n])]
    order = [(n, exe) for n, exe in order if n not in refused]
    if not order:
        return {**base, "status": "BLOCKED", "message": _no_consent(refused) if refused else f"沒有可用的 AI：{why}",
                "next": "到「AI 設定」按「重新檢查」後，再按「一鍵生成角色」同意把圖片交給它；或改為提供這張圖的部件設定檔（<圖名>.parts.json）"
                if refused else "到「AI 設定」檢查，或改為提供這張圖的部件設定檔（<圖名>.parts.json）"}
    prompt = PARTS_PROMPT.format(image=image, width=width, height=height,
                                 hint=f"使用者補充：{hint}" if hint else "", spec=parts_format())
    calls, problem, detail = 0, "", ""
    for name, exe in order:
        for _ in range(1 + retries):
            calls += 1
            try:
                out, problem, detail = _call(name, exe, prompt, timeout, run, image, model)
            except _Timeout as e:
                return {**base, "status": "FAIL", "message": str(e), "next": "按「重試」再試一次，或到「AI 設定」把等待上限調長",
                        "agent": name, "agent_calls": calls}
            if problem is None:
                try:
                    doc = _parse(out)
                except ValueError:
                    problem = f"{NAMES[name]} 沒有輸出可用的部件設定"
                else:
                    problem = _check(image, doc)
            if problem is None:
                service.cache_put(key, doc)
                return _save_parts(image, target, doc, workdir, {
                    **base, "agent": name, "agent_calls": calls,
                    "message": f"{NAMES[name]} 已分析完成並通過檢查" + (f"（呼叫 {calls} 次，含失敗重試）" if calls > 1 else "")})
    return {**base, "status": "FAIL", "message": problem + (f"；{_no_consent(refused)}" if refused else ""),
            "next": "按「重試」再試一次，或改為提供 parts.json",
            "agent": name, "agent_calls": calls, "detail": detail}


def _parse(text):
    """第一個 { 開始的那一個 JSON 物件（後面附帶的說明文字、程式碼框不影響）。"""
    text = text or ""
    start = text.find("{")
    if start < 0:
        raise ValueError("沒有 JSON")
    try:
        data, _end = json.JSONDecoder().raw_decode(text, start)
    except json.JSONDecodeError as e:
        raise ValueError(str(e)) from None
    if not isinstance(data, dict):
        raise ValueError("不是物件")
    return data


def adjust_motion(workdir, text, which=None, timeout=300, run=subprocess.run, motion=None, model=None, retries=0):
    """motion：使用者在介面選取的動畫；需求沒有點名其他動畫時只改這一段。不寫檔：回傳的 updates 交給
    service.apply_params(changes=...)，在同一個交易裡寫入並重算，失敗或取消時一起還原。"""
    wd = Path(workdir)
    if motion:
        text = f"（目前選取的動畫：{motion}；需求沒有點名其他動畫時只調整 {motion}）{text}"
    order, why = _candidates(which, run)
    if not order:
        return {"status": "BLOCKED", "message": f"沒有可用的 AI：{why}", "next": "到「AI 設定」檢查，或直接拉滑桿", "agent_calls": 0}
    current = service.get_params(wd)
    prompt = MOTION_PROMPT.format(motions="、".join(current), current=json.dumps(current, ensure_ascii=False), text=text)
    calls, problem = 0, ""
    for name, exe in order:
        for _ in range(1 + retries):
            calls += 1
            try:
                out, problem, _detail = _call(name, exe, prompt, timeout, run, model=model)
            except _Timeout as e:
                return {"status": "FAIL", "message": str(e), "next": "按「重試」再試一次，或直接拉滑桿", "agent": name, "agent_calls": calls}
            if problem is None:
                try:
                    data = _parse(out)
                except ValueError:
                    problem = f"{NAMES[name]} 的回覆看不懂"
                    continue
                changes = {m: {k: v for k, v in table.items() if k in service.PARAMS and isinstance(v, (int, float))
                               and not isinstance(v, bool)}
                           for m, table in data.items() if m in current and isinstance(table, dict)}
                changes = {m: t for m, t in changes.items() if t}
                if not changes:
                    problem = f"{NAMES[name]} 沒有給出可用的參數"
                    continue
                done = [{"motion": m, "name": k, "value": service.clamp(k, v)} for m, t in changes.items() for k, v in t.items()]
                return {"status": "ok", "message": f"已更新 {len(done)} 個參數", "agent": name, "agent_calls": calls,
                        "changes": done, "updates": changes}
    return {"status": "FAIL", "message": problem, "next": "換個說法再試，或直接拉滑桿", "agent": name, "agent_calls": calls}
