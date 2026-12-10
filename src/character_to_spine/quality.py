"""動畫品質檢查與自我修正（Python Simulation，不是 Spine 算圖）。

逐格量測四類問題，與初始姿勢比較：
- hole：角色內部新出現的透明破洞（閉運算後的內部空洞面積 ÷ 角色面積）
- gap：關節縫隙（部件與它最貼近的部件之間，新出現的透明夾縫像素 ÷ 兩者初始接觸區面積）
- attach：parts.json 宣告要接觸的兩個部件，重疊量 ÷ 初始姿勢的重疊量（分離）
- intrude：受約束的部件（有 attach 的部件與道具）和「初始姿勢沒有接觸」的部件新產生的重疊 ÷ 較小部件面積（穿插，
  例如吉他甩進臉）。部件前後順序本身是 parts.json 的語意判斷，程式無法自動驗證，請看 layer_preview.png
- exposure：不可靠的補圖在動畫中被看見的面積 ÷ 部件面積
- seam（另外量，不參與自動修正）：初始姿勢相接的任兩個部件之間新出現、透出背景的細縫，見 seams()

refine：有異常 → 在最差的影格逐一凍結各骨頭（hip 除外）找出改善最多的那根 → 該骨頭幅度 ×0.5 → 重做動畫。
最多 MAX_ROUNDS 輪；沒有改善就還原到最佳那輪並停止。之後把被縮小的骨頭逐一放大 √2 倍，總異常量沒有增加就保留（回升）。
各輪的量測、調整與異常影格都留在 quality/。
"""
import copy
import math
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import cleanliness, load_json, material, save_json
from .animation_builder import build_animations, duration
from .exposure import MAX_SIDE, UNCOVERED_MAX, _grow, allowed_transparency, drafts, expose, rings, scope_fingerprint
from .image_processor import write_reports
from .preview import framing, image_to_canvas, render, slot_frames, world_matrices
from .rig_builder import NON_BODY, PRESETS
from .spine_exporter import build_skeleton, export

FPS = 10
MAX_ROUNDS = 3
# 門檻（校準依據見 docs/DECISIONS.md D-31、D-32）
THRESHOLDS = {"hole": 0.003, "gap": 0.1, "attach": 0.6, "intrude": 0.02, "exposure": 0.02, "occluded": 0.2}
# occluded：手臂被前後順序較高的部件（頭髮、帽子）蓋住的面積，比初始姿勢多出手臂面積的這個比例（K-39）。
# 修法是改 parts.json 的 z，不是縮小動作，所以自動修正不處理
NOT_BY_SHRINKING = {"occluded", "exposure"}  # 露出：補那一圈或列人工，不靠縮小動作藏起來
LOWER_IS_BAD = {"attach"}  # attach 是比值越低越糟，其餘越高越糟
SHRINK_FLOOR = 0.5  # 自動修正把動作縮小的下限（v1.0 會縮到 ×0.125，動畫幾乎不動）。到下限仍有的異常列為未解決，
# 改姿勢、樞軸、圖層順序或補圖，不再縮（Spine-SKILL：只縮幅度不會讓動作變好，縮過頭會變僵硬）
# 細縫（v1.4.1 D2、D3）：半身三張的白縫很長但只有 1～3 px 寬，480 的畫面會取樣掉，「縫隙 ÷ 接觸區」的比例也低於 gap 門檻。
# 修法是擴大相鄰部件的重疊（parts.json），不是縮小動作，所以不參與自動修正
SEAM_MAX_SIDE = 1024
SEAM_ALPHA = 0.95  # 畫面不透明度低於這個值，白底上就看得到淺色線
SEAM_WIDTH = 5  # 只算寬度小於這個值（px）的縫：正常張開的大空隙不算
SEAM_MAX = 0.15  # 透出背景的量 ÷ 角色高度（docs/acceptance/v1.4.1/seam_calibration.md、DECISIONS D-98）


def violation(kind, value):
    """超出門檻多少（> 0 才是異常）。"""
    th = THRESHOLDS[kind]
    return th - value if kind in LOWER_IS_BAD else value - th


def ring_reliable(entry):
    """補上的像素露出來也看不出破綻：有露出圈的量測就以它為準，否則用整個被遮區的量測。"""
    return entry.get("exposed", {}).get("reliable", entry.get("repair_reliable", True))


def _context(wd):
    wd = Path(wd)
    meta, rig = load_json(wd / "metadata.json"), load_json(wd / "rig.json")
    canvas, origin, scale = framing(meta)
    parts = {e["name"]: e for e in meta["parts"] if "file" in e}
    return {"wd": wd, "meta": meta, "rig": rig, "canvas": canvas, "origin": origin, "scale": scale, "cache": {},
            "images": wd / "layers", "masks": wd / "repair_masks", "parts": parts,
            # 要擔心露出的補圖：「自動補、但量測為不可靠」與「已判為需人工」的草稿。可靠的補圖露出也看不出破綻；
            # 需人工的草稿在補畫前也不該露出，補畫後（--replace）沒有補圖遮罩，限制自然解除
            "exposure_parts": [n for n, e in parts.items() if e["status"] == "needs_manual"
                               or (e["status"] == "auto_repaired" and not ring_reliable(e))],
            "contacts": [(c["a"], c["b"]) for c in rig.get("contacts", [])],
            "ground": {n for n, r in rig.get("roles", {}).items() if r in NON_BODY},
            # 穿插檢查的對象：有宣告接觸的部件與道具（使用者要求手、吉他、身體不得穿插）
            "constrained": sorted({n for c in rig.get("contacts", []) for n in (c["a"], c["b"])}
                                  | {n for n, r in rig.get("roles", {}).items() if r == "prop"})}


def _slots(ctx, skel, anim, t, cache, masks_dir=None):
    """依繪製順序產生 (slot, alpha 0~1, 畫到的範圍, 變形後的補圖遮罩或 None)。變形與 preview.warp_slots 完全相同
    （整張畫面、四個通道；只變形 alpha 一個通道或縮小輸出大小，實測在 OpenCV 5.1 會差 1 ULP），
    但只在部件畫到的範圍內取 alpha：範圍外整張畫面變形的結果逐位元是 +0（兩個實際角色每一格實測），後面的運算也只算範圍內。"""
    w, h = ctx["canvas"]
    for slot, name, frame in slot_frames(skel, ctx["origin"], anim, t, ctx["scale"]):
        if name not in cache:
            img = np.array(Image.open(Path(ctx["images"]) / f"{name}.png").convert("RGBA")).astype(np.float32)
            img[..., :3] *= img[..., 3:4] / 255  # 先乘 alpha 再變形（同 warp_slots）
            mp = Path(masks_dir) / f"{name}.png" if masks_dir else None
            cache[name] = (img, np.array(Image.open(mp).convert("L")).astype(np.float32) / 255 if mp and mp.exists() else None)
        img, mask = cache[name]
        m = image_to_canvas(frame, img.shape[1], img.shape[0])
        ih, iw = img.shape[:2]
        # 圖層像素 -1～寬（雙線性內插碰得到的範圍）映到畫面上的外框，再放寬 2 px（同 exposure._seen）
        xs, ys = m @ np.array([[-1, iw, -1, iw], [-1, -1, ih, ih], [1, 1, 1, 1]], np.float64)
        box = (slice(max(0, int(np.floor(ys.min())) - 2), max(0, min(h, int(np.ceil(ys.max())) + 3))),
               slice(max(0, int(np.floor(xs.min())) - 2), max(0, min(w, int(np.ceil(xs.max())) + 3))))
        a = np.zeros((h, w), np.float32)
        buf = cache.get(("warp", h, w))  # 每一格每個部件都寫滿同一張輸出：不必每次配置、釋放一張四通道的整張畫面
        cache[("warp", h, w)] = buf = cv2.warpAffine(img, m, (w, h), dst=buf, flags=cv2.INTER_LINEAR)
        a[box] = buf[box][..., 3] / 255
        yield slot, a, box, cv2.warpAffine(mask, m, (w, h), flags=cv2.INTER_LINEAR) if mask is not None else None


