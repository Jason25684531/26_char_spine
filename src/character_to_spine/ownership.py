"""像素歸屬（Ownership Map）：每個前景像素屬於哪個部件、有多可信，以及每個部件的 Visible／Amodal／Repair。

依據是本機分解的圖層（哪個圖層在這個像素畫出了原圖的顏色）；parts.json 的多邊形只是提示：
用來辨識圖層屬於哪個部件、把共用的圖層（兩隻手、兩隻腳）分給左右，以及在沒有圖層證據的地方當作退路。
多邊形不參與 Amodal 的形狀。設計見 openspec/changes/archive/2026-11-30-skill-v1-3-1-ownership-decomposition/design.md D2。
"""
import cv2
import numpy as np
from PIL import Image

from . import material, save_json
from .rig_builder import default_role

ALPHA_MIN = 8
MATCH = 0.10      # 圖層像素與原圖的平均誤差（0~1）在這以內算「畫的是同一個東西」（與融合的 VISIBLE_MAE_MAX 相同）
OWN_MIN = 0.15    # 圖層屬於部件的雙向門檻：圖層相符像素落在部件的比例、部件可見像素被圖層解釋的比例
RIM_FRAC = 0.006  # 遮擋物外緣（反鋸齒、滾邊）窄帶寬：畫面長邊的比例
PAIR_SPLIT = 0.25  # 共用圖層的一個區塊有這個比例以上跨在中垂線兩側：視為兩隻黏在一起的肢體，沿中垂線切開
PAIR_SEED = 0.1   # 黏在一起的兩隻肢體，兩邊各自看得見的像素都至少佔這一塊的這個比例，才依看得見的像素分
HOLE_FRAC = 0.00003  # 鏤空孔：面積不超過前景這個比例（30 萬像素的角色約 10px）的像素島
HOLE_RING = 0.75     # 而且外圍一圈至少這個比例屬於同一個前面的部件
GAP = 9           # 圖層輪廓上寬度在這以內的窄縫視為部件的一部分（閉運算核寬，px；與 v1.3.0 D-82 相同）
WHOLE = 0.9       # 共用圖層的一個連通區塊有這個比例落在同一個部件：整塊歸它，不逐像素切
UNKNOWN = 255     # ownership.png 中「前景但沒有可靠證據」的值
UNKNOWN_MAX = 0.2  # 部件提示範圍內 Unknown 的比例超過這個值：拆圖未解決

# 可信度（0~255）。只有 CONF_NONE 低於門檻，其餘是讓人看圖時分得出證據強弱
CONF_AGREE, CONF_MOVED, CONF_COVER, CONF_HINT, CONF_RIM, CONF_NONE = 255, 200, 140, 128, 120, 0
CONF_MIN = 110


def _err(lay, rgba):
    return np.abs(lay[..., :3].astype(np.int16) - rgba[..., :3]).mean(-1).astype(np.float32) / 255


def _touching(grab, base, k=3):
    """grab 的連通區塊中，碰到 base 的那些。"""
    n, lab = cv2.connectedComponents(grab.astype(np.uint8))
    touch = cv2.dilate(base.astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)
    keep = np.unique(lab[touch & (lab > 0)])
    return np.isin(lab, keep[keep > 0])


def back_layers(parts):
    """背層：role 是 hair、而且 z 在所有 head／body 之下的部件名稱（role 沒填用 rig_builder.default_role）。
    它整個在頭與身體後面：頭、身體不透明，不會從它們中間露出來。"""
    role = {p["name"]: p.get("role") or default_role(p["name"]) for p in parts}
    front = [p["z"] for p in parts if role[p["name"]] in ("head", "body")]
    return {p["name"] for p in parts if role[p["name"]] == "hair" and all(p["z"] < z for z in front)}


