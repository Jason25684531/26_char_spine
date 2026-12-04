"""AI Provider 設定、送圖同意、解析快取、Agent 只讀與白話訊息（service／agent，不含 Qt）。"""
import json
import os
import subprocess
import urllib.error
from pathlib import Path

import pytest
from PIL import Image

from character_to_spine import load_json
from character_to_spine_assistant import agent, service


@pytest.fixture(autouse=True)
def own_config(monkeypatch, tmp_path):
    """設定檔、解析快取與預設輸出位置都在這個測試的暫存資料夾，不碰使用者真正的設定。"""
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg" / "assistant.json"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    real = agent.shutil.which  # 同一個 shutil：只假裝有 claude／codex，其他程式照常找
    monkeypatch.setattr(agent.shutil, "which", lambda n, *a, **k: f"C:/bin/{n}.exe" if n in agent.AGENTS else real(n, *a, **k))
    return tmp_path / "cfg"


def fake_run(answers, log, login_ok=True):
    """--version、登入檢查直接回成功；其他呼叫依序取 answers：字串＝標準輸出，例外＝丟出，callable(cmd)。"""
    def run(cmd, **k):
        log.append((cmd, k))
        if cmd[-1] == "--version":
            return subprocess.CompletedProcess(cmd, 0, "9.9.9 (fake)\n", "")
        if cmd[-1] == "status":
            return subprocess.CompletedProcess(cmd, 0 if login_ok else 1, '{"loggedIn": true, "email": "a@b.c"}', "")
        out = answers.pop(0)
        if isinstance(out, Exception):
            raise out
        if isinstance(out, subprocess.CompletedProcess):
            return out
        return out(cmd) if callable(out) else subprocess.CompletedProcess(cmd, 0, out, "")
    return run


def agent_calls(log):
    return [cmd for cmd, _ in log if cmd[-1] not in ("--version", "status")]


@pytest.fixture
def art(synth, tmp_path):
    """(圖片, 有效的 parts.json 文字)：圖片複製到單純的資料夾，旁邊沒有 parts.json。"""
    image, _ = synth("synth_b")
    img = tmp_path / "art" / image.name
    img.parent.mkdir()
    img.write_bytes(image.read_bytes())
    service.give_consent(agent.AGENTS)  # 送圖前一定要有同意；不同意的情境另外測
    return img, image.with_name(image.stem + ".parts.json").read_text(encoding="utf-8")


# ---------- 5. Provider 設定 ----------

def test_provider_settings_persist_and_reject_bad_values(own_config):
    assert service.provider_settings() == {"provider": "auto", "timeout": 600, "retries": 1, "model": ""}
    r = service.save_provider_settings("codex", 120, 2, "gpt-5")
    assert r["status"] == "ok", r
    assert service.provider_settings() == {"provider": "codex", "timeout": 120, "retries": 2, "model": "gpt-5"}
    for bad in (dict(provider="gemini"), dict(timeout=5), dict(retries=99), dict(model="x & del")):
        args = {"provider": "claude", "timeout": 300, "retries": 1, "model": "", **bad}
        assert service.save_provider_settings(**args)["status"] == "FAIL"
    assert service.provider_settings()["provider"] == "codex"  # 不合法的不寫入
    saved = load_json(own_config / "assistant.json")
    assert set(saved["ai"]) == {"provider", "timeout", "retries", "model"}  # 只存選擇，沒有憑證


def test_broken_provider_config_falls_back_to_defaults(own_config):
    own_config.mkdir()
    (own_config / "assistant.json").write_text(json.dumps({"ai": {"provider": 3, "timeout": "x", "retries": -1}}))
    assert service.provider_settings() == {"provider": "auto", "timeout": 600, "retries": 1, "model": ""}


def test_auto_provider_never_carries_a_model_name_to_either_ai(own_config):
    """自動選擇會輪流用兩家：一家的模型名稱另一家不認得，所以自動選擇一律用各 AI 的預設模型。"""
    own_config.mkdir()
    (own_config / "assistant.json").write_text(json.dumps({"ai": {"provider": "auto", "model": "gpt-5"}}))  # 舊版存的
    assert service.provider_settings()["model"] == ""
    assert service.save_provider_settings("auto", 600, 1, "opus")["status"] == "ok"
    assert service.provider_settings()["model"] == ""