def _frame(ctx, skel, anim, t, cache=None):
    slots = list(_slots(ctx, skel, anim, t, ctx["cache"] if cache is None else cache, ctx["masks"]))
    w, h = ctx["canvas"]
    every = {n: a for n, a, _, _ in slots}
    through, vis = np.ones((h, w)), {}
    for n, a, box, _ in reversed(slots):  # 由前往後：每個 slot 最後真正看得見的比例（範圍外 alpha 是 0：看得見 0、透光不變）
        vis[n] = np.zeros((h, w))
        vis[n][box] = a[box] * through[box]
        through[box] = through[box] * (1 - a[box])
    # 地面影子不是角色身體：破洞、縫隙、穿插只看身體部件；影子草稿的露出仍用 vis／masks 量
    alphas = {n: a for n, a in every.items() if n not in ctx["ground"]}
    box = {n: b for n, _, b, _ in slots}
    return {"alpha": _body(alphas, box), "alphas": alphas, "all_alphas": every, "vis": vis, "masks": {n: m for n, _, _, m in slots},
            "world": world_matrices(skel, anim, t), "dil": {}, "box": box}


def _alpha_frame(ctx, skel, anim, t):
    """_frame 中細縫會用到的部分（畫面不透明度、各部件 alpha 與範圍、骨頭矩陣）：不變形補圖遮罩、不算各部件看得見的比例。
    結果與 _frame 逐位元相同（test_quality 驗證）。"""
    slots = list(_slots(ctx, skel, anim, t, ctx.setdefault("alpha_cache", {})))
    alphas = {n: a for n, a, _, _ in slots if n not in ctx["ground"]}
    box = {n: b for n, _, b, _ in slots}
    return {"alpha": _body(alphas, box), "alphas": alphas, "world": world_matrices(skel, anim, t), "dil": {}, "box": box}


def _body(alphas, box=None):
    """1 − Π(1 − a)：逐張相乘，與 np.prod 沿第 0 軸的計算順序相同（逐位元相同），但不先疊成一個 N 張畫面大的陣列。
    box：{部件: 範圍}，範圍外 alpha 是 0，乘的是 1，所以只乘範圍內。"""
    acc = None
    for n, a in alphas.items():
        if acc is None:
            acc = 1 - a
        elif box is None:
            acc = acc * (1 - a)
        else:
            acc[box[n]] = acc[box[n]] * (1 - a[box[n]])
    return 1 - (np.prod([], axis=0) if acc is None else acc)


def _grown(f, name, k):
    """alpha > 0.5 以 k×k 膨脹。有範圍時只在範圍外加 k//2 px 內算：再外面膨脹不到，邊界外的像素也不參與膨脹（OpenCV 預設），
    結果與整張畫面計算相同。回傳 (整張畫面的結果, 可能為真的範圍)。"""
    a = f["alphas"][name]
    if name not in f.get("box", {}):
        return cv2.dilate((a > 0.5).astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool), (slice(0, a.shape[0]), slice(0, a.shape[1]))
    (y, x), r = f["box"][name], k // 2
    box = (slice(max(0, y.start - r), min(a.shape[0], y.stop + r)), slice(max(0, x.start - r), min(a.shape[1], x.stop + r)))
    out = np.zeros(a.shape, bool)
    if a[box].size:  # 部件整個移出畫面右邊或下面時範圍是空的：膨脹不到任何像素（OpenCV 不收空陣列）
        out[box] = cv2.dilate((a[box] > 0.5).astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)
    return out, box


def _meet(p, q):
    """兩個範圍的交集（沒有交集時是空的 slice）。"""
    return tuple(slice(max(a.start, b.start), min(a.stop, b.stop)) for a, b in zip(p, q))


def _dil(f, name, k):
    """(_grown 的結果, 範圍)，每一格每個部件只算一次。"""
    if (k, name) not in f["dil"]:
        f["dil"][(k, name)] = _grown(f, name, k)
    return f["dil"][(k, name)]


def _dilated(f, name):
    return _dil(f, name, 5)[0]


def _near(f, name):
    return _dil(f, name, 9)[0]


def _both(f, a, b, k):
    """兩個部件膨脹後同時為真的像素，只在兩者範圍的交集內算：(範圍, 範圍內的結果)。範圍外至少一個是假。"""
    (ma, ba), (mb, bb) = _dil(f, a, k), _dil(f, b, k)
    box = _meet(ba, bb)
    return box, ma[box] & mb[box]


def _crack(f, child, adj):
    """關節縫隙：畫面上透明、但同時離兩個部件都在 4px 內的像素（兩者之間透出背景的細縫）。
    只看畫面最後的結果：某部件離開了，但後面還有別的部件蓋著，就不算縫。(範圍, 範圍內的結果)：範圍外不會是縫。"""
    box, near = _both(f, child, adj, 9)
    return box, (f["alpha"][box] <= 0.5) & near


def _full(shape, box, crop):
    out = np.zeros(shape, bool)
    out[box] = crop
    return out


