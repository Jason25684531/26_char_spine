"""圖片讀取、去背與 parts.json 檢查。語意辨識（哪裡是頭、手）不在這裡：由 Skill 層的 Agent 寫出 parts.json。"""
import math
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import C2SError, NeedsInput, load_json, save_json
from .rig_builder import BUST, DEFAULT_PRESET, NEVER_ABSENT, PRESETS, RESERVED_BONES, ROLES, required_parts

ALPHA_MIN = 8  # alpha 低於此值視為背景
MAX_PIXELS = 8192 * 8192  # 角色圖遠小於此；每張圖層與快照都要整張畫布的記憶體，再大就會吃光記憶體
Image.MAX_IMAGE_PIXELS = MAX_PIXELS  # 其他 Image.open 的備援：PIL 在超過兩倍時於解碼前拒絕


def load_rgba(image_path):
    """回傳 (HxWx4 uint8, alpha 來源)。沒有透明度的圖片用邊界 flood fill 去背。"""
    with Image.open(image_path) as im:  # 只讀檔頭：尺寸超過上限時在解碼、配置記憶體前就拒絕
        if im.width * im.height > MAX_PIXELS:
            raise C2SError(f"{Path(image_path).name} 尺寸 {im.width}x{im.height} 超過上限 {MAX_PIXELS:,} 像素"
                           "（約 8192x8192），請縮小後再匯入")
        rgba = np.array(im.convert("RGBA"))
    if rgba[..., 3].min() < 255:
        return rgba, "embedded"
    rgba[..., 3] = _flood_alpha(rgba[..., :3])
    return rgba, "flood-fill"


def _flood_alpha(rgb, tol=14):
    # ponytail: 只處理接近純色的背景；漸層或複雜背景請改用外部遮罩（parts.json 的 mask）。
    h, w = rgb.shape[:2]
    img = rgb.copy()  # 必須是獨立的連續記憶體；ascontiguousarray 對 1x1 切片會回傳 OpenCV 不接受的 view
    border = np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]]).astype(int)
    bg = np.median(border, axis=0)
    mask = np.zeros((h + 2, w + 2), np.uint8)
    flags = 4 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | (255 << 8)
    seeds = [(x, y) for x in range(0, w, 8) for y in (0, h - 1)] + [(x, y) for y in range(0, h, 8) for x in (0, w - 1)]
    for x, y in seeds:
        if mask[y + 1, x + 1] == 0 and np.abs(img[y, x].astype(int) - bg).max() <= tol * 2:
            cv2.floodFill(img, mask, (x, y), 0, (tol,) * 3, (tol,) * 3, flags)
    return np.where(mask[1:-1, 1:-1] > 0, 0, 255).astype(np.uint8)


def _grid_overlay(rgba, step=50):
    """原圖疊上標了像素座標的格線，讓看圖寫 parts.json 的 Agent 或人能讀出座標。"""
    h, w = rgba.shape[:2]
    a = rgba[..., 3:4].astype(float) / 255
    img = Image.fromarray((rgba[..., :3] * a + 255 * (1 - a)).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    for x in range(0, w, step):
        draw.line([(x, 0), (x, h)], fill=(0, 160, 255) if x % (step * 2) else (255, 0, 120), width=1)
        draw.text((x + 2, 2), str(x), fill=(255, 0, 120))
    for y in range(0, h, step):
        draw.line([(0, y), (w, y)], fill=(0, 160, 255) if y % (step * 2) else (255, 0, 120), width=1)
        draw.text((2, y + 2), str(y), fill=(255, 0, 120))
    return img


def _num(n):
    return isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)


def _is_point(v, size):
    """[x, y] 有限數字，且在原圖周圍一倍範圍內（允許稍微超出圖片邊緣，擋掉誤植的極端值）。"""
    w, h = size
    return (isinstance(v, (list, tuple)) and len(v) == 2 and all(_num(n) for n in v)
            and -w <= v[0] <= 2 * w and -h <= v[1] <= 2 * h)