def tag_owners(rgba, layers, hint_vis):
    """{部件: [圖層]}：圖層 t 屬於部件 P，要 t 的相符像素有 OWN_MIN 以上落在 P 的提示範圍，而且 P 的實心像素有 OWN_MIN 以上
    被 t 解釋。只看一個方向會出錯（裙子的多邊形包住鞋時，多數決把鞋子圖層判給裙子）。一個圖層可以屬於多個部件（兩隻腳共用鞋子）。"""
    solid = rgba[..., 3] > 200
    vis = {n: v & solid for n, v in hint_vis.items()}
    out = {n: [] for n in hint_vis}
    for t, (lay, _) in layers.items():
        m = (lay[..., 3] > 128) & (_err(lay, rgba) < MATCH) & solid
        counts = {n: int((m & v).sum()) for n, v in vis.items()}
        total = sum(counts.values())
        ok = {n: c / total for n, c in counts.items() if total and c / total >= OWN_MIN and c / max(1, int(vis[n].sum())) >= OWN_MIN}
        for n, frac in ok.items():
            if frac >= 0.5 * max(ok.values()):  # 共享時只留份量相近的部件：後髮不因頭的多邊形包到一圈而歸頭
                out[n].append(t)
    return out


def _pairs(names):
    return [(n, n[:-2] + "_r") for n in names if n.endswith("_l") and n[:-2] + "_r" in names]


def _centroid(mask):
    ys, xs = np.nonzero(mask)
    return np.array([xs.mean(), ys.mean()]) if len(xs) else None


def _split_pair(op, ca, cb, sa, sb):
    """成對部件（_l／_r）分一個共用圖層：每個連通區塊整塊給中心較近的一邊。區塊明顯跨在兩邊（黏在一起的兩隻腳）時，
    兩邊都看得到不少（sa、sb：各自認得的看得見像素）就逐像素給較近的一邊（交叉的腿不能用直線切）；
    有一邊幾乎看不到（多邊形畫歪）才沿兩個中心的中垂線切開。回傳 share（1＝a，2＝b）。"""
    shape = op.shape
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]]
    d = (xx - (ca[0] + cb[0]) / 2) * (cb[0] - ca[0]) + (yy - (ca[1] + cb[1]) / 2) * (cb[1] - ca[1])
    side = np.where(d > 0, 2, 1)
    share = np.zeros(shape, np.int32)
    n, lab = cv2.connectedComponents(op.astype(np.uint8))
    for c in range(1, n):
        blob = lab == c
        frac_b = float((side[blob] == 2).mean())
        if not PAIR_SPLIT <= frac_b <= 1 - PAIR_SPLIT:
            share[blob] = 2 if frac_b > 0.5 else 1
            continue
        na, nb = int((blob & sa).sum()), int((blob & sb).sum())
        if min(na, nb) >= PAIR_SEED * int(blob.sum()):
            da = cv2.distanceTransform((~(blob & sa)).astype(np.uint8), cv2.DIST_L2, 3)
            db = cv2.distanceTransform((~(blob & sb)).astype(np.uint8), cv2.DIST_L2, 3)
            share[blob] = np.where(db[blob] < da[blob], 2, 1)
        else:
            share[blob] = side[blob]
    return share