def _holes(alpha, k=3):
    """被角色完全包住（不連到畫面邊緣）的透明區域。
    先做 k px 閉運算，消掉反鋸齒造成的假縫。不用大核閉運算的原因：它會把舉手時的腋下、捲髮的凹口
    這類自然凹處也算成破洞（真實角色實測誤判，見 DECISIONS D-31）。關節處張開的凹口由 gap 逐關節量測。"""
    solid = cv2.morphologyEx((alpha > 0.5).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    outside = np.pad(1 - solid, 1, constant_values=1)
    cv2.floodFill(outside, None, (0, 0), 2)  # 從畫面邊緣灌水：灌得到的是外部背景
    return outside[1:-1, 1:-1] == 1


def _real_holes(ctx, f):
    """真正的破洞（K-24）：被包住的透明像素中，初始姿勢被某個部件蓋住、而那個部件現在已經不在這塊透明區旁邊的部分。
    初始姿勢就是背景的區域（長杖與帽簷、叉腰的手臂圍出的空間）不算：微小的動作就能讓它「圍起來或打開」，
    以前因此整塊被誤判。部件自己移開、旁邊露出它背後的背景也不算；關節處的分離由 gap 量。
    初始姿勢的位置先依 body 骨頭的變化換算到這一格（扣掉整體跳躍、蹲下與身體擺動）。
    ponytail: 移開的部件仍貼著洞口時（只移開一部分）不算；本流程的被遮區域都有補圖，這種洞只在 polygon 漏畫時出現"""
    holes = _holes(f["alpha"])
    n, lab = cv2.connectedComponents(holes.astype(np.uint8))
    if n <= 1:
        return holes
    s, (ox, oy) = ctx["scale"], ctx["origin"]
    to_canvas = np.array([[s, 0, ox], [0, -s, oy], [0, 0, 1]])
    m = (to_canvas @ f["world"]["body"] @ np.linalg.inv(ctx["setup_body"]) @ np.linalg.inv(to_canvas))[:2]
    covered = {p: cv2.warpAffine(a, m, ctx["canvas"]) > 0.5 for p, a in ctx["setup_alphas"].items()}
    kernel = np.ones((5, 5), np.uint8)
    keep = np.zeros_like(holes)
    for i in range(1, n):
        comp = lab == i
        ring = cv2.dilate(comp.astype(np.uint8), kernel).astype(bool) & ~comp
        for p, was in covered.items():
            if p not in f["alphas"] or not (_dilated(f, p) & ring).any():
                keep |= comp & was
    return keep


def _raw(ctx, f):
    """單一影格的原始量測值。"""
    # 像素數只在可能為真的範圍內數（整數，與整張畫面數的結果相同）；露出是小數加總，照整張畫面算
    raw = {("hole", "character"): float(_real_holes(ctx, f).sum())}
    for child, adj, _ in ctx["joints"]:
        raw[("gap", child)] = float(_crack(f, child, adj)[1].sum())
    for a, b in ctx["contacts"]:
        raw[("attach", f"{a}+{b}")] = float(_both(f, a, b, 5)[1].sum())
    for a, b in ctx["intrude_pairs"]:
        box = _meet(f["box"][a], f["box"][b])
        raw[("intrude", f"{a}+{b}")] = float(((f["alphas"][a][box] > 0.5) & (f["alphas"][b][box] > 0.5)).sum())
    for p in ctx["limbs"]:
        box = f["box"][p]
        raw[("occluded", p)] = float(((f["alphas"][p][box] > 0.5) & (f["vis"][p][box] < 0.5)).sum())
    for p in ctx["exposure_parts"]:
        m = f["masks"].get(p)
        raw[("exposure", p)] = float((m * f["vis"][p]).sum()) if m is not None else 0.0
    return raw


def _relative(ctx, raw, base):
    """相對初始姿勢的指標值（與 THRESHOLDS 同單位）。"""
    out = {}
    for (kind, subject), v in raw.items():
        b = base[(kind, subject)]
        if kind == "hole":
            out[(kind, subject)] = max(0.0, v - b) / ctx["char_area"]
        elif kind == "gap":  # 新增的夾縫像素 ÷ 兩者在初始姿勢的接觸區面積
            contact = next(c for ch, _, c in ctx["joints"] if ch == subject)
            out[(kind, subject)] = max(0.0, v - b) / contact
        elif kind == "attach":  # 基準為 0（縮圖後量不到接觸）時判為 0：寧可報異常，也不默默通過
            out[(kind, subject)] = v / b if b else 0.0
        elif kind == "intrude":
            a, c = subject.split("+")
            out[(kind, subject)] = max(0.0, v - b) / max(1.0, min(ctx["part_area"][a], ctx["part_area"][c]))
        else:
            out[(kind, subject)] = max(0.0, v - b) / max(1.0, ctx["part_area"][subject])
    return out


def _prepare_context(ctx, skel):
    """用初始姿勢算出基準值與各部件的鄰接關係。"""
    f = _frame(ctx, skel, None, 0.0)
    ctx["char_area"] = max(1.0, float((f["alpha"] > 0.5).sum()))
    ctx["part_area"] = {n: float((a > 0.5).sum()) for n, a in f["all_alphas"].items()}
    names = sorted(f["alphas"])
    ctx["setup_alphas"] = {n: a.astype(np.float32) for n, a in f["alphas"].items()}
    ctx["setup_body"] = f["world"]["body"]
    ctx["limbs"] = sorted(n for n, r in ctx["rig"].get("roles", {}).items() if r == "arm" and n in f["alphas"])
    setup_contacts = {(a, b) for i, a in enumerate(names) for b in names[i + 1:] if (_dilated(f, a) & _dilated(f, b)).any()}
    # 頭髮是最後面的背景層，手或道具畫在它前面是正常的，不算穿插
    backdrop = {n for n, r in ctx["rig"].get("roles", {}).items() if r == "hair"}
    ctx["intrude_pairs"] = sorted({tuple(sorted((a, o))) for a in ctx["constrained"] for o in names
                                   if o != a and o not in backdrop and tuple(sorted((a, o))) not in setup_contacts})
    # 縫隙量身體結構上的關節：必要部件依 preset（抱樂器的手仍接在肩膀上），其他部件依骨架的父骨頭；hip 視為 body。
    # 碰巧接觸更多的部件（手指碰到角）不是關節（K-24）。父部件在初始姿勢沒有接觸時（腿被裙子隔開），
    # 才退回接觸區最大的鄰接部件。接觸區面積是縫隙的正規化基準
    parent = {**{b["name"]: b.get("parent") for b in ctx["rig"]["bones"]}, **PRESETS[ctx["rig"]["preset"]]["bones"]}
    parent = {n: "body" if p == "hip" else p for n, p in parent.items()}
    # 接觸區是關節縫隙的正規化基準，以裁成露出圈之前的草稿圖層計算：裁掉的是看不到的像素，關節的大小沒有變
    full_cache = {}
    for name, path in drafts(ctx["wd"]).items():
        img = np.array(Image.open(path).convert("RGBA")).astype(np.float32)
        img[..., :3] *= img[..., 3:4] / 255
        full_cache[name] = (img, None)
    full = _frame(ctx, skel, None, 0.0, full_cache) if full_cache else f
    contact = lambda a, b: int(_both(full, a, b, 9)[1].sum())
    ctx["joints"] = []
    for child in sorted(n for n in ctx["parts"] if n not in ctx["ground"] and n != "body"):
        adj = parent.get(child)
        best = (contact(child, adj), adj) if adj in f["alphas"] else (0, None)
        if not best[0]:
            best = max(((contact(child, o), o) for o in names if o != child), default=(0, None))
        if best[0]:
            ctx["joints"].append((child, best[1], float(best[0])))
    ctx["base"] = _raw(ctx, f)


def _times(skel):
    """(動畫, 時間)：每段動畫以 FPS 逐格取樣，一定包含每個關鍵影格。"""
    for anim, data in skel["animations"].items():
        keys = {k.get("time", 0) for tls in data["bones"].values() for ks in tls.values() for k in ks}
        for t in sorted({round(i / FPS, 4) for i in range(round(duration(data) * FPS) + 1)} | keys):
            yield anim, t


def assess(ctx, skel):
    """逐格量測所有動畫。回傳 (各指標最差值, 異常清單)。
    異常的 animations 列出每一段超過門檻的動畫與那段最嚴重的一格：逐動作的驗收結論以它為準。"""
    worst, per_anim = {}, {}
    for anim, t in _times(skel):
        for key, v in _relative(ctx, _raw(ctx, _frame(ctx, skel, anim, t)), ctx["base"]).items():
            for store, k in ((worst, key), (per_anim, key + (anim,))):
                if k not in store or violation(key[0], v) > violation(key[0], store[k]["value"]):
                    store[k] = {"value": round(v, 4), "anim": anim, "t": t}
    anomalies = [{"kind": k, "subject": s, **w, "threshold": THRESHOLDS[k], "violation": round(violation(k, w["value"]), 4),
                  "animations": {a: {"value": p["value"], "t": p["t"]} for (k2, s2, a), p in sorted(per_anim.items())
                                 if (k2, s2) == (k, s) and violation(k, p["value"]) > 0}}
                 for (k, s), w in sorted(worst.items()) if violation(k, w["value"]) > 0]
    return worst, anomalies


def _seam_context(wd):
    """細縫量測的畫面（最長邊 SEAM_MAX_SIDE）、初始姿勢與要量的部件對：初始姿勢相接的每一對，不只骨架上的父子（帽簷與頭髮）。"""
    ctx = _context(wd)
    ctx["canvas"], ctx["origin"], ctx["scale"] = framing(ctx["meta"], SEAM_MAX_SIDE)
    skel = build_skeleton(wd)
    f = _alpha_frame(ctx, skel, None, 0.0)
    names = sorted(f["alphas"])
    ctx.update(setup=f, height=ctx["meta"]["bbox"][3] * ctx["scale"], bone={s["name"]: s["bone"] for s in skel["slots"]},
               pairs=[(a, b) for i, a in enumerate(names) for b in names[i + 1:] if (_dilated(f, a) & _dilated(f, b)).any()])
    return ctx, skel


def _seams(ctx, f):
    """{"a+b": (範圍, 範圍內這一格新出現的細縫)}，範圍外不會是縫。細縫：畫面透出背景、寬度小於 SEAM_WIDTH、同時緊貼兩個部件，
    而且在兩個部件各自跟著動的座標裡，初始姿勢那裡原本都有東西擋著。原圖本來就透明的凹口與鏤空，在初始姿勢就沒有東西擋，不算。"""
    s, (ox, oy) = ctx["scale"], ctx["origin"]
    to_canvas = np.array([[s, 0, ox], [0, -s, oy], [0, 0, 1]])
    setup = ctx["setup"]
    if "alpha32" not in setup:  # 每一格、每個部件都用同一張：轉一次就好
        setup["alpha32"] = setup["alpha"].astype(np.float32)
    clear = f["alpha"] < SEAM_ALPHA
    k = np.ones((SEAM_WIDTH, SEAM_WIDTH), np.uint8)
    thin = clear & cv2.morphologyEx((~clear).astype(np.uint8), cv2.MORPH_CLOSE, k).astype(bool)
    found, covered = {}, {}
    for a, b in ctx["pairs"]:
        box, m = _both(f, a, b, 9)
        m &= thin[box]
        if m.any():  # 初始姿勢的遮擋只替有候選像素的部件算（仍是整張畫面變形，與以前相同）
            for p in (a, b):
                if p not in covered:
                    bone = ctx["bone"][p]
                    w = (to_canvas @ f["world"][bone] @ np.linalg.inv(setup["world"][bone]) @ np.linalg.inv(to_canvas))[:2]
                    setup["buf"] = cv2.warpAffine(setup["alpha32"], w, ctx["canvas"], dst=setup.get("buf"))
                    covered[p] = setup["buf"] > 0.5
            m &= covered[a][box] & covered[b][box]
        found[f"{a}+{b}"] = (box, m)
    return found


def _image_bbox(ctx, mask):
    """畫面上的遮罩 → 原圖像素座標的外框 [x, y, 寬, 高]（畫面原點＝原圖的骨架原點）。"""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    s, (ox, oy), (mx, my) = ctx["scale"], ctx["origin"], ctx["meta"]["origin"]
    x0, y0 = (xs.min() - ox) / s + mx, (ys.min() - oy) / s + my
    return [round(x0), round(y0), max(1, round((xs.max() + 1 - xs.min()) / s)), max(1, round((ys.max() + 1 - ys.min()) / s))]


def seams(workdir, out_dir=None, motions=None, parts=None):
    """逐格量每一對部件之間新出現的細縫。值＝透出背景的量（每個像素以 1−不透明度加權）÷ 角色高度，
    約等於「完全透明、1 px 寬的縫，長度是角色高度的幾倍」。回傳每一對、每段動畫最嚴重的一格（worst，含原圖座標 bbox），
    超過 SEAM_MAX 的列在 found；out_dir 有給時另存標出細縫的影格。motions／parts：只量這些動畫、含這些部件的部件對。"""
    ctx, skel = _seam_context(workdir)
    if motions:
        skel["animations"] = {k: v for k, v in skel["animations"].items() if k in motions}
    if parts:
        ctx["pairs"] = [p for p in ctx["pairs"] if set(p) & set(parts)]
    worst = {f"{a}+{b}": {} for a, b in ctx["pairs"]}
    for anim, t in _times(skel):
        f = _alpha_frame(ctx, skel, anim, t)
        for pair, (box, m) in _seams(ctx, f).items():
            # 只取範圍內：選到的像素與順序和整張畫面相同（逐列），加總逐位元相同
            v = round(float((1 - f["alpha"][box])[m].sum()) / ctx["height"], 4)
            if v > worst[pair].get(anim, {"value": -1.0})["value"]:
                worst[pair][anim] = {"value": v, "t": t, "bbox": _image_bbox(ctx, _full(f["alpha"].shape, box, m))}
    found = [{"kind": "seam", "subject": pair, "anim": anim, **w, "threshold": SEAM_MAX}
             for pair, by in worst.items() for anim, w in by.items() if w["value"] > SEAM_MAX]
    for a in found if out_dir else []:
        a["frame"] = _save_frame(ctx, skel, a, Path(out_dir))
    return {"max_side": SEAM_MAX_SIDE, "threshold": SEAM_MAX, "found": found, "worst": worst}


FRAGMENT_FRAC = 0.05  # art_inventory 用來分小碎片與大離體塊；品質檢查不論大小都報（DUST_PX 以下的碎屑切圖時已刪掉）
RESIDUE_GAP = 4  # 半透明像素離不透明主體超過這麼多 px 才算殘影：正常的柔邊在 cleanliness 的 fringe_px 門檻 3.5 px 以內
RESIDUE_ALPHA = 128


def _components(mask, keep):
    """mask 的 8 連通區塊中 keep(面積, 是否最大) 為真的那些：[(像素數, [x, y, 寬, 高])]。"""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    big = int(stats[1:, 4].argmax()) + 1 if n > 1 else 0
    return [(int(stats[i, 4]), [int(v) for v in stats[i, :4]]) for i in range(1, n) if keep(stats[i, 4], i == big)]


def _layer_defects(wd, entries, names):
    """圖層本身的缺陷（任何動畫都看得到）：浮空碎片（沒連到最大塊的區塊，不論大小）與半透明殘影。座標為原圖像素。
    names 不含特效與影子：它們本來就由許多碎塊組成。"""
    out = []
    for n in names:
        e = entries[n]
        alpha = np.array(Image.open(wd / e["file"]).convert("RGBA"))[..., 3]
        opaque = alpha > 0
        k = 2 * RESIDUE_GAP + 1
        near = cv2.dilate((alpha >= RESIDUE_ALPHA).astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)
        found = [("fragment", c) for c in _components(opaque, lambda a, biggest: not biggest)]
        found += [("residue", c) for c in _components(opaque & (alpha < RESIDUE_ALPHA) & ~near, lambda a, _: a >= cleanliness.SMALL_MIN)]
        out += [{"kind": kind, "part": n, "animation": None, "t": None, "px": px, "bbox": [e["x"] + x, e["y"] + y, w, h]}
                for kind, (px, (x, y, w, h)) in found]
    return out


def _setup_defects(wd, entries, names):
    """初始姿勢的局部比對：圖層照原位疊起來（layers/，依 z）與原圖比，只看一個部件的範圍。validate 的 setup_pose 是整張圖的
    平均，一個部件的小範圍改動會被稀釋。像素在部件之間搬移、疊起來與原圖相同時不算。差異＝白底上的顏色差與 alpha 差取大者，
    門檻沿用 validator.SETUP_POSE_MAX_MAE（範圍內平均）。
    - protected（Protected Mask）：這個部件在原圖看得見的像素（masks/<部件>.visible.png）疊出來和原圖不同
    - intrudes：這個部件是最上層不透明圖層、原圖卻顯示為別的部件的像素，疊出來和原圖不同（補圖蓋到別的部件）"""
    from .analyzer import ALPHA_MIN
    from .image_processor import composite
    from .validator import SETUP_POSE_MAX_MAE
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    h, w = src.shape[:2]
    order = sorted((e for e in entries.values() if (wd / e["file"]).exists()), key=lambda e: e["z"])
    lays = {e["name"]: np.array(Image.open(wd / e["file"]).convert("RGBA")) for e in order}
    got, ref = composite([(lays[e["name"]], e["x"], e["y"]) for e in order], (w, h)), composite([(src, 0, 0)], (w, h))
    diff = np.maximum(np.abs(got[0] - ref[0]).mean(axis=2) / 255, np.abs(got[1] - ref[1]))
    vis = {n: np.array(Image.open(p)) > 0 for n in lays if (p := wd / "masks" / f"{n}.visible.png").exists()}
    top = np.full((h, w), "", object)  # 每個像素最上層的不透明圖層
    for e in order:
        lay = lays[e["name"]][:h - e["y"], :w - e["x"]]
        top[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]][lay[..., 3] > 127] = e["name"]
    out = []
    for n in names:
        if n not in vis:
            continue
        others = np.any([m for o, m in vis.items() if o != n], axis=0) if len(vis) > 1 else np.zeros((h, w), bool)
        for kind, region in (("protected", vis[n] & (src[..., 3] > ALPHA_MIN)), ("intrudes", (top == n) & others & (src[..., 3] == 255))):
            if region.any() and diff[region].mean() > SETUP_POSE_MAX_MAE:
                ys, xs = np.nonzero(region & (diff > 0))
                out.append({"kind": kind, "part": n, "animation": None, "t": None, "px": int(len(xs)),
                            "value": round(float(diff[region].mean()), 4), "threshold": SETUP_POSE_MAX_MAE,
                            "bbox": [int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1]})
    return out


