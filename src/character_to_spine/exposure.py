"""露出範圍補圖：被遮住的區域只保留「交付動畫實際會露出的那一圈」，其餘留透明。

prepare 先把整個被遮區補成草稿；animate 之後由 expose 逐格重建畫面，找出每個部件從前方圖層後面露出的像素
（反算回部件圖層座標，所有影格取聯集，外加接縫餘量），圖層只留看得見的像素與這一圈。
補圖只對用來計算的動畫有效：動畫或圖層順序改了，validate 會判定驗收失效（見 scope_fingerprint）。
"""
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import cleanliness, load_json, save_json
from .animation_builder import duration
from .preview import framing, image_to_canvas, slot_frames
from .spine_exporter import build_skeleton

FPS = 30  # 取樣密度（另加全部關鍵影格）
MARGIN_FRAC = 0.01  # 接縫餘量：角色高度的比例（至少 MARGIN_MIN px），圖層動起來時仍有重疊
MARGIN_MIN = 4
UNCOVERED_MAX = 0.005  # 動畫露出、圖層卻沒有內容的像素上限（佔圖層不透明像素的比例）；取樣解析度的邊緣誤差在這以下


def _times(skel):
    for name, data in skel["animations"].items():
        keys = {k.get("time", 0) for tls in data["bones"].values() for ks in tls.values() for k in ks}
        for t in sorted({round(i / FPS, 4) for i in range(round(duration(data) * FPS) + 1)} | keys):
            yield name, t


def _grow(mask, radius):
    if radius <= 0 or not mask.any():
        return mask
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
    return cv2.dilate(mask.astype(np.uint8), k).astype(bool)


def rings(skel, layers, hidden, canvas, origin, scale, margin):
    """layers：{部件: RGBA 圖層}；hidden：{部件: 圖層座標中補上的像素}。
    回傳 ({部件: 露出圈（含餘量，不超出 hidden）}, {部件: 實際露出的像素})。
    由前往後累積每一格的遮擋。前面圖層被裁掉的像素本來就從沒被看見過，裁不裁都不影響後面圖層的露出，所以用草稿算一次即可。"""
    w, h = canvas
    frames = [list(slot_frames(skel, origin, anim, t, scale)) for anim, t in _times(skel)]
    order = [name for _, name, _ in slot_frames(skel, origin, None, 0.0, scale)]
    through = np.full((len(frames), h, w), 255, np.uint8)  # 每一格、每個畫面像素：前方圖層還讓多少光透過來
    ring, raw = {}, {}
    for idx in reversed(range(len(order))):
        name = order[idx]
        img = layers[name]
        ih, iw = img.shape[:2]
        alpha = img[..., 3].astype(np.float32) / 255
        mats = [image_to_canvas(f[idx][2], iw, ih) for f in frames]
        hid = hidden.get(name)
        if hid is not None and hid.any():
            seen = np.zeros((ih, iw), np.float32)
            for i, m in enumerate(mats):
                seen = np.maximum(seen, cv2.warpAffine(through[i], m, (iw, ih), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP))
            raw[name] = (seen > 127) & hid
            ring[name] = _grow(raw[name], margin) & hid
        for i, m in enumerate(mats):
            through[i] = through[i] * (1 - cv2.warpAffine(alpha, m, (w, h), flags=cv2.INTER_LINEAR))
    return ring, raw


def scope_fingerprint(wd):
    """{動畫: 指紋}。指紋涵蓋動畫內容、圖層順序與骨架（骨頭位置、樞軸、附件）：任一個改了，露出範圍就要重算。"""
    wd = Path(wd)
    rig = load_json(wd / "rig.json")
    skeleton = [rig["bones"], rig["slots"], rig["attachments"]]
    return {name: hashlib.sha256(json.dumps([data, skeleton], sort_keys=True).encode()).hexdigest()[:16]
            for name, data in load_json(wd / "animations.json").items()}


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _draft(wd, state, name, kind, path):
    """prepare 產生的草稿（整個被遮區都補上）。expose 會改寫 layers/ 與 repair_masks/，所以第一次處理時留一份；
    之後檔案仍是自己上次寫的（雜湊相同）就讀草稿，否則是 prepare 重寫過的新草稿。"""
    keep = wd / "expose" / "draft" / f"{name}.{kind}.png"
    if state.get(f"{name}.{kind}") != _sha(path) or not keep.exists():
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_bytes(Path(path).read_bytes())
    return np.array(Image.open(keep))