def test_codex_models_lists_picker_entries_in_catalog_order():
    """Codex 模型目錄 → 給人選的模型：visibility 不是 list 的（Codex 自己內部用的）不列，依 priority 排序。"""
    catalog = {"models": [{"slug": "gpt-b", "visibility": "list", "priority": 2},
                          {"slug": "codex-auto-review", "visibility": "hide", "priority": 3},
                          {"slug": "gpt-a", "visibility": "list", "priority": 1},
                          {"slug": "bad & name", "visibility": "list", "priority": 4},
                          {"slug": "gpt-c"}]}
    assert agent.codex_models(json.dumps(catalog)) == ["gpt-a", "gpt-b", "gpt-c"]
    for broken in ("", "not json", "[]", '{"models": 3}', '{"models": [1, {"slug": 2}, {"visibility": "list"}]}'):
        assert agent.codex_models(broken) == [], broken


def test_detect_lists_codex_models_from_its_cache_and_claude_aliases_from_its_help(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    assert agent.detect(fake_run([], []))["codex"]["models"] == []  # 沒有模型目錄：只能選預設或自己輸入
    (tmp_path / "codex").mkdir()
    (tmp_path / "codex" / "models_cache.json").write_text(
        json.dumps({"models": [{"slug": "gpt-x", "visibility": "list"}]}), encoding="utf-8")
    log = []
    found = agent.detect(fake_run([], log))
    assert found["codex"]["models"] == ["gpt-x"]
    assert found["claude"]["models"] == ["fable", "opus", "sonnet"]  # claude --help 的 --model 說明列出的別名
    assert agent_calls(log) == []  # 列模型不啟動 AI、不另外執行指令


def test_consent_is_remembered_per_agent():
    assert not service.consented(["claude"])
    service.give_consent(["claude"])
    assert service.consented(["claude"]) and not service.consented(["claude", "codex"])


def test_detect_reports_installed_and_usable_without_keeping_account_output():
    found = agent.detect(fake_run([], [], login_ok=False), which=lambda n: "C:/bin/claude.exe" if n == "claude" else None)
    assert found["claude"]["installed"] and not found["claude"]["available"] and "登入" in found["claude"]["detail"]
    assert not found["codex"]["installed"] and "未安裝" in found["codex"]["detail"]
    ok = agent.detect(fake_run([], []), names=("claude",))
    assert ok["claude"]["available"] and "a@b.c" not in json.dumps(ok)  # 登入檢查的輸出不保留


# ---------- 5／6. 指定的 Provider 不改用另一家；自動依序 ----------

def test_explicit_provider_failure_never_calls_the_other(art):
    img, _ = art
    log = []
    r = agent.make_parts(img, img.parent / "wd", which="claude", retries=1,
                         run=fake_run([subprocess.CompletedProcess([], 1, "", "boom")] * 2, log))
    assert r["status"] == "FAIL" and r["agent_calls"] == 2
    assert all(Path(c[0]).stem == "claude" for c, _ in log)  # codex 連偵測都沒有


def test_explicit_provider_not_logged_in_is_blocked_without_fallback(art):
    img, _ = art
    log = []
    r = agent.make_parts(img, img.parent / "wd", which="codex", run=fake_run([], log, login_ok=False))
    assert r["status"] == "BLOCKED" and r["agent_calls"] == 0 and not agent_calls(log)


def test_auto_tries_agents_in_order(art):
    img, parts = art
    log = []
    r = agent.make_parts(img, img.parent / "wd", retries=0, run=fake_run(["沒有 JSON", parts], log))
    assert r["status"] == "ok" and r["agent"] == "codex" and r["agent_calls"] == 2, r
    assert [Path(c[0]).stem for c in agent_calls(log)] == ["claude", "codex"]


def test_auto_never_sends_the_image_to_an_ai_without_consent(art, own_config):
    """啟動時只有 Claude 可用、只同意了 Claude；之後 Codex 也登入了（沒按重新檢查）。Claude 失敗時不能改把圖片交給 Codex。"""
    img, parts = art
    (own_config / "assistant.json").unlink()
    service.give_consent(["claude"])
    log = []
    r = agent.make_parts(img, img.parent / "wd", retries=0,
                         run=fake_run([subprocess.CompletedProcess([], 1, "", "boom"), parts], log))
    assert [Path(c[0]).stem for c in agent_calls(log)] == ["claude"], r
    assert r["status"] == "FAIL" and "Codex" in r["message"] and "同意" in r["message"], r
    (own_config / "assistant.json").unlink()  # 一家都沒同意：完全不呼叫，白話說明
    log.clear()
    r = agent.make_parts(img, img.parent / "wd", retries=0, run=fake_run([parts], log))
    assert r["status"] == "BLOCKED" and not agent_calls(log) and "同意" in r["message"] and "c2s" not in r["message"], r


def test_send_point_refuses_an_image_without_consent(art, own_config):
    """送圖的出口自己把關：呼叫者忘了檢查同意也送不出去。"""
    img, _ = art
    (own_config / "assistant.json").unlink()
    log = []
    out, problem, _ = agent._call("codex", "C:/bin/codex.exe", "看圖", 5, fake_run(["{}"], log), image=img)
    assert not log and out == "" and "同意" in problem


# ---------- 6. Agent 只讀、本機寫檔 ----------

def test_agents_get_read_only_access_and_local_code_writes_validated_json(art):
    img, parts = art
    for which in ("claude", "codex"):
        log = []
        target = img.with_name(img.stem + ".parts.json")
        target.unlink(missing_ok=True)
        r = agent.make_parts(img, img.parent / "wd", which=which, model="m-1", run=fake_run([f"好的：\n```json\n{parts}\n```"], log))
        assert r["status"] == "ok" and r["cache"] == "miss" and r["agent_calls"] == 1, r
        assert load_json(target)["parts"] == json.loads(parts)["parts"]  # 本機寫出
        cmd = agent_calls(log)[0]
        assert not any("Edit(" in c or c == "workspace-write" for c in cmd), cmd
        if which == "claude":
            assert cmd[cmd.index("--allowedTools") + 1] == "Read(./**)" and "--model" in cmd and "m-1" in cmd
        else:
            assert cmd[cmd.index("--sandbox") + 1] == "read-only" and cmd[cmd.index("-m") + 1] == "m-1"
            assert img.name == Path(cmd[cmd.index("-i") + 1]).name and cmd[-1] == "-"  # 圖片（暫存資料夾裡的複本）以附件交給 Codex
        assert all(k.get("creationflags") == getattr(subprocess, "CREATE_NO_WINDOW", 0) for _, k in log)


def _sees(log, seen):
    """假 Agent 的回覆：記下它被放在哪個資料夾、那裡有哪些檔案（暫存資料夾在呼叫結束後就刪掉）。"""
    def look(answer):
        def run(cmd):
            cwd = log[-1][1]["cwd"]
            seen.append((cmd, cwd, sorted(os.listdir(cwd)), log[-1][1]["input"]))
            return subprocess.CompletedProcess(cmd, 0, answer, "")
        return run
    return look


def test_parts_agent_sees_only_the_consented_image(art):
    """同意的是這一張圖：AI 在只放了它的暫存資料夾執行，讀不到圖片旁的其他檔案；結果照樣讀回並寫出。"""
    img, parts = art
    (img.parent / "其他角色.psd").write_bytes(b"secret")
    for which in ("claude", "codex"):
        log, seen = [], []
        img.with_name(img.stem + ".parts.json").unlink(missing_ok=True)
        r = agent.make_parts(img, img.parent / "wd", which=which, refresh=True, run=fake_run([_sees(log, seen)(parts)], log))
        assert r["status"] == "ok" and load_json(img.with_name(img.stem + ".parts.json"))["parts"] == json.loads(parts)["parts"], r
        cmd, cwd, files, prompt = seen[0]
        assert Path(cwd).resolve() != img.parent.resolve() and files == [img.name]
        assert str(img) not in prompt and str(Path(cwd) / img.name) in prompt
        assert str(img.parent) not in " ".join(cmd)
        if which == "claude":
            assert cmd[cmd.index("--allowedTools") + 1] == "Read(./**)"  # 只能讀執行資料夾（實測：不給規則時也只讀得到這裡）
        else:
            assert cmd[cmd.index("-C") + 1] == cwd and cmd[cmd.index("-i") + 1] == str(Path(cwd) / img.name)
        assert not Path(cwd).exists()  # 用完就刪


def test_motion_agent_gets_no_files_at_all(workcopy):
    """動作描述只有文字：AI 在空的暫存資料夾執行，不能讀工作目錄（圖層、原圖）。"""
    wd = workcopy("synth_a")
    for which in ("claude", "codex"):
        log, seen = [], []
        r = agent.adjust_motion(wd, "更活潑", which=which, run=fake_run([_sees(log, seen)('{"happy": {"energy": 1.3}}')], log))
        assert r["status"] == "ok", r
        cmd, cwd, files, _ = seen[0]
        assert files == [] and Path(cwd).resolve() != wd.resolve() and str(wd) not in " ".join(cmd)
        if which == "claude":
            assert "--allowedTools" not in cmd and "--add-dir" not in cmd
            assert "Read" in cmd[cmd.index("--disallowedTools") + 1:cmd.index("--permission-mode")]
        else:
            assert cmd[cmd.index("-C") + 1] == cwd and "-i" not in cmd


def test_no_new_output_fails_and_old_parts_json_is_untouched(art):
    img, parts = art
    target = img.with_name(img.stem + ".parts.json")
    target.write_text(parts, encoding="utf-8")
    before = target.read_bytes()
    r = agent.make_parts(img, img.parent / "wd", which="claude", retries=0, run=fake_run(["done"], []))
    assert r["status"] == "FAIL" and target.read_bytes() == before, r


def test_invalid_output_is_not_written_and_unsupported_shows_the_reason(art):
    img, parts = art
    target = img.with_name(img.stem + ".parts.json")
    r = agent.make_parts(img, img.parent / "wd", which="claude", retries=0, run=fake_run(['{"parts": []}'], []))
    assert r["status"] == "FAIL" and not target.exists()
    out = {**json.loads(parts), "unsupported": "四足動物"}
    r = agent.make_parts(img, img.parent / "wd", which="claude", retries=0, run=fake_run([json.dumps(out)], []))
    assert r["status"] == "FAIL" and "四足動物" in r["message"] and "缺少必要部件" not in r["message"], r


def test_timeout_stops_without_retry(art):
    img, _ = art
    r = agent.make_parts(img, img.parent / "wd", which="claude", retries=3, timeout=7,
                         run=fake_run([subprocess.TimeoutExpired("claude", 7)], []))
    assert r["status"] == "FAIL" and "7 秒" in r["message"] and r["agent_calls"] == 1


def test_parse_takes_the_first_json_object_only():
    assert agent._parse('好的 {"a": 1} 說明：{不是 JSON}') == {"a": 1}
    with pytest.raises(ValueError):
        agent._parse("沒有")


# ---------- 7. 解析快取 ----------

def test_cache_hit_makes_no_agent_call(art):
    img, parts = art
    log = []
    first = agent.make_parts(img, img.parent / "wd", which="claude", run=fake_run([parts], log))
    assert first["cache"] == "miss" and len(agent_calls(log)) == 1
    img.with_name(img.stem + ".parts.json").unlink()
    log.clear()
    again = agent.make_parts(img, img.parent / "wd", which="claude", run=fake_run([], log))
    assert again["status"] == "ok" and again["cache"] == "hit" and again["agent_calls"] == 0 and not log, again
    assert load_json(img.with_name(img.stem + ".parts.json"))["parts"] == json.loads(parts)["parts"]
    log.clear()
    fresh = agent.make_parts(img, img.parent / "wd", which="claude", refresh=True, run=fake_run([parts], log))
    assert fresh["cache"] == "miss" and len(agent_calls(log)) == 1  # 「重新解析」略過快取


def test_cache_misses_for_different_content_or_prompt_version(art, monkeypatch):
    img, parts = art
    agent.make_parts(img, img.parent / "wd", which="claude", run=fake_run([parts], []))
    with Image.open(img) as im:
        changed = im.convert("RGBA")
    changed.putpixel((0, 0), (1, 2, 3, 255))
    changed.save(img)  # 同檔名、不同內容
    log = []
    agent.make_parts(img, img.parent / "wd", which="claude", run=fake_run([parts], log))
    assert len(agent_calls(log)) == 1
    monkeypatch.setattr(agent, "PROMPT_VERSION", agent.PROMPT_VERSION + "-next")
    log.clear()
    agent.make_parts(img, img.parent / "wd", which="claude", run=fake_run([parts], log))
    assert len(agent_calls(log)) == 1


def test_failed_validation_is_not_cached(art, own_config):
    img, _ = art
    agent.make_parts(img, img.parent / "wd", which="claude", retries=0, run=fake_run(['{"parts": []}'], []))
    assert not list((own_config / "analysis_cache").glob("*.json"))


def test_adjust_motion_writes_once_and_counts_calls(workcopy, monkeypatch):
    """Agent 只把描述換成參數、不寫檔；套用時在 apply_params 的交易裡一次寫入。"""
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    writes = []
    real = service._write_overrides
    monkeypatch.setattr(service, "_write_overrides", lambda *a: writes.append(1) or real(*a))
    r = agent.adjust_motion(wd, "更活潑", which="codex",
                            run=fake_run(['{"happy": {"energy": 9, "speed": 1.5}, "idle": {"hair": 1.2}}'], []))
    assert r["status"] == "ok" and r["agent_calls"] == 1 and not writes, r
    assert {(c["motion"], c["name"], c["value"]) for c in r["changes"]} == {("happy", "energy", 2.5), ("happy", "speed", 1.5),
                                                                            ("idle", "hair", 1.2)}
    assert service.apply_params(wd, changes=r["updates"])["status"] == "ok" and len(writes) == 1
    assert load_json(wd / "parts.json")["motion_overrides"] == {"happy": {"energy": 2.5, "speed": 1.5}, "idle": {"hair": 1.2}}


# ---------- 4／6. 白話訊息 ----------

def test_plain_messages_drop_commands_paths_and_codes():
    text = service.plain("沒有品質報告，請執行 c2s refine；spine_import：BLOCKED，見 C:\\Users\\me\\out\\hero\\spine\\x.json。"
                         "FileNotFoundError: 找不到")
    assert "c2s" not in text and "C:\\" not in text and "FileNotFoundError" not in text and "BLOCKED" not in text
    assert "沒有品質報告" in text and "x.json" in text


def test_plain_shortens_windows_path_with_spaces_and_keeps_following_text():
    shown = service.plain("交付資料夾：C:\\Users\\a b\\output\\人物 拷贝\\deliver 已建立，另見 D:\\out\\x.json 與 C:/a/b.png")
    assert shown == "交付資料夾：deliver 已建立，另見 x.json 與 b.png"


def test_plain_path_shortening_keeps_text_between_paths():
    assert service.plain("已從 C:\\a\\b.png 複製到 \\\\nas\\share\\c.png") == "已從 b.png 複製到 c.png"
    assert service.plain("找不到 C:\\proj\\parts.json (詳見 logs\\run.txt)") == "找不到 parts.json (詳見 logs\\run.txt)"
    assert service.plain("Failed to write C:\\out\\a.png, see logs\\err.txt") == "Failed to write a.png, see logs\\err.txt"


def test_check_explanations_name_part_problem_and_action():
    checks = [{"name": "layer_cleanliness", "status": "FAIL", "detail": "arm_l: 零碎小島 12"},
              {"name": "animations", "status": "FAIL", "detail": "happy 長度 1.2 秒，不足 2.0 秒"},
              {"name": "spine_editable", "status": "NOT_TESTED", "detail": "x"},
              {"name": "bones", "status": "PASS", "detail": ""}]
    out = service.explain_checks(checks, parts=["arm_l", "head"])
    assert [o["check"] for o in out] == ["layer_cleanliness", "animations"]
    assert "左手臂" in out[0]["part"] and "「重新拆圖」" in out[0]["action"]
    for o in out:
        assert not any(code in o["text"] for code in ("layer_cleanliness", "FAIL", "c2s"))


def test_user_facing_tables_have_no_commands_or_tracebacks():
    tables = [service.APP_FIX, service.CHECK_TEXT, service.PROVIDERS, service.STATUS_WORD,
              {"m": [service.UNEXPECTED, service.UNEXPECTED_NEXT, service.NO_NETWORK, service.BUSY]}]
    text = json.dumps(tables, ensure_ascii=False)
    assert "c2s " not in text and "Traceback" not in text


def test_missing_jar_and_no_network_are_plain_failures(monkeypatch, tmp_path):
    r = service.set_tool_paths(viewer_jar=str(tmp_path / "nope.jar"))
    assert r["status"] == "FAIL" and "detail" not in r and "未預期" not in r["message"]

    def offline(*a, **k):
        raise urllib.error.URLError(OSError("getaddrinfo failed"))
    monkeypatch.setattr(service.urllib.request, "urlopen", offline)
    monkeypatch.setenv("C2S_RUNTIME", str(tmp_path / "rt" / "runtime"))
    r = service.install_viewer()
    assert r["status"] == "FAIL" and "網路" in r["message"] and "detail" not in r, r


def test_curl_failure_is_a_plain_network_error(monkeypatch, tmp_path):
    import ssl

    def bad(*a, **k):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("expired"))
    monkeypatch.setattr(service.urllib.request, "urlopen", bad)
    monkeypatch.setattr(service.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 6, "", "Could not resolve host"))
    with pytest.raises(service.C2SError, match="網路"):
        service._download("https://x/v.jar", tmp_path / "v.jar")