def _regions(rgba, layers, hint_vis, names, hints=None):
    """每個部件在這組圖層裡的份：{部件: (alpha uint8, 誤差 float32（沒有份的地方是 9）)}，以及 {部件: [圖層]}。
    成對的 _l／_r 部件共用彼此的圖層（See-through 沒有左右，多邊形又常畫歪），依位置分左右。
    其他共用的圖層依連通區塊分：一塊幾乎都落在同一個部件的提示範圍就整塊給它，否則逐像素給最近的那個部件。"""
    tags = tag_owners(rgba, layers, hint_vis)
    centre = {}
    for a, b in _pairs(names):
        ca, cb = _centroid((hints or hint_vis)[a]), _centroid((hints or hint_vis)[b])
        if ca is None or cb is None or not (tags[a] or tags[b]) or np.allclose(ca, cb):
            continue
        tags[a] = tags[b] = list(dict.fromkeys(tags[a] + tags[b]))
        centre[frozenset((a, b))] = {a: ca, b: cb}
    shape = rgba.shape[:2]
    alpha = {n: np.zeros(shape, np.uint8) for n in names}
    err = {n: np.full(shape, 9, np.float32) for n in names}
    for t, (lay, _) in layers.items():
        users = [n for n in names if t in tags[n]]
        if not users:
            continue
        e = _err(lay, rgba)
        op = lay[..., 3] > 128
        share = np.zeros(shape, np.int32)  # users 的索引 + 1
        if len(users) == 1:
            share[op] = 1
        elif frozenset(users) in centre:
            c = centre[frozenset(users)]
            share = _split_pair(op, c[users[0]], c[users[1]], *[hint_vis[u] & op & (e < MATCH) for u in users])
        else:
            seeds = [hint_vis[n] & op & (e < MATCH) for n in users]
            dist = np.stack([cv2.distanceTransform((~s).astype(np.uint8), cv2.DIST_L2, 3) if s.any() else np.full(shape, 1e9, np.float32)
                             for s in seeds])
            near = dist.argmin(0) + 1
            n, lab = cv2.connectedComponents(op.astype(np.uint8))
            for c in range(1, n):
                blob = lab == c
                counts = [int((blob & s).sum()) for s in seeds]
                top = int(np.argmax(counts))
                if sum(counts) and counts[top] >= WHOLE * sum(counts):
                    share[blob] = top + 1
                else:
                    share[blob] = near[blob]
        for i, n in enumerate(users):
            mine = share == i + 1
            alpha[n] = np.maximum(alpha[n], np.where(mine, lay[..., 3], 0).astype(np.uint8))
            err[n] = np.where(mine & (e < err[n]), e, err[n])
    return alpha, err, tags


def _candidate(layers, tags, region):
    """部件的候選圖：屬於它的圖層由遠到近疊起來，只留它的份（共用圖層裡別的部件那一半不進來）。"""
    order = sorted(tags, key=lambda t: -float(np.median(layers[t][1][layers[t][0][..., 3] > 128])))
    h, w = region.shape
    rgb, alpha = np.zeros((h, w, 3), np.float32), np.zeros((h, w, 1), np.float32)
    for t in order:
        lay = layers[t][0]
        a = np.where(region > 0, lay[..., 3], 0)[..., None].astype(np.float32) / 255
        rgb = lay[..., :3] * a + rgb * (1 - a)
        alpha = a + alpha * (1 - a)
    out = np.zeros((h, w, 4), np.uint8)
    out[..., :3] = np.clip(np.where(alpha > 0, rgb / np.maximum(alpha, 1e-6), 0), 0, 255).round()
    out[..., 3] = (alpha[..., 0] * 255).round()
    out[out[..., 3] < ALPHA_MIN] = 0
    gap = (region > 128) & (out[..., 3] <= 128)  # 輪廓封起來的窄縫：用兩側的內容補上
    if gap.any() and (out[..., 3] > 128).any():
        out[..., :3] = np.where(gap[..., None], cv2.inpaint(np.ascontiguousarray(out[..., :3]), gap.astype(np.uint8) * 255, 3,
                                                            cv2.INPAINT_TELEA), out[..., :3])
        out[gap, 3] = 255
    return out