def check_parts(parts_doc, size, base_dir):
    """回傳 (正規化後的 parts 清單, 錯誤訊息清單)。mask 路徑會轉成絕對路徑。"""
    errors, out, seen, zs = [], [], set(), {}
    w, h = size
    if not isinstance(parts_doc, dict) or not isinstance(parts_doc.get("parts"), list):
        return [], ["parts.json 必須是含有 parts 陣列的物件：{\"parts\": [...]}"]
    for i, p in enumerate(parts_doc["parts"]):
        if not isinstance(p, dict):
            errors.append(f"parts[{i}]: 每個部件必須是物件，收到 {p!r}")
            continue
        name = p.get("name", "")
        if not isinstance(name, str) or not name or not name.replace("_", "").isalnum() or not name.isascii():
            errors.append(f"parts[{i}]: name 必須是英數字與底線，收到 {name!r}")
            continue
        if name in seen:
            errors.append(f"{name}: 名稱重複")
            continue
        if name in RESERVED_BONES:
            errors.append(f"{name}: 這是骨架保留名稱，請改用其他名稱")
            continue
        seen.add(name)
        q = dict(p)
        z = p.get("z")
        if _num(z):
            if z in zs:
                errors.append(f"{name}: z={z} 與 {zs[z]} 相同，前後順序必須唯一")
            zs[z] = name
        else:
            errors.append(f"{name}: 需要數字 z（越大越前面）")
        if "role" in p and p["role"] not in ROLES:
            errors.append(f"{name}: role {p['role']!r} 不支援（可用：{', '.join(ROLES)}）")
        if "motion" in p and (not _num(p["motion"]) or p["motion"] < 0):
            errors.append(f"{name}: motion 必須是 >= 0 的數字")
        if p.get("pivot") is not None and not _is_point(p["pivot"], size):
            errors.append(f"{name}: pivot 必須是圖片範圍附近的 [x, y]")
        if "mask" in p:
            m = Path(p["mask"])
            m = m if m.is_absolute() else Path(base_dir) / m
            if not m.exists():
                errors.append(f"{name}: 找不到遮罩 {m}")
            elif Image.open(m).size != (w, h):
                errors.append(f"{name}: 遮罩尺寸 {Image.open(m).size} 與原圖 {(w, h)} 不同")
            q["mask"] = str(m.resolve())
        else:
            poly = p.get("polygon")
            if not isinstance(poly, list) or len(poly) < 3 or not all(_is_point(v, size) for v in poly):
                errors.append(f"{name}: 需要 polygon（至少 3 個 [x, y] 點，座標在圖片範圍附近）或 mask")
            elif max(v[0] for v in poly) < 0 or min(v[0] for v in poly) >= w or max(v[1] for v in poly) < 0 or min(v[1] for v in poly) >= h:
                errors.append(f"{name}: polygon 完全在圖片範圍外（圖片 {w}x{h}）")
        out.append(q)
    for q in out:  # attach：必須保持接觸的部件（品質條件，見 quality.py）
        targets = q.get("attach", [])
        q["attach"] = targets = [targets] if isinstance(targets, str) else targets
        if not isinstance(targets, list):
            errors.append(f"{q['name']}: attach 必須是部件名稱或名稱清單")
            continue
        for target in targets:
            if target not in seen or target == q["name"]:
                errors.append(f"{q['name']}: attach 指向不存在的部件 {target!r}")
    return out, errors


def check_scope(doc, names):
    """parts.json 頂層的範圍宣告：unsupported（超出支援範圍的原因）、absent（畫面上完全看不到的必要部件）。"""
    errors = []
    reason = doc.get("unsupported")
    if reason is not None and (not isinstance(reason, str) or not reason.strip()):
        errors.append("unsupported 必須是說明原因的文字，例如 \"四足動物，沒有可對應的手臂與腿\"")
    absent = doc.get("absent", [])
    if not isinstance(absent, list) or not all(isinstance(a, str) for a in absent):
        return errors + ["absent 必須是部件名稱清單，例如 [\"arm_r\"]"]
    for a in absent:
        if a in NEVER_ABSENT:
            errors.append(f"absent 不可包含 {a}：{'、'.join(NEVER_ABSENT)} 是骨架的根，看不到時請改用 unsupported 說明原因")
        elif a in names:
            errors.append(f"{a} 同時出現在 absent 與 parts，請擇一（看得到就畫範圍，完全看不到才列 absent）")
    return errors + check_motion_overrides(doc.get("motion_overrides", {}))


OVERRIDE_RANGE = (0.0, 2.5)