# ---------- 11／13. 設定檔與預設輸出位置 ----------

def test_recent_survives_non_list(own_config):
    own_config.mkdir()
    (own_config / "assistant.json").write_text(json.dumps({"recent": 3}))
    assert service.recent() == []


def test_new_project_defaults_to_documents_not_cwd(monkeypatch, tmp_path, synth):
    image, _ = synth("synth_a")
    elsewhere = tmp_path / "started-here"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    r = service.new_project(image)
    root = tmp_path / "home" / "Documents" / "Character-to-Spine"
    assert Path(r["workdir"]) == root / image.stem and not (elsewhere / "output").exists()
    assert service.out_root() == str(root)
    assert any(c["name"] == "輸出位置" and str(root) in c["detail"] for c in service.environment())


# ---------- 9. 沒有任何 Agent 時既有角色的功能都可用 ----------

def test_existing_character_works_with_no_agent_installed(workcopy, monkeypatch, tmp_path):
    real = agent.shutil.which
    monkeypatch.setattr(agent.shutil, "which", lambda n, *a, **k: None if n in agent.AGENTS else real(n, *a, **k))
    for name in ("make_parts", "adjust_motion", "detect", "_call"):
        monkeypatch.setattr(agent, name, lambda *a, **k: pytest.fail("不需要 AI 的功能呼叫了 Agent"))
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})
    wd = workcopy("synth_a")
    assert service.open_project(wd)["status"] == "ok"
    assert service.layer_preview(wd) is not None
    assert service.apply_params(wd, changes={"happy": {"energy": 1.3, "speed": 1.2}})["status"] == "ok"
    assert service.get_params(wd)["happy"]["energy"] == 1.3
    assert service.check(wd)["status"] in ("PASS", "FAIL", "BLOCKED")
    assert service.restore(wd)["message"]  # 沒有上一版時回報無法還原；重點是不呼叫 Agent
    assert service.export_assets(wd, tmp_path / "out")["status"] == "ok"
    assert os.path.isfile(tmp_path / "out" / wd.name / "spine" / "character.json")
