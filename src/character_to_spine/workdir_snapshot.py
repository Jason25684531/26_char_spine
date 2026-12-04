"""失敗還原（設計 D3）：命令列的局部替換與 Assistant 的交易共用同一個快照範圍與還原方式。"""
from contextlib import contextmanager
from pathlib import Path

from . import C2SError, load_json
from .gen_repair import overrides_dir

# 交易範圍：階段會改寫的檔案。範圍外的檔案（使用者自己放的、預覽影片、Viewer 的歷史與狀態）不快照也不刪除
SCOPE = ("analysis.json", "parts.json", "parts.template.json", "grid_overlay.png", "source_rgba.png", "metadata.json",
         "missing_parts.json", "layer_preview.png", "repair_tasks.md", "rig.json", "animations.json", "tuning.json",
         "run_state.json", "validation_report.json", "export_report.json", "quality/quality_report.json", "layers", "masks",
         "repair_masks", "gen_inputs", "visual_review", "manual", "seethrough_candidates", "reference_candidates", "expose", "overrides",
         "spine", "incremental.json", "hq")
# expose/cache/ 以內容為鍵：還原後留著也不會被誤用，不必每次快照
_NOT_SNAPSHOT = {"history", ".published", ".staging", ".viewer.lock", "viewer_state.json", "cache"}


def outside_overrides(wd):
    """人工修補圖與補圖紀錄的資料夾是來源旁的 <圖名>.overrides/ 時回傳它，否則 None（已在 SCOPE 的 overrides/）。
    來源可以在工作目錄裡面（正式專案的 <工作目錄>/src/）：那裡不在 SCOPE，一樣要快照與還原。"""
    try:
        odir = overrides_dir(wd, load_json(wd / "parts.json"))
    except (OSError, ValueError):
        return None
    return None if odir.resolve() == (Path(wd) / "overrides").resolve() else odir


def in_scope(wd):
    wd = Path(wd)
    out = []
    for rel in SCOPE:
        p = wd / rel
        if p.is_dir():
            out += [f for f in p.rglob("*") if f.is_file() and not _NOT_SNAPSHOT & set(f.relative_to(wd).parts)]
        elif p.is_file():
            out.append(p)
    odir = outside_overrides(wd)
    return out + ([f for f in odir.rglob("*") if f.is_file()] if odir and odir.is_dir() else [])


def snapshot(wd):
    """交易範圍內的檔案內容（放記憶體；預覽與 Viewer 歷史不在範圍內）。"""
    return {p: p.read_bytes() for p in in_scope(wd)}


def rollback(wd, snap):
    """只動交易範圍內的檔案：多出來的刪掉、改過的寫回。回傳沒有還原成功的檔案（被其他程式開著時）；一個失敗不影響其他。"""
    failed = []
    for p in in_scope(wd):
        if p not in snap:
            try:
                p.unlink()
            except OSError:
                failed.append(p.as_posix())
    # character.json 最後寫：開著的 Viewer 不會讀到新 JSON 配舊 Atlas
    for p, data in sorted(snap.items(), key=lambda kv: kv[0].name == "character.json"):
        try:
            if not p.is_file() or p.read_bytes() != data:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
        except OSError:
            failed.append(p.as_posix())
    return [_rel(wd, f) for f in failed]


def _rel(wd, p):
    p = Path(p)
    return p.relative_to(wd).as_posix() if p.is_relative_to(wd) else str(p)


@contextmanager
def restore_on_error(wd):
    """區塊內任何一步失敗：交易範圍內的檔案回到開始前，再拋出原本的錯誤；有檔案寫不回去時改拋 C2SError 並列出它們。
    shortcut: 圖片旁的 overrides/ 由同一張圖的工作目錄共用，另一個工作目錄同時寫入又遇到這裡失敗時會被蓋回；要並行時改成整段持有 overrides 鎖。"""
    wd = Path(wd)
    snap = snapshot(wd)
    try:
        yield
    except BaseException as e:
        failed = rollback(wd, snap)
        if failed and isinstance(e, Exception):
            raise C2SError(f"{e}；還原時這些檔案沒有還原成功（可能被其他程式開著）：{'、'.join(failed)}。"
                           "關閉開著這些檔案的程式後再試") from e
        raise