def _uncovered(wd, meta, entries, skel, names):
    """動畫會露出、圖層卻沒有內容的地方（例如局部補圖沒有擴大時相鄰部件的露出圈），逐段動畫回報部件與位置。
    透明是正確外形的像素（exposure.allowed_transparency：新外形的外側、髮絲間隙、原圖背景）不算 uncovered；
    其中只有 See-through 候選支持、原圖那裡不是背景的透明，量超過同一個門檻時回報 review（See-through 是候選，不是答案：設計 D5、D8）。"""
    from .analyzer import ALPHA_MIN
    background = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))[..., 3] <= ALPHA_MIN
    canvas, origin, scale = framing(meta, MAX_SIDE)
    layers = {n: np.array(Image.open(wd / e["file"]).convert("RGBA")) for n, e in entries.items()}
    hidden = {}
    for n in names:
        region = wd / "masks" / f"{n}.repair.png"
        if region.exists() and entries[n].get("role") != "ground":
            e, lay = entries[n], layers[n]
            hidden[n] = (np.array(Image.open(region)) > 0)[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]]
            hidden[n] = np.pad(hidden[n], [(0, lay.shape[0] - hidden[n].shape[0]), (0, lay.shape[1] - hidden[n].shape[1])])
    allowed = {n: allowed_transparency(wd, meta, entries[n], layers[n][..., 3]) for n in hidden}
    out = []
    for anim in skel["animations"]:
        one = {**skel, "animations": {anim: skel["animations"][anim]}}
        raw = rings(one, layers, hidden, canvas, origin, scale, 0)[1]
        for n, seen in raw.items():
            opaque, e = layers[n][..., 3] > 0, entries[n]
            st_only = allowed[n] & _on_canvas(~background, {"x": -e["x"], "y": -e["y"]}, opaque.shape)  # 畫面外算背景
            for kind, bare, extra in (("uncovered", seen & ~opaque & ~allowed[n], {}),
                                      ("review", seen & ~opaque & st_only, {"from": None, "basis": ["seethrough_transparency"]})):
                if bare.sum() > UNCOVERED_MAX * opaque.sum():
                    ys, xs = np.nonzero(bare)
                    out.append({"kind": kind, "part": n, "animation": anim, "t": None, **extra, "px": int(bare.sum()),
                                "ratio": round(float(bare.sum() / max(1, opaque.sum())), 4),
                                "bbox": [e["x"] + int(xs.min()), e["y"] + int(ys.min()), int(xs.max() - xs.min()) + 1,
                                         int(ys.max() - ys.min()) + 1]})
    return out