def build(rgba, parts, hints, layer_sets):
    """rgba：原圖；parts：部件（有 name、z）；hints：{部件: 多邊形範圍 bool}；layer_sets：[(seed, {標籤: (RGBA, 深度)})]，第一組是主圖層。
    回傳 dict：
      names（z 由低到高）、owner（int32，-1＝沒有任何部件）、unknown（bool）、confidence（uint8）、
      visible／amodal／repair：{部件: uint8 遮罩（保留 alpha）}，amodal 沒有圖層證據時是 None、
      masks：{部件: bool}（Visible ∪ Repair，給切圖與融合用）、moved：{部件: 由別的部件改判過來的像素數}、
      seeds：{seed: {"tags": {部件: [圖層]}, "masks": {部件: bool}, "candidate": 函式(部件) → RGBA 或 None}}、
      unresolved：Unknown 比例超過上限的部件。"""
    fg = rgba[..., 3] > ALPHA_MIN
    order = sorted(parts, key=lambda p: p["z"])
    names = [p["name"] for p in order if p["name"] in hints]
    z = {p["name"]: p["z"] for p in order}
    shape = fg.shape
    hint = np.full(shape, -1, np.int32)  # 多邊形疊起來後，最上面的那個部件
    for i, n in enumerate(names):
        hint[hints[n] & fg] = i
    hint_vis = {n: hint == i for i, n in enumerate(names)}

    per_seed = []
    for seed, layers in layer_sets:
        alpha, err, tags = _regions(rgba, layers, hint_vis, names, hints)
        per_seed.append((seed, layers, alpha, err, tags))
    _, _, alpha, err, tags = per_seed[0]

    E = np.stack([err[n] for n in names])            # 部件 × H × W
    cover = np.stack([alpha[n] > 128 for n in names])
    match = E < MATCH
    has_tags = np.array([bool(tags[n]) for n in names])
    idx = np.arange(len(names))[:, None, None]
    hi = np.maximum(hint, 0)[None]
    hint_match = np.take_along_axis(match, hi, 0)[0] & (hint >= 0)
    hint_cover = np.take_along_axis(cover, hi, 0)[0] & (hint >= 0)
    hint_tagged = has_tags[np.maximum(hint, 0)] & (hint >= 0)

    owner = hint.copy()
    conf = np.zeros(shape, np.uint8)
    conf[hint_match] = CONF_AGREE
    # 提示的部件自己的圖層不認得這個像素、別的部件的圖層卻畫對了：改判給畫得最像的那個
    others = match & (idx != hint[None])
    # 沒有任何圖層的部件沒有依據把像素讓給後面的部件（花環的多邊形裡的像素不會因為後髮圖層剛好相符就被拿走）；讓給前面的可以
    lower = idx < hint[None]
    others &= ~(lower & ~hint_tagged[None])
    # 後面部件的圖層有時把遮擋物抄了進來（鞋子圖層上留著蕾絲的白點）：那些像素和原圖相符，卻不是這個部件的材質，
    # 不能當成改判給後面部件的依據。改判給前面的部件不檢查：遮擋物畫在自己多邊形外的部分（垂下的蕾絲）本來就常是另一種顏色
    for qi, n in enumerate(names):
        down = others[qi] & (hint > qi)
        if down.any():
            others[qi] &= ~material.foreign(rgba[..., :3], down, material.palette(rgba[..., :3], hint_match & (hint == qi)))
    best = np.where(others, E, 9).argmin(0)
    moved = fg & ~hint_match & others.any(0)
    owner[moved] = best[moved]
    conf[moved] = CONF_MOVED
    rest = fg & ~hint_match & ~moved
    conf[rest & hint_cover] = CONF_COVER  # 圖層蓋著但顏色不同（3D 臉部彩繪、反鋸齒邊）：結構同意，顏色不同意
    # 遮擋物外緣（反鋸齒、蕾絲邊、琴弦）：顏色是兩個部件混出來的，誰的圖層都不完全相符。前面那個部件的圖層蓋著、
    # 而且緊貼它已確定的像素：歸前面的部件，後面的部件在這裡由補圖接手。留給後面的部件會在它的邊緣留下一圈遮擋物的顏色
    band = max(3, round(RIM_FRAC * max(shape)))
    kb = np.ones((2 * band + 1, 2 * band + 1), np.uint8)
    rim_free = rest.copy()
    for qi in range(len(names) - 1, -1, -1):
        sure = (owner == qi) & (conf >= CONF_MOVED)
        if not sure.any():
            continue
        rim = rim_free & cover[qi] & (hint < qi) & cv2.dilate(sure.astype(np.uint8), kb).astype(bool)
        owner[rim] = qi
        conf[rim] = CONF_RIM
        moved |= rim
        rim_free &= ~rim
    conf[rim_free & (hint >= 0) & ~hint_tagged & ~hint_cover] = CONF_HINT  # 這個部件完全沒有圖層：只能相信提示
    # 遮擋物的尖端（蕾絲、髮梢）伸進下層部件的多邊形，下層的圖層又剛好把它也畫了：多邊形與圖層都說是下層部件。
    # 只看部件邊緣一圈：顏色不在部件內部的材質裡、卻在緊鄰的前面部件的材質裡，就是前面部件的
    rgb = rgba[..., :3]
    for qi in range(len(names)):
        mine = owner == qi
        inner = cv2.erode(mine.astype(np.uint8), kb).astype(bool)
        odd = material.foreign(rgb, mine & ~inner, material.palette(rgb, inner & (conf >= CONF_MOVED)))
        for j in range(len(names) - 1, qi, -1):
            if not odd.any():
                break
            theirs = (owner == j) & (conf >= CONF_MOVED)
            pal = material.palette(rgb, theirs)
            if pal is None:
                continue
            take = odd & cv2.dilate(theirs.astype(np.uint8), kb).astype(bool)
            take &= ~material.foreign(rgb, take, pal)
            owner[take] = j
            conf[take] = CONF_RIM
            moved |= take
            odd &= ~take
    # 改判的像素要和那個部件本來就有的像素相連，否則是巧合的同色。相連沿著部件圖層的完整輪廓走：
    # 被手臂隔成兩半的身體，兩半在圖層裡是同一塊
    for qi in range(len(names)):
        got = moved & (owner == qi)
        if not got.any():
            continue
        base = (owner == qi) & ~moved
        _, lab = cv2.connectedComponents((cover[qi] | base | got).astype(np.uint8))
        keep = np.unique(lab[base & (lab > 0)])
        back = got & ~np.isin(lab, keep[keep > 0])
        owner[back] = hint[back]
        conf[back] = np.where(hint[back] < 0, CONF_NONE,
                              np.where(hint_cover[back], CONF_COVER, np.where(hint_tagged[back], CONF_NONE, CONF_HINT)))
        moved &= ~back
    ring_k = np.ones((3, 3), np.uint8)
    # 背層（後髮）的圖層在臉後面畫的是深色，和臉上的深色妝（眼眶、鼻、嘴）同色：上面只憑顏色相符就把它們改判給背層，
    # 頭的圖層上開洞。顏色之外的證據都說是前面的部件：多邊形、它自己的圖層蓋著這裡、而且這一塊被它確定的像素圍住
    # 整圈圍住（背層不會從不透明的頭中間露出來）。有一點連著背層或別的部件就不算（臉旁、髮際線的頭髮），仍歸背層
    behind = back_layers(order)
    for qi, n in enumerate(names):
        if n not in behind:
            continue
        for j in range(qi + 1, len(names)):
            _, lab, stats, _ = cv2.connectedComponentsWithStats(((owner == qi) & (hint == j) & cover[j]).astype(np.uint8))
            for c in range(1, len(stats)):
                x, y, bw, bh = stats[c, :4]
                y0, x0, y1, x1 = max(0, y - 1), max(0, x - 1), y + bh + 1, x + bw + 1
                blob = lab[y0:y1, x0:x1] == c
                ring = cv2.dilate(blob.astype(np.uint8), ring_k).astype(bool) & ~blob
                if ring.any() and (owner[y0:y1, x0:x1][ring] == j).all():
                    owner[y0:y1, x0:x1][blob] = j
                    conf[y0:y1, x0:x1][blob] = CONF_COVER
                    moved[y0:y1, x0:x1][blob] = False
    # 鏤空的遮擋物（蕾絲）孔裡看得到後面的部件，被陰影壓暗：留在後面部件的圖層上會變成一圈點狀殘留。
    # 被同一個前面部件包圍的極小像素島歸那個部件（看起來就是它的孔），後面的部件在那裡由補圖接手
    hole_max = max(6, round(HOLE_FRAC * int(fg.sum())))
    for qi in range(len(names) - 1):
        _, lab, stats, _ = cv2.connectedComponentsWithStats(((owner == qi) & fg).astype(np.uint8))
        for c in np.nonzero(stats[1:, cv2.CC_STAT_AREA] <= hole_max)[0] + 1:
            x, y, bw, bh = stats[c, :4]
            y0, x0, y1, x1 = max(0, y - 1), max(0, x - 1), y + bh + 1, x + bw + 1
            blob = lab[y0:y1, x0:x1] == c
            ring = cv2.dilate(blob.astype(np.uint8), ring_k).astype(bool) & ~blob
            around = owner[y0:y1, x0:x1][ring]
            if len(around) == 0:
                continue
            j = int(np.bincount(np.maximum(around, 0)).argmax())
            if j > qi and (around == j).mean() >= HOLE_RING:
                owner[y0:y1, x0:x1][blob] = j
                conf[y0:y1, x0:x1][blob] = CONF_RIM
                moved[y0:y1, x0:x1][blob] = True
    conf[~fg] = 0
    unknown = fg & (conf < CONF_MIN)

    src_a = rgba[..., 3]
    visible = {n: np.where(owner == i, src_a, 0).astype(np.uint8) for i, n in enumerate(names)}
    zmap = np.full(shape, -10 ** 9, np.int64)  # 每個像素的擁有者的 z
    for i, n in enumerate(names):
        zmap[owner == i] = z[n]

    def shapes(alpha, tags):
        """{部件: Amodal}、{部件: Repair}、{部件: 切圖範圍}、{部件: 候選圖取用範圍（uint8）}。"""
        amodal, repair, masks, region = {}, {}, {}, {}
        gap_k = np.ones((GAP, GAP), np.uint8)
        for i, n in enumerate(names):
            vis = owner == i
            front = fg & (zmap > z[n])  # 被前面的部件擋住的地方
            if tags[n] and vis.any():
                # 只靠 1～2px 細線連到部件的東西（圖層畫進來的遮擋物描邊、孤立弧線）不算完整輪廓：開運算切斷細線後，
                # 只留和看得見的部分相連的主體，再把主體邊緣 2px 內的原始像素補回
                solid = alpha[n] > 128
                main = _touching(cv2.morphologyEx(solid.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)).astype(bool),
                                 vis, 5)
                body = solid & cv2.dilate(main.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
                # 再封住主體上的窄縫（圖層在被擋住的地方常留一道縫，上層一動就露出來）。要在選主體之後：否則會把旁邊的弧線黏回來
                body = cv2.morphologyEx(body.astype(np.uint8), cv2.MORPH_CLOSE, gap_k).astype(bool) & fg
                region[n] = np.where(body, np.where(solid, alpha[n], 255), 0).astype(np.uint8)
                amodal[n] = np.maximum(visible[n], region[n]).astype(np.uint8)
                # 前面部件的 Unknown 像素仍留在前面那個部件的圖層上、會跟著它動，下面要補；不屬於任何部件的 Unknown 不在 front 裡
                rep = body & front
            else:  # 沒有圖層證據：沒有完整輪廓，補圖範圍退回「多邊形內被擋住的地方」（v1.2.1 的定義）
                amodal[n] = None
                rep = hints[n] & front
            repair[n] = np.where(rep, 255 if amodal[n] is None else amodal[n], 0).astype(np.uint8)
            masks[n] = vis | rep
        return amodal, repair, masks, region

    amodal, repair, masks, _ = shapes(alpha, tags)

    def cleaned(cand, n):
        """候選圖在被遮區把擋在前面的部件畫了進來（後髮圖層在臉的位置畫出膚色）：輪廓照用，那些地方改用部件看得見的紋理。
        只換「不像自己、而且像那個像素前面的部件」的顏色；被遮住的部分本來就可能是別種材質（靴子上方的襪子），只是不像自己不算。
        回傳 (新候選或 None, 被換掉的比例)。"""
        i = names.index(n)
        mine = owner == i
        solid = mine & (rgba[..., 3] > 200)
        hidden = (cand[..., 3] > 128) & ~mine
        bad = material.foreign(cand[..., :3], hidden, material.palette(rgba[..., :3], solid))
        copied = np.zeros_like(bad)
        for j in np.unique(owner[bad]):
            if j < 0 or j == i:
                continue
            pal = material.palette(rgba[..., :3], (owner == j) & (rgba[..., 3] > 200))
            if pal is None:  # 前面的部件樣本太少，沒有依據說這是抄來的
                continue
            at = bad & (owner == j)
            copied |= at & ~material.foreign(cand[..., :3], at, pal)
        bad = copied
        frac = float(bad.sum()) / max(1, int(hidden.sum()))
        if frac < material.FOREIGN_MIN:
            return None, round(frac, 4)
        bad = cv2.dilate(bad.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & hidden  # 連異材質邊緣的混色一起換掉
        rgb = np.where(mine[..., None], rgba[..., :3], cand[..., :3])
        new = material.resynthesize(rgb, bad, solid | (hidden & ~bad))
        if new is None:
            return None, round(frac, 4)
        out = cand.copy()
        out[..., :3] = np.where(bad[..., None], new, cand[..., :3])
        return out, round(frac, 4)

    seeds = {}
    for seed, layers, a, _, t in per_seed:
        _, _, m, reg = shapes(a, t)
        seeds[seed] = {"tags": t, "masks": m, "cleaned": cleaned,
                       "candidate": (lambda n, layers=layers, reg=reg, t=t: _candidate(layers, t[n], reg[n]) if n in reg else None)}
    unresolved = {}
    for i, n in enumerate(names):
        area = int((hint == i).sum())
        frac = float((unknown & (hint == i)).sum()) / area if area else 0.0
        if frac > UNKNOWN_MAX:
            unresolved[n] = round(frac, 4)
    counts = {n: int((moved & (owner == i)).sum()) for i, n in enumerate(names)}
    return {"names": names, "owner": owner, "unknown": unknown, "confidence": conf, "visible": visible, "amodal": amodal,
            "repair": repair, "masks": masks, "moved": {n: c for n, c in counts.items() if c}, "seeds": seeds,
            "tags": tags, "unresolved": unresolved,
            # 沒有採用任何圖層候選時的切圖範圍：看得見的照歸屬，要補的範圍退回 v1.2.1 的定義（多邊形內被擋住的地方）。
            # 原有引擎的 OpenCV 修補是依多邊形範圍校準的，給它更大的完整輪廓只會補得更差（實測 05 arm_l 被遮 4%→8%）
            "fallback": {n: (owner == i) | (hints[n] & fg & (zmap > z[n])) for i, n in enumerate(names)}}


def from_masks(rgba, parts, masks):
    """沒有圖層證據時的歸屬：就是多邊形疊起來的結果（與 v1.2.1 的切圖相同）。Amodal 一律未知。"""
    fg = rgba[..., 3] > ALPHA_MIN
    order = sorted(parts, key=lambda p: p["z"])
    names = [p["name"] for p in order if p["name"] in masks]
    owner = np.full(fg.shape, -1, np.int32)
    for i, n in enumerate(names):
        owner[masks[n] & fg] = i
    conf = np.where(owner >= 0, CONF_HINT, 0).astype(np.uint8)
    unknown = fg & (owner < 0)
    visible = {n: np.where(owner == i, rgba[..., 3], 0).astype(np.uint8) for i, n in enumerate(names)}
    repair = {n: np.where(masks[n] & fg & (owner > i), 255, 0).astype(np.uint8) for i, n in enumerate(names)}
    return {"names": names, "owner": owner, "unknown": unknown, "confidence": conf, "visible": visible,
            "amodal": {n: None for n in names}, "repair": repair, "masks": masks, "moved": {}, "tags": {n: [] for n in names},
            "unresolved": {}}


ENCLOSED_MIN = 12  # 封閉區塊至少這麼多像素才提示：再小的是反鋸齒縫，不是眼睛或蕾絲孔


def enclosed_behind(owner, names):
    """每個部件看得見的範圍裡，被它整圈包住、卻歸給排在它後面的部件的區塊（例如臉上的眼嘴歸給後髮，或蕾絲的鏤空孔）。
    owner：每個像素屬於 names 的第幾個（由後到前，-1＝沒有歸屬）。回傳 [{part, owner, px, regions, bbox}]，每對部件一筆。
    只提示：幾何上分不出鏤空與歸屬錯誤（K-78），不改歸屬。"""
    out = []
    for i, part in enumerate(names):
        n, lab = cv2.connectedComponents((~np.pad(owner == i, 1)).astype(np.uint8), connectivity=4)
        holes = np.where(lab[1:-1, 1:-1] == lab[0, 0], 0, lab[1:-1, 1:-1])  # 連到圖外的是外面，不是洞
        found = {}
        for j in range(i):
            ids, counts = np.unique(holes[(owner == j) & (holes > 0)], return_counts=True)
            ids = ids[counts >= ENCLOSED_MIN]
            if len(ids):
                found[j] = np.isin(holes, ids) & (owner == j)
        for j, region in found.items():
            ys, xs = np.nonzero(region)
            out.append({"part": part, "owner": names[j], "px": int(region.sum()),
                        "regions": int(len(np.unique(holes[region]))),
                        "bbox": [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]})
    return out


def _palette(n):
    hsv = np.zeros((1, max(n, 1), 3), np.uint8)
    hsv[0, :, 0] = (np.arange(max(n, 1)) * 180 * 0.618) % 180  # 黃金比例取色相：相鄰索引顏色差很多
    hsv[0, :, 1], hsv[0, :, 2] = 200, 235
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)[0]


def write(wd, own, evidence):
    """寫出 masks/：ownership.png（索引，0＝背景，255＝Unknown）、confidence.png、unknown.png、每個部件的三張遮罩、
    ownership_preview.png（給人看的彩色圖）與 ownership.json。evidence：這次歸屬的依據（seethrough／polygon）。"""
    out = wd / "masks"
    out.mkdir(exist_ok=True)
    for old in out.glob("*.png"):
        if not old.name.endswith(".exposed.png"):  # 露出圈歸 expose 管：重跑 prepare 匯入生成圖時還要用上一次的圈（D-97）
            old.unlink()
    names = own["names"]
    index = np.where(own["owner"] >= 0, own["owner"] + 1, 0).astype(np.uint8)
    index[own["unknown"]] = UNKNOWN
    Image.fromarray(index).save(out / "ownership.png")
    Image.fromarray(own["confidence"]).save(out / "confidence.png")
    Image.fromarray(own["unknown"].astype(np.uint8) * 255).save(out / "unknown.png")
    pal = _palette(len(names))
    preview = np.full(index.shape + (3,), 255, np.uint8)
    for i in range(len(names)):
        preview[own["owner"] == i] = pal[i]
    preview[own["unknown"]] = (0, 0, 0)
    Image.fromarray(preview).save(out / "ownership_preview.png")
    info = {}
    for i, n in enumerate(names):
        Image.fromarray(own["visible"][n]).save(out / f"{n}.visible.png")
        Image.fromarray(own["repair"][n]).save(out / f"{n}.repair.png")
        if own["amodal"][n] is not None:
            Image.fromarray(own["amodal"][n]).save(out / f"{n}.amodal.png")
        mine = own["owner"] == i
        info[n] = {"index": i + 1, "color": [int(c) for c in pal[i]], "layers": own["tags"].get(n, []),
                   "visible_px": int(mine.sum()), "repair_px": int((own["repair"][n] > 0).sum()),
                   "amodal": "unknown" if own["amodal"][n] is None else "known",
                   "mean_confidence": round(float(own["confidence"][mine].mean()) / 255, 3) if mine.any() else None,
                   "moved_in_px": own["moved"].get(n, 0), "unknown_px": int((own["unknown"] & mine).sum())}
        if n in own["unresolved"]:
            info[n]["unresolved"] = f"提示範圍內有 {own['unresolved'][n]:.0%} 的像素沒有可靠證據"
    doc = {"evidence": evidence, "unknown_value": UNKNOWN, "unknown_px": int(own["unknown"].sum()), "parts": info}
    save_json(out / "ownership.json", doc)
    return doc