def check_motion_overrides(ov):
    """motion_overrides：{"happy": {"energy": 1.3, "hair": 1.5}}。energy 乘在整段動作，role 名稱只乘在該類部件。
    使用者用自然語言調整動作（「更活潑」「頭髮多擺一點」）時，由 Agent 寫入這裡。"""
    from .animation_builder import MOTIONS
    from .rig_builder import ROLES
    if not isinstance(ov, dict):
        return ["motion_overrides 必須是 {動作: {energy 或 role: 倍率}}"]
    errors = []
    for motion, table in ov.items():
        if motion not in MOTIONS:
            errors.append(f"motion_overrides 的動作 {motion} 不存在（可用：{', '.join(MOTIONS)}）")
            continue
        for key, v in (table.items() if isinstance(table, dict) else [("?", None)]):
            if key == "speed":  # 動畫速度：animation_builder 把關鍵格時間除以它
                if not _num(v) or not 0.5 <= v <= 2.0:
                    errors.append(f"motion_overrides.{motion}.speed 必須是 0.5～2.0 的倍率")
            elif key not in ("energy", "squash") and key not in ROLES:
                errors.append(f"motion_overrides.{motion} 的 {key} 不是 energy、squash、speed 或部件 role（{', '.join(ROLES)}）")
            elif not _num(v) or not OVERRIDE_RANGE[0] <= v <= OVERRIDE_RANGE[1]:
                errors.append(f"motion_overrides.{motion}.{key} 必須是 0～2.5 的倍率")
    return errors


def _invalidate(wd, reason):
    """宣告超出範圍時，移除先前成功的輸出，並寫一份不會被誤認為通過的驗證報告。"""
    for name in ("parts.json", "metadata.json", "rig.json", "animations.json", "tuning.json"):
        (wd / name).unlink(missing_ok=True)
    for d in ("layers", "spine", "quality", "preview", "repair_masks", "report"):
        shutil.rmtree(wd / d, ignore_errors=True)
    save_json(wd / "validation_report.json", {"status": "UNSUPPORTED", "reason": reason, "checks": [
        {"check": "scope", "status": "UNSUPPORTED", "detail": f"parts.json 宣告超出目前支援範圍：{reason}"}]})


LEGS = ("leg_l", "leg_r")


def resolve_preset(preset, doc, composition):
    """指定的 preset 優先；其次 parts.json 寫的；再依圖片內容：半身或截切式、或兩腳都看不到，用不建腿的半身 preset。"""
    if preset:
        return preset
    if isinstance(doc, dict) and doc.get("preset") in PRESETS:
        return doc["preset"]
    if composition in ("bust", "cropped"):
        return BUST
    if isinstance(doc, dict) and set(LEGS) <= set(doc.get("absent") or []):
        return BUST
    return DEFAULT_PRESET


def _parts_without_layers(rgba, layers, parts):
    """沒有任何圖層代表的部件（影子、特效除外）。parts：check_parts 驗證並正規化過的部件；沒有時沒有依據，回傳空清單。"""
    from .image_processor import part_mask
    from .ownership import _pairs, tag_owners
    from .rig_builder import default_role
    if not parts:
        return []
    parts = sorted(parts, key=lambda p: p["z"])
    fg = rgba[..., 3] > ALPHA_MIN
    top = np.full(fg.shape, -1, np.int32)
    for i, p in enumerate(parts):
        top[part_mask(p, fg.shape) & fg] = i
    tags = tag_owners(rgba, layers, {p["name"]: top == i for i, p in enumerate(parts)})
    for a, b in _pairs([p["name"] for p in parts]):  # 成對的 _l／_r 共用圖層（prepare 依位置分左右）
        tags[a] = tags[b] = tags[a] + tags[b]
    return [p["name"] for p in parts if not tags[p["name"]] and (p.get("role") or default_role(p["name"])) not in ("ground", "effect")]