def drafts(wd):
    """{部件: 裁切前的草稿圖層路徑}，只列 layers/ 目前確實是 expose 裁過的那些。"""
    wd = Path(wd)
    state_path = wd / "expose" / "state.json"
    state = load_json(state_path) if state_path.exists() else {}
    out = {}
    for key, sha in state.items():
        name, kind = key.rsplit(".", 1)
        layer, keep = wd / "layers" / f"{name}.png", wd / "expose" / "draft" / f"{name}.layer.png"
        if kind == "layer" and layer.exists() and keep.exists() and _sha(layer) == sha:
            out[name] = keep
    return out


def expose(workdir):
    """算出露出圈並改寫圖層。可重複執行：每次都從 prepare 的草稿重算。
    自動補的草稿與已採用的補圖候選（See-through、生成、參考圖）都只留露出圈；人工修補圖（replaced）原樣保留。"""
    from .analyzer import ALPHA_MIN
    from .fusion import MARKER
    from .gen_repair import STATUS
    from .image_processor import CONTOUR_HIDDEN_MAX, HOLDOUT_MAX, REPAIR_PROVIDERS, _repair_risk, write_reports
    wd = Path(workdir)
    meta = load_json(wd / "metadata.json")
    skel = build_skeleton(wd)
    canvas, origin, scale = framing(meta)
    state_path = wd / "expose" / "state.json"
    state = load_json(state_path) if state_path.exists() else {}
    entries = {e["name"]: e for e in meta["parts"] if "file" in e}
    source = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    source_alpha = source[..., 3]
    box = lambda e, arr: np.s_[e["y"]:e["y"] + arr.shape[0], e["x"]:e["x"] + arr.shape[1]]
    layers, hidden, drafted, wanted = {}, {}, set(), {}
    for name, e in entries.items():
        mask_path, visible_path = wd / "repair_masks" / f"{name}.png", wd / "masks" / f"{name}.visible.png"
        if e["status"] in STATUS.values() and visible_path.exists():  # 採用的補圖候選：被遮區＝圖層裡不是原圖看得見的像素
            layers[name] = _draft(wd, state, name, "layer", wd / e["file"]).copy()
            hidden[name] = (layers[name][..., 3] > 0) & ~(np.array(Image.open(visible_path))[box(e, layers[name])] > 0)
        elif e["status"] != "replaced" and mask_path.exists():  # 自動補的草稿
            layers[name] = _draft(wd, state, name, "layer", wd / e["file"]).copy()
            hidden[name] = _draft(wd, state, name, "mask", mask_path) > 0
            drafted.add(name)
        else:
            layers[name] = np.array(Image.open(wd / e["file"]).convert("RGBA"))
            e.pop("exposed", None)
        region = wd / "masks" / f"{name}.repair.png"
        if name not in drafted and region.exists() and e.get("role") != "ground":
            # 人工修補圖與補圖候選的內容不會再變多：另外記下「這個部件被擋住的整個範圍」，用來量動畫露出、圖層卻沒有內容的地方
            lay = layers[name]
            full = np.zeros(lay.shape[:2], bool)
            crop = (np.array(Image.open(region)) > 0)[box(e, lay)]
            full[:crop.shape[0], :crop.shape[1]] = crop
            wanted[name] = full
            hidden[name] = hidden.get(name, np.zeros(lay.shape[:2], bool)) | full
    margin = max(MARGIN_MIN, round(MARGIN_FRAC * meta["bbox"][3])) + int(np.ceil(1 / scale))
    ring, raw = rings(skel, layers, hidden, canvas, origin, scale, margin)
    scope = scope_fingerprint(wd)
    (wd / "masks").mkdir(exist_ok=True)
    for name, hid in hidden.items():
        e, layer = entries[name], layers[name]
        opaque = layer[..., 3] > 0
        if name not in ring:  # 沒有任何被擋住的範圍
            ring[name] = raw[name] = np.zeros(hid.shape, bool)
        if name in wanted:
            # 露出、但圖層沒有內容的像素：補圖是為別的動畫（或只為當時的露出圈）做的，現在的動畫會露出破洞
            uncovered = raw[name] & wanted[name] & ~opaque
            gap = {"uncovered_px": int(uncovered.sum()), "uncovered_ratio": round(float(uncovered.sum() / max(1, opaque.sum())), 4)}
            if e["status"] == "replaced":
                e["exposed"] = {**gap, "animations": scope, "reliable": True}
                continue  # 人工修補圖不裁切
            hid = hid & opaque
            ring[name], raw[name] = ring[name] & opaque, raw[name] & opaque
        visible = opaque & ~hid
        # 圈和看得見的像素圍出來的小洞留著不裁：永遠被擋住，但單獨看圖層時不會是一個個破洞
        ring[name] |= cleanliness.pinholes(visible | ring[name])[0] & hid
        # 圈裡沒有連到主體的零星碎塊不留
        ring[name] &= ~cleanliness._small_parts(visible | ring[name], 8)[0]
        record = {"px": int(ring[name].sum()), "hidden_px": int(hid.sum()),
                  "ratio": round(float(ring[name].sum() / max(1, opaque.sum())), 4), "animations": scope}
        if not ring[name].any() or name not in drafted or e.get("repair_reliable", True):
            # 沒有露出；已通過判定的補圖候選；或整個被遮區都補得可靠，其中一圈不會更差
            record["reliable"] = True
        else:
            # 與 prepare 相同的兩個量測，但洞只算露出圈：圈越窄，邊緣延伸越補得回來。
            # 輪廓只算離看得見的像素超過 4px 的露出（與 prepare 排除淺接縫的做法一致）
            deep = raw[name] & ~_grow(visible, 4)
            holdout, contour = _repair_risk(layer[..., :3], visible & (layer[..., 3] > 200), ring[name], opaque, deep,
                                            REPAIR_PROVIDERS["opencv"], narrow=True)
            record.update(holdout_error=round(holdout, 4), contour_exposed=round(contour, 4),
                          reliable=holdout <= HOLDOUT_MAX and contour <= CONTOUR_HIDDEN_MAX)
        if name in wanted:
            record.update(gap)
        e["exposed"] = record
        layer[hid & ~ring[name]] = 0
        Image.fromarray(layer).save(wd / e["file"])
        state[f"{name}.layer"] = _sha(wd / e["file"])
        if name in drafted:  # 品質檢查以這張遮罩量「不可靠的補圖在動畫中露出多少」
            Image.fromarray(ring[name].astype(np.uint8) * 255).save(wd / "repair_masks" / f"{name}.png")
            state[f"{name}.mask"] = _sha(wd / "repair_masks" / f"{name}.png")
        full = np.zeros(source_alpha.shape, np.uint8)
        full[box(e, layer)] = ring[name] * 255
        Image.fromarray(full).save(wd / "masks" / f"{name}.exposed.png")
        marked = wd / "gen_inputs" / f"{name}.png"
        if not record["reliable"] and marked.exists():
            # 生成工具只需要補這一圈：重寫 prepare 產生的輸入圖（原本標的是整個被遮區）
            img = source.copy()
            img[full > 0] = (*MARKER, 255)
            Image.fromarray(img).save(marked)
            local = marked.with_name(f"{name}_local.json")
            if local.exists():
                x0, y0, x1, y1 = load_json(local)["box"]
                Image.fromarray(img[y0:y1, x0:x1]).save(marked.with_name(f"{name}_local.png"))
        save_json(state_path, state)  # 寫完一個部件就存：中途失敗時，下次不會把裁過的圖層當成草稿
    # 破洞只算「原圖那裡有東西、而且不是從這個部件後面透出來的」：捲髮之間的背景、頭與花冠之間看得到的後髮都是原圖的樣子
    seen = {}
    for name in entries:
        p = wd / "masks" / f"{name}.visible.png"
        seen[name] = np.array(Image.open(p)) > 0 if p.exists() else np.zeros(source_alpha.shape, bool)
    for name, e in entries.items():
        behind = np.any([seen[o] for o, other in entries.items() if other["z"] < e["z"]] or [np.zeros(source_alpha.shape, bool)], axis=0)
        real = (source_alpha > ALPHA_MIN) & ~behind
        e["noise"] = cleanliness.measure(layers[name], e.get("bleed", 0.0), real[box(e, layers[name])])
    meta["exposure_scope"] = scope
    save_json(state_path, state)
    save_json(wd / "metadata.json", meta)
    write_reports(wd)
    return {"margin_px": margin, "animations": sorted(scope),
            "parts": {n: {k: e["exposed"][k] for k in ("px", "ratio", "reliable", "uncovered_ratio") if k in e["exposed"]} for n, e in entries.items() if "exposed" in e}}