# 純度（final-consolidation 設計 D5）：每個不透明像素由各來源分別投票（校準見 docs/acceptance/v1.5.1_final/art/purity_calibration.md）
PURITY_COLOR = 24  # 圖層與原圖每個色版的差都在這以內＝「與原圖該位置幾乎相同」（複製來的像素）
PURITY_EDGE = 2  # 自己看得見的範圍外這幾 px 不投票：反鋸齒與切圖時的邊緣像素
SEETHROUGH_EDGE = 3  # See-through 候選的輪廓與原圖差幾 px 是常態：自己的候選先放寬這麼多
PURITY_MIN_PX = 30  # 一個部件、一種缺陷、一個來源部件合計少於這麼多像素不報
PURITY_CONTRAST = 48  # 原圖那裡的顏色與部件自己附近的顏色差不到這麼多：補圖本來就可能補成這樣，「與原圖相同」不算複製的證據
PURITY_SIGMA = 12  # 部件自己附近的顏色：看得見的像素以這個半徑（px）加權平均
PURITY_KINDS = ("foreign", "overfill", "review")
BLOCKING = ("uncovered", "protected", "intrudes", *PURITY_KINDS)  # 有這些缺陷的圖層不得發布：露出空白、改到原圖看得見的像素、蓋到別的部件、不純


def _png(path, mode=None):
    return np.array(Image.open(path).convert(mode) if mode else Image.open(path)) if Path(path).exists() else None


def _on_canvas(arr, e, shape):
    """圖層座標的陣列放到原圖畫面上（超出畫面的部分丟掉）。"""
    h, w = shape
    out = np.zeros((h, w) + arr.shape[2:], arr.dtype)
    y, x = e["y"], e["x"]
    y0, x0, y1, x1 = max(0, y), max(0, x), min(h, y + arr.shape[0]), min(w, x + arr.shape[1])
    if y1 > y0 and x1 > x0:
        out[y0:y1, x0:x1] = arr[y0 - y:y1 - y, x0 - x:x1 - x]
    return out


def _seethrough_masks(wd, meta, name):
    """這個部件每一張 See-through 候選的不透明範圍（原圖畫面座標）。沒有候選時是空清單。"""
    from .analyzer import ALPHA_MIN
    log = ((meta.get("seethrough") or {}).get("parts") or {}).get(name) or {}
    paths = dict.fromkeys(wd / "seethrough_candidates" / f"{name}_{a['strategy']}_seed{a['seed']}.png" for a in log.get("attempts", []))
    return [_png(p, "RGBA")[..., 3] > ALPHA_MIN for p in paths if p.exists()]