def _seethrough(wd, fg, engine, parts=None):
    """在本機執行 See-through 分解（有快取），回傳 (紀錄, 構圖)。auto 時沒有安裝或硬體不足只記錄原因，流程照常。"""
    import hashlib
    import json
    from . import seethrough
    from .pipeline import CODE_ID
    if engine == "legacy":
        return {"status": "skipped", "reason": "--engine legacy"}, None
    h, w = fg.shape
    rgba = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    runs, errors = [], []
    second = None
    # 兩個 seed 共用；commit 每次 analyze 查一次（APP 長駐，不能記在行程裡：更新 See-through 後要看得到）
    cleared, commit = seethrough._cleared_png(wd / "source_rgba.png"), seethrough.repo_commit(seethrough.home())
    image_sha = hashlib.sha256((wd / "source_rgba.png").read_bytes()).hexdigest()
    for seed in seethrough.SEEDS:  # 一次一個子程序，跑完才換下一個
        try:
            r = seethrough.decompose(wd / "source_rgba.png", seethrough.home() / "cache", seed=seed, cleared=cleared, commit=commit)
        except seethrough.ResourceShort as e:
            if not runs:
                raise  # 暫時的：不能當成「沒有 See-through」繼續，否則這張圖會被當成做完了
            errors.append(f"seed {seed}：{str(e)[:200]}")  # 第一個 seed 已有結果：照用，不讓整張圖失敗
            break
        except seethrough.Blocked as e:
            if engine == "seethrough":
                raise
            return {"status": "blocked", "reason": str(e)}, None
        except C2SError as e:
            if not runs and "未安裝" in str(e):
                if engine == "seethrough":
                    raise
                return {"status": "not_installed", "reason": str(e)[:500]}, None
            errors.append(f"seed {seed}：{str(e)[:300]}")
            continue
        layers = seethrough.load_layers(r["dir"], (w, h))
        run = r["run"]
        keydir = Path(r["dir"]).parent
        memo = keydir.with_name(keydir.name + ".checks.json")  # 衍生檢查的結果，放在分解快取旁
        key = hashlib.sha256(json.dumps([image_sha, keydir.name, parts, CODE_ID], sort_keys=True).encode()).hexdigest()
        try:
            checks = load_json(memo) if memo.is_file() else {}
        except (OSError, ValueError):
            checks = {}
        if checks.get("key") != key:
            checks = {"key": key, "recompose_mae": seethrough.recompose_mae(rgba, layers),
                      "parts_without_layers": _parts_without_layers(rgba, layers, parts)}
            save_json(memo, checks)
        runs.append({"seed": seed, "dir": str(r["dir"]), "cached": r["cached"], "config": r["config"], "commit": run.get("commit"),
                     "stats": run.get("stats", {}), "attempts": run.get("attempts", []),
                     "recompose_mae": checks["recompose_mae"], "_layers": layers})
        missing = checks["parts_without_layers"]
        if not missing:  # 這個 seed 已涵蓋所有部件：不跑下一個（省約 10 分鐘 GPU 與記憶體）
            break
        second = {"after_seed": seed, "parts_without_layers": missing}
    if not runs:
        if engine == "seethrough":
            raise C2SError("See-through 分解失敗：" + "；".join(errors))
        return {"status": "failed", "reason": "；".join(errors)}, None
    runs.sort(key=lambda x: x["recompose_mae"])  # 重組最接近原圖的一組當主圖層：分界校正與構圖判定用它
    kind, basis = seethrough.composition(runs[0]["_layers"], fg)
    for x in runs:
        x.pop("_layers")
    return {"status": "ok", "dir": runs[0]["dir"], "config": runs[0]["config"], "runs": runs, "errors": errors,
            "composition_basis": basis, "next_seed_reason": second}, kind