def _own_colours(src, visible):
    """每個像素離部件自己看得見的像素最近的顏色，與附近（PURITY_SIGMA）的平均色；附近沒有自己的像素時平均色為 None 的位置標 False。
    回傳 (最近色, 平均色, 平均色有效)。"""
    rgb = src[..., :3].astype(np.float32)
    _, label = cv2.distanceTransformWithLabels((~visible).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    ys, xs = np.nonzero(visible)  # DIST_LABEL_PIXEL 依掃描順序替每個 0 像素編號
    nearest = rgb[ys, xs][np.clip(label - 1, 0, len(ys) - 1)]
    w = cv2.GaussianBlur(visible.astype(np.float32), (0, 0), PURITY_SIGMA)
    mean = cv2.GaussianBlur(rgb * visible[..., None], (0, 0), PURITY_SIGMA) / np.maximum(w, 1e-6)[..., None]
    return nearest, mean, w > 0.05


def target_outline(wd, entry, quality, visible, repair):
    """補圖可以出現的範圍（原圖畫面座標）。Standard：原圖看得見的範圍＋動畫露出圈；人工替換圖不裁露出圈（exposure.expose），
    以整個被遮範圍為準。High：看得見的範圍＋完整部件輪廓 masks/<部件>.outline.png（高品質模式寫出；沒有時退回被遮範圍）。"""
    masks = Path(wd) / "masks"
    extra = _png(masks / f"{entry['name']}.outline.png") if quality == "high" else None
    if extra is None and quality != "high" and entry.get("status") != "replaced":
        extra = _png(masks / f"{entry['name']}.exposed.png")
    return visible | (repair if extra is None else extra > 0)


def purity(workdir, parts=None, quality=None):
    """圖層純度（設計 D5），唯讀。回傳 defects：
    - foreign：圖層裡有別的部件的像素。來源各自投票：ownership（歸屬圖說那裡是別的部件，且顏色與原圖幾乎相同）、
      seethrough（自己的 See-through 候選說不是自己、別的部件的候選說是它）、fill_range（不是自己原圖的像素，落在別的部件
      看得見的範圍，又不在自己的補圖範圍內：與顏色無關）。兩個以上來源、或 fill_range 單獨成立，或單一來源且沒有來源反對＝foreign。
    - review：只有一個來源判污染，且另一個來源說乾淨（against：ownership＝歸屬圖說是自己、seethrough＝自己的候選在那裡、
      occlusion＝被前方部件擋住的合法補圖）。待複核，部件不得通過。
    - overfill：不是自己原圖的像素落在目標輪廓（target_outline）外，或蓋到後方部件看得見的範圍。
    每筆：kind、part、from（來源部件；越界到背景時為 None）、basis（判定依據）、px、bbox（原圖像素 [x, y, 寬, 高]）。
    沒有歸屬圖（masks/<部件>.visible.png）的部件無從判定，不檢查。quality：standard／high，None＝metadata 記錄的模式。"""
    from .analyzer import ALPHA_MIN
    wd = Path(workdir)
    meta = load_json(wd / "metadata.json")
    quality = quality or meta.get("quality", "standard")
    entries = {e["name"]: e for e in meta["parts"] if "file" in e and (wd / e["file"]).exists()}
    src = _png(wd / "source_rgba.png", "RGBA")
    shape = src.shape[:2]
    vis = {n: m > 0 for n in entries if (m := _png(wd / "masks" / f"{n}.visible.png")) is not None}
    if not vis:
        return []
    order = sorted(vis, key=lambda n: entries[n]["z"])
    owner = np.full(shape, -1, np.int16)  # 原圖每個像素看得見的是哪個部件（order 的索引）
    for i, n in enumerate(order):
        owner[vis[n]] = i
    z = np.array([entries[n]["z"] for n in order] + [0])
    st = {n: _seethrough_masks(wd, meta, n) for n in order}
    has_st = np.array([bool(st[n]) for n in order] + [False])
    st_owner = np.full(shape, -1, np.int16)  # See-through：每個像素最前方的、有候選的部件
    for i, n in enumerate(order):
        if st[n]:
            st_owner[np.logical_or.reduce(st[n])] = i
    out = []
    for i, n in enumerate(order):
        if parts and n not in parts:
            continue
        e = entries[n]
        full = _on_canvas(_png(wd / e["file"], "RGBA"), e, shape)
        ys, xs = np.nonzero(full[..., 3] > 127)
        if not len(ys):
            continue
        pad = 3 * PURITY_SIGMA  # 只算圖層附近：附近的平均色與 See-through 放寬都在這個距離內
        win = np.s_[max(0, ys.min() - pad):ys.max() + pad + 1, max(0, xs.min() - pad):xs.max() + pad + 1]
        lay, s, own, sto, mine_vis = full[win], src[win], owner[win], st_owner[win], vis[n][win]
        opaque = lay[..., 3] > 127
        mine = _grow(mine_vis, PURITY_EDGE)
        core = opaque & ~mine  # 不是自己原圖的像素
        same = (np.abs(lay[..., :3].astype(np.int16) - s[..., :3]).max(axis=2) <= PURITY_COLOR) & (s[..., 3] > ALPHA_MIN)
        if mine_vis.any():  # 原圖那裡的顏色與自己附近的顏色分不開時，補圖補成那樣也合理：不投「複製」票
            nearest, mean, known = _own_colours(s, mine_vis)
            near = lambda c: np.abs(s[..., :3] - c).max(axis=2) < PURITY_CONTRAST
            same &= ~(near(nearest) | (known & near(mean)))
            # 材質只取內縮 PURITY_EDGE px 的樣本：歸屬圖沿邊多收的鄰居顏色不算自己的材質
            inner = cv2.erode(mine_vis.astype(np.uint8), np.ones((2 * PURITY_EDGE + 1,) * 2, np.uint8)) > 0
            if (pal := material.palette(s[..., :3], inner)) is not None:
                same = material.foreign(s[..., :3], same, pal)
        other = (own >= 0) & (own != i)
        hidden = (m > 0) if (m := _png(wd / "masks" / f"{n}.repair.png")) is not None else np.zeros(shape, bool)
        repair, target = hidden[win], target_outline(wd, e, quality, vis[n], hidden)[win]
        v_own = core & other & same
        v_fill = core & other & ~(repair | target)
        if st[n]:
            v_st = opaque & ~_grow(np.logical_or.reduce(st[n])[win], SEETHROUGH_EDGE) & (sto >= 0) & (sto != i)
        else:
            v_st = np.zeros(opaque.shape, bool)
        front = other & (z[own] > e["z"])
        # 反對票。seethrough：See-through 說這裡最前面看得見的是自己，而且歸屬圖說的那個部件也有候選（沒有候選的部件 See-through 無從比較）
        c_own, c_st, c_occ = opaque & mine, opaque & (sto == i) & has_st[own], core & repair & front & ~same
        votes = v_own.astype(np.uint8) + v_st + v_fill
        against = (v_own & c_st) | (v_st & (c_own | c_occ))
        foreign = v_fill | (votes >= 2) | ((votes == 1) & ~against)
        review = (votes == 1) & against & ~foreign
        frm = np.where(v_own | v_fill, own, sto)
        found = [("foreign", foreign, {"ownership": v_own, "seethrough": v_st, "fill_range": v_fill}, {}),
                 ("review", review, {"ownership": v_own, "seethrough": v_st},
                  {"ownership": c_own, "seethrough": c_st, "occlusion": c_occ})]
        back = other & (z[own] < e["z"])
        over = core & (~_grow(target, PURITY_EDGE) | back)
        found.append(("overfill", over, {f"outside_target:{quality}": over & ~back, "covers_visible": over & back}, {}))
        oy, ox = int(win[0].start), int(win[1].start)
        for kind, mask, basis, contra in found:
            src_idx = np.where(other, own, -1) if kind == "overfill" else frm
            for j in np.unique(src_idx[mask]):
                sel = mask & (src_idx == j)
                if sel.sum() < PURITY_MIN_PX:
                    continue
                ys, xs = np.nonzero(sel)
                d = {"kind": kind, "part": n, "from": order[j] if j >= 0 else None,
                     "basis": [k for k, m in basis.items() if (m & sel).any()], "animation": None, "t": None,
                     "px": int(sel.sum()), "bbox": [ox + int(xs.min()), oy + int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1]}
                if contra:
                    d["against"] = [k for k, m in contra.items() if (m & sel).any()]
                out.append(d)
    return out


def check(workdir, parts=None, motions=None, frames=None, quality=None):
    """唯讀品質檢查（設計 D5）：量測破洞、關節縫隙、接觸、穿插、遮擋、補圖露出、細縫、浮空碎片、半透明殘影、
    原圖看得見的像素被改（protected）、補圖蓋到別的部件（intrudes）、「露出卻沒有內容」與圖層純度（purity：
    foreign／overfill／review），不寫入工作目錄的任何檔案（frames：細縫影格另存的位置，給 refine 用）。
    parts／motions 有給時是快速驗證：只看這些部件、與它們相接的部件和這些動畫，結果標示 mode="fast"，
    不能當作交付驗收；都沒給時是完整驗收（mode="full"）。quality：purity 的目標輪廓用哪個模式（None＝專案記錄的模式）。"""
    wd = Path(workdir)
    ctx, skel = _context(wd), build_skeleton(wd)
    if motions:
        skel["animations"] = {k: v for k, v in skel["animations"].items() if k in motions}
    _prepare_context(ctx, skel)
    names = sorted(ctx["parts"])
    if parts:
        f = _frame(ctx, skel, None, 0.0)
        near = {o for p in parts if p in f["alphas"] for o in f["alphas"] if (_dilated(f, p) & _dilated(f, o)).any()}
        names = sorted(set(parts) | near)
        inside = lambda s: bool(set(s.split("+")) & set(names))
        ctx["joints"] = [j for j in ctx["joints"] if j[0] in names or j[1] in names]
        ctx["contacts"] = [c for c in ctx["contacts"] if inside("+".join(c))]
        ctx["intrude_pairs"] = [c for c in ctx["intrude_pairs"] if inside("+".join(c))]
        ctx["limbs"] = [p for p in ctx["limbs"] if p in names]
        ctx["exposure_parts"] = [p for p in ctx["exposure_parts"] if p in names]
    _, anomalies = assess(ctx, skel)
    seam = seams(wd, frames, motions, names if parts else None)
    body = [n for n in names if n not in ctx["ground"]]
    defects = (_layer_defects(wd, ctx["parts"], body) + _setup_defects(wd, ctx["parts"], body)
               + _uncovered(wd, ctx["meta"], ctx["parts"], skel, names) + purity(wd, body, quality))
    bad = len(anomalies) + len(seam["found"]) + len(defects)
    out = {"status": "FAIL" if bad else "PASS", "mode": "fast" if parts or motions else "full", "parts": names,
           "motions": sorted(skel["animations"]), "anomalies": anomalies, "seams": seam, "defects": defects,
           "message": f"發現 {bad} 個問題" if bad else "沒有發現問題"}
    if out["mode"] == "fast":
        out["note"] = "快速驗證：只含指定部件、相接的部件與指定動畫，不能當作交付驗收的結果"
    return out


def attribute(ctx, skel, a):
    """反事實歸因：在異常最嚴重的影格逐一凍結各骨頭的動畫，回傳凍結後改善最多的骨頭（沒有改善則 None）。"""
    key = (a["kind"], a["subject"])
    best, best_gain = None, 1e-4
    for bone in sorted(skel["animations"][a["anim"]]["bones"]):
        if bone == "hip":  # hip 讓全身一起移動，不會造成部件之間的相對問題
            continue
        trial = copy.deepcopy(skel)
        del trial["animations"][a["anim"]]["bones"][bone]
        v = _relative(ctx, _raw(ctx, _frame(ctx, trial, a["anim"], a["t"])), ctx["base"])[key]
        gain = violation(a["kind"], a["value"]) - violation(a["kind"], v)
        if gain > best_gain:
            best, best_gain = bone, gain
    return best


def _scaled(skel, anim, bone, factor):
    """skel 的複本，其中一根骨頭在一段動畫裡的幅度乘上 factor（曲線控制點一起縮）。"""
    out = copy.deepcopy(skel)
    for tl, keys in out["animations"][anim]["bones"].get(bone, {}).items():
        base = 1 if tl == "scale" else 0
        for k in keys:
            for ch in ("value", "angle", "x", "y"):  # 3.8 的 rotate 鍵名是 angle；正規化曲線不受幅度影響
                if ch in k:
                    k[ch] = base + (k[ch] - base) * factor
            if isinstance(k.get("curve"), list):
                k["curve"] = [v if i % 2 == 0 else base + (v - base) * factor for i, v in enumerate(k["curve"])]
    return out


def quiet_factor(ctx, skel, a):
    """把造成露出的那根骨頭幅度降到多少，這個異常就會回到門檻內（只看異常最嚴重的那一格，所以是約略值）。
    只用來寫進報告給使用者參考：工具不會為了藏住露出而縮小動作。找不到時回傳 None。"""
    bone = a.get("attributed_to")
    if not bone:
        return None
    key = (a["kind"], a["subject"])
    for factor in (0.75, 0.5, 0.25, 0.0):
        v = _relative(ctx, _raw(ctx, _frame(ctx, _scaled(skel, a["anim"], bone, factor), a["anim"], a["t"])), ctx["base"])[key]
        if violation(a["kind"], v) <= 0:
            return {"bone": bone, "factor": factor}
    return None


def _save_frame(ctx, skel, a, out_dir):
    """異常影格：紅色標出問題區域，給 Agent 自我檢查。"""
    f = _frame(ctx, skel, a["anim"], a["t"])
    rgb = render(skel, ctx["images"], ctx["canvas"], ctx["origin"], a["anim"], a["t"], ctx["scale"], ctx["cache"])[0]
    kind, s = a["kind"], a["subject"]
    if kind == "hole":
        mark = _real_holes(ctx, f)
    elif kind == "gap":
        adj = next(a for c, a, _ in ctx["joints"] if c == s)
        mark = cv2.dilate(_full(f["alpha"].shape, *_crack(f, s, adj)).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    elif kind == "intrude":
        p1, p2 = s.split("+")
        mark = (f["alphas"][p1] > 0.5) & (f["alphas"][p2] > 0.5)
    elif kind == "attach":
        mark = np.zeros(f["alpha"].shape, bool)
        for n in s.split("+"):
            m = (f["alphas"][n] > 0.5).astype(np.uint8)
            mark |= (m - cv2.erode(m, np.ones((3, 3), np.uint8))).astype(bool)
    elif kind == "occluded":  # 與量測相同：部件的像素被前後順序較高的部件蓋住
        mark = (f["alphas"][s] > 0.5) & (f["vis"][s] < 0.5)
    elif kind == "seam":
        mark = cv2.dilate(_full(f["alpha"].shape, *_seams(ctx, f)[s]).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    else:  # exposure：補上的草稿在動畫中露出
        mark = f["masks"][s] * f["vis"][s] > 0.3
    rgb[mark] = rgb[mark] * 0.3 + np.array([255, 0, 0]) * 0.7
    img = Image.fromarray(rgb.clip(0, 255).astype(np.uint8))
    ImageDraw.Draw(img).text((4, 3), f"Python Simulation Preview | {a['anim']} t={a['t']:.1f}s | {kind}:{s} = {a['value']} "
                             f"(threshold {a['threshold']})", fill=(200, 0, 0))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{a['anim']}_t{a['t']:.1f}_{kind}_{s.replace('+', '-')}.png"
    img.save(path)
    try:  # 報告裡以工作目錄為基準：報告會搬進發佈包，不能帶出開發機的絕對路徑
        return path.resolve().relative_to(Path(ctx["wd"]).resolve()).as_posix()
    except ValueError:  # 寫到工作目錄外（seam_survey 的 --frames）
        return str(path)


def _score(anomalies):
    """總異常量：各類違規先除以自己的門檻再加總，單位才一致（hole 門檻 0.003 與 attach 0.6 差兩個數量級）。"""
    return round(sum(a["violation"] / a["threshold"] for a in anomalies), 4)


def _worst(worst):
    return {f"{k}:{s}": w for (k, s), w in sorted(worst.items())}


def _sync_exposure(wd, cache=True):
    """圖層是照別的動畫裁的（指紋不同）就重算露出圈。還沒跑過 expose 的工作目錄不動。"""
    if (wd / "expose" / "state.json").exists() and load_json(wd / "metadata.json").get("exposure_scope") != scope_fingerprint(wd):
        expose(wd, cache=cache)


def refine(workdir, motion=None, spine_exe=None, cache=True, quality=None):
    """自我修正迴圈。結束時 export 一次（含 Spine CLI 匯入）並寫出 quality/quality_report.json。
    motion=None：沿用專案現有的動畫清單（沒有 animations.json 時為 happy）。
    cache=False：重算露出圈時不讀也不寫 expose/cache/（c2s run --no-cache）。"""
    wd = Path(workdir)
    if motion is None:
        motion = ",".join(load_json(wd / "animations.json")) if (wd / "animations.json").exists() else "happy"
    qdir = wd / "quality"
    shutil.rmtree(qdir, ignore_errors=True)
    tuning = {}  # 每次從 1 開始，重跑結果相同
    save_json(wd / "tuning.json", tuning)
    build_animations(wd, motion)
    _sync_exposure(wd, cache)  # 上一輪留下的圖層可能是照縮小過的動作裁的：先照完整幅度重算，量測才不會把裁掉的地方當成破洞
    ctx = _context(wd)
    _prepare_context(ctx, build_skeleton(wd))
    rounds, best = [], None
    for r in range(MAX_ROUNDS + 1):
        skel = build_skeleton(wd)
        worst, anomalies = assess(ctx, skel)
        for a in anomalies:
            a["frame"] = _save_frame(ctx, skel, a, qdir / f"round_{r}")
        rec = {"round": r, "tuning": copy.deepcopy(tuning), "score": _score(anomalies),
               "anomalies": anomalies, "worst": _worst(worst)}
        rounds.append(rec)
        if best is not None and rec["score"] >= best["score"]:
            rec["note"] = "這一輪的調整沒有降低總異常量，還原到第 %d 輪並停止" % best["round"]
            break
        best = rec
        if not anomalies or r == MAX_ROUNDS:
            break
        fixes = []
        for a in anomalies:
            a["attributed_to"] = bone = attribute(ctx, skel, a)
            at_floor = tuning.get(a["anim"], {}).get(bone, 1.0) <= SHRINK_FLOOR
            if bone and not at_floor and a["kind"] not in NOT_BY_SHRINKING and (a["anim"], bone) not in fixes:
                fixes.append((a["anim"], bone))
        rec["fixes"] = [{"animation": an, "bone": b, "factor": 0.5} for an, b in fixes]
        if not fixes:
            rec["note"] = "找不到能改善的骨頭，或相關骨頭已達縮小下限，停止"
            break
        for an, b in fixes:
            tuning.setdefault(an, {})[b] = tuning.get(an, {}).get(b, 1.0) * 0.5
        save_json(wd / "tuning.json", tuning)
        build_animations(wd, motion)

    # 回升（「過度縮小動作」）：減半是粗步，常常縮過頭。被縮小的骨頭逐一放大 √2 倍（不超過 1），
    # 總異常量沒有增加就保留，直到再放大會變差為止
    regrow = []
    for an, bone in sorted((an, b) for an, bs in best["tuning"].items() for b in bs):
        while bone in best["tuning"].get(an, {}):
            trial = copy.deepcopy(best["tuning"])
            factor = round(min(1.0, trial[an][bone] * math.sqrt(2)), 4)
            trial[an][bone] = factor
            if factor == 1.0:  # 回到原幅度就不再記錄
                del trial[an][bone]
                trial = {k: v for k, v in trial.items() if v}
            save_json(wd / "tuning.json", trial)
            build_animations(wd, motion)
            worst, anomalies = assess(ctx, build_skeleton(wd))
            score = _score(anomalies)
            regrow.append({"animation": an, "bone": bone, "factor": factor, "score": score, "kept": score <= best["score"]})
            if score > best["score"]:
                break
            best = {**best, "tuning": trial, "score": score, "anomalies": anomalies, "worst": _worst(worst)}

    save_json(wd / "tuning.json", best["tuning"])  # 採用最佳那一輪（含回升）
    build_animations(wd, motion)
    _sync_exposure(wd, cache)  # 動作為了別的異常被調整過：露出圈要對最後的動畫重算
    final = best["anomalies"]
    if any(g["kept"] for g in regrow):  # 回升後的異常影格另存，供 Agent 檢視
        skel = build_skeleton(wd)
        for a in final:
            a["frame"] = _save_frame(ctx, skel, a, qdir / "final")

    # 不可靠、且修正後仍露出的補圖 → 不能宣稱自動修補成功
    meta = load_json(wd / "metadata.json")
    auto = {e["name"] for e in meta["parts"] if e["status"] == "auto_repaired"}
    # 露出不靠縮小動作處理，所以以原設計幅度（第 0 輪）量到的露出為準
    exposed = {a["subject"]: a for a in rounds[0]["anomalies"] if a["kind"] == "exposure" and a["subject"] in auto}
    best_worst = best["worst"]
    for e in meta["parts"]:
        w = best_worst.get(f"exposure:{e['name']}")
        if w:  # 不可靠的補圖：記錄實際露出量（門檻內也記，供目視檢查）
            e["exposure"] = w["value"]
        if e["name"] in exposed:
            a = exposed[e["name"]]
            ring = e.get("exposed", {})
            quiet = quiet_factor(ctx, build_skeleton(wd), a)
            e.update(status="needs_manual", reason=f"自動補圖不可靠（留出驗證誤差 {ring.get('holdout_error', e.get('holdout_error'))}、"
                     f"被遮輪廓 {ring.get('contour_exposed', e.get('contour_hidden'))}），"
                     f"動畫中露出 {a['value']:.1%}（{a['anim']} t={a['t']}s）"
                     + (f"。供參考：把 {quiet['bone']} 在 {a['anim']} 的幅度降到約 ×{quiet['factor']} 就不會露出"
                        "（工具沒有套用，要不要降由你決定）" if quiet else ""))
            if quiet:
                e["quiet_motion"] = {"animation": a["anim"], **quiet}
    save_json(wd / "metadata.json", meta)
    write_reports(wd)

    export(wd, spine_exe=spine_exe)
    unresolved = [a for a in final if a["kind"] != "exposure"]
    # 縮小動作（為了別的異常）時被順帶藏起來的遮擋，仍以原設計幅度（第 0 輪）回報：修法是 z，不是動作變小
    seen = {(a["kind"], a["subject"]) for a in unresolved}
    unresolved += [a for a in rounds[0]["anomalies"] if a["kind"] == "occluded" and (a["kind"], a["subject"]) not in seen]
    watch = {e["name"]: e["exposure"] for e in meta["parts"]
             if e.get("exposure") and e["status"] == "auto_repaired"}  # 不可靠、門檻內但有露出：建議目視
    final_check = check(wd, frames=qdir / "seams", quality=quality)  # 修正後的成品以唯讀檢查量一次（含細縫、碎片、殘影、露出卻沒有內容）
    report = {"fps": FPS, "thresholds": THRESHOLDS, "max_rounds": MAX_ROUNDS, "chosen_round": best["round"],
              "tuning": best["tuning"], "worst": best["worst"], "rounds": rounds, "regrow": regrow, "unresolved": unresolved,
              "downgraded_to_needs_manual": sorted(exposed), "unreliable_exposed_within_threshold": watch,
              "seams": final_check.pop("seams"), "check": final_check}
    save_json(qdir / "quality_report.json", report)
    return {"status": "BLOCKED" if unresolved else "PASS", "rounds": len(rounds), "chosen_round": best["round"],
            "tuning": best["tuning"], "unresolved": [f"{a['kind']}:{a['subject']}" for a in unresolved],
            "downgraded_to_needs_manual": sorted(exposed)}