def analyze(image, workdir, parts_path=None, preset=None, composition=None, engine="legacy"):
    """composition：依圖片內容判定的構圖（full／cropped／bust）。engine 不是 legacy 時先在本機執行 See-through，
    以圖層內容判定構圖，Prepare 再用同一份結果補圖。"""
    image, wd = Path(image), Path(workdir)
    if not image.exists():
        raise C2SError(f"找不到圖片：{image}")
    if preset is not None and preset not in PRESETS:
        raise C2SError(f"未知的 preset：{preset}（可用：{', '.join(PRESETS)}）")
    wd.mkdir(parents=True, exist_ok=True)
    rgba, alpha_source = load_rgba(image)
    fg = rgba[..., 3] > ALPHA_MIN
    if not fg.any():
        raise C2SError("圖片沒有前景像素")
    Image.fromarray(rgba).save(wd / "source_rgba.png")  # 工作複本，原圖不動
    _grid_overlay(rgba).save(wd / "grid_overlay.png")
    ys, xs = np.nonzero(fg)
    h, w = fg.shape
    sidecar = image.with_suffix(".parts.json")
    candidates = [Path(parts_path)] if parts_path else [sidecar, wd / "parts.json"]
    if parts_path and not Path(parts_path).exists():
        raise C2SError(f"找不到 parts 檔：{parts_path}")
    found = next((c for c in candidates if c.exists()), None)
    try:
        doc = load_json(found) if found else None
    except (ValueError, UnicodeDecodeError) as e:  # JSONDecodeError 是 ValueError
        doc, doc_error = None, f"{found.name} 不是合法的 JSON：{e}"
    else:
        doc_error = None
    pre = check_parts(doc, (w, h), found.parent) if isinstance(doc, dict) else ([], ["no parts"])
    st, kind = _seethrough(wd, fg, engine, pre[0] if not pre[1] else None)  # 驗證過的部件才拿來決定要不要跑第二個 seed
    composition = composition or kind
    preset = resolve_preset(preset, doc, composition)
    required = PRESETS[preset]["required"]
    result = {
        "image": str(image.resolve()),
        "size": [w, h],
        "alpha_source": alpha_source,
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
        "foreground_ratio": round(float(fg.mean()), 4),
        "components": int(cv2.connectedComponents(fg.astype(np.uint8))[0] - 1),
        "preset": preset,
        "composition": composition,
        "seethrough": st,
    }

    # 正式來源在圖片旁（output 可刪除）；工作目錄內的 parts.json 只是正規化複本，僅在沒有正式來源時沿用
    names, errors, absent, unsupported = [], [], [], None
    if found:
        parts, errors = check_parts(doc, (w, h), found.parent) if doc is not None else ([], [doc_error])
        names = [p["name"] for p in parts]
        if isinstance(doc, dict):
            errors += check_scope(doc, names)
        if errors:
            if found.resolve() != (wd / "parts.json").resolve():
                (wd / "parts.json").unlink(missing_ok=True)  # 不讓 prepare 讀到上一次的正規化複本
        elif doc.get("unsupported"):
            unsupported = doc["unsupported"].strip()
        else:
            absent = [a for a in doc.get("absent", []) if preset != BUST or a not in LEGS]  # 半身 preset 本來就沒有腿
            # Mesh 設定與 Assistant 調的動畫參數只寫在工作目錄這份：重寫時帶過去，參數兩邊不同用 c2s update 的三方合併
            from .incremental import RECORD, _doc, _merge
            old = load_json(wd / "parts.json") if (wd / "parts.json").is_file() else {}
            ov, mine = doc.get("motion_overrides", {}), old.get("motion_overrides", {})
            merged, conflicts = _merge(ov, mine, _doc(wd).get("source_overrides"), None,
                                       {(m, k) for d in (ov, mine) for m, t in d.items() for k in t})
            if conflicts:
                raise NeedsInput(f"動畫參數 {'、'.join(f'{m}.{k}' for m, k in conflicts)} 在 {found} 與工作目錄的值不同，"
                                 f"重新分析會蓋掉其中一邊。請先執行 c2s update -w \"{wd}\" 加 --keep-workdir 或 --from-source 選定，再重新分析")
            save_json(wd / "parts.json", {"version": 1, "image": image.name, "preset": preset, "absent": absent,
                                          "motion_overrides": merged, **({"mesh": old["mesh"]} if "mesh" in old else {}),
                                          "source": str(found.resolve()), "parts": parts},
                      force=True)  # prepare 用修改時間判斷複本是否比來源舊：內容相同也要重寫
            save_json(wd / RECORD, {**_doc(wd), "source_overrides": ov})  # 這次帶進來的正式檔值是下次三方合併的基準
    if unsupported:
        _invalidate(wd, unsupported)
        result.update(parts_file=str(found), parts=names, parts_errors=[], status="unsupported", reason=unsupported)
        save_json(wd / "analysis.json", result)
        return result
    else:
        save_json(wd / "parts.template.json", {
            "version": 1, "image": image.name, "preset": preset,
            "_說明": "座標為原圖像素（左上為原點）。polygon 要包含被其他部件遮住的範圍；z 越大越前面；"
                    "_l/_r 指畫面左／右；pivot、parent、role、motion、attach 可省略。完成後存成圖片旁的 <圖名>.parts.json 再執行 c2s run。",
            "parts": [{"name": n, "polygon": [], "z": i, "pivot": None} for i, n in enumerate(required)],
        })
    missing = [n for n in required_parts(preset, absent) if n not in names]
    result.update(parts_file=str(found) if found else None, parts=names, parts_errors=errors, missing_required=missing)
    result["status"] = "ok" if found and not errors and not missing else "needs_parts"
    if result["status"] != "ok":
        result["next_steps"] = [
            f"由 Agent（Skill）或人工看 {wd / 'grid_overlay.png'} 後撰寫 {sidecar}（與圖片同資料夾，範本：{wd / 'parts.template.json'}）",
            "必要部件：" + ", ".join(required),
            f"完成後執行：c2s run \"{image}\"",
        ]
    save_json(wd / "analysis.json", result)
    return result
