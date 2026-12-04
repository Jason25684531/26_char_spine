"""動畫模板 → Spine 關鍵影格。可在 Spine 內逐格修改。

模板依骨頭的 role 查表。數值是「motion = 1 時」的幅度：
旋轉為角度，位移為角色高度的比例；s 是肢體在身體哪一側（畫面左 -1、右 +1，讓旋轉朝外），
a 是第幾次循環的方向（+1／-1，讓左右交替）。實際幅度再乘上每根骨頭的 motion 係數。
"""
import cmath
import math
from pathlib import Path

from . import C2SError, NeedsInput, load_json, save_json

MOTIONS = ("idle", "happy", "walk", "shake")
CHANNELS = {"rotate": ["value"], "translate": ["x", "y"], "scale": ["x", "y"]}

# 數值依據：docs/motion/reference_analysis.md（四支參考影片，括號內為規則編號）與 Spine-SKILL（docs/motion/spine_skill_mapping.md）
IDLE = {  # 週期 1.3 秒（I1：影片 1.0～1.33 秒）：呼吸下沉、頭部起伏約 2.5%（I2），手比頭早 0.15 秒（I4/I5），頭髮晚 0.1 秒（I7）
    "hip": {"translate": lambda s, a, h: [(0, 0, 0), (0.65, 0, -0.02 * h), (1.3, 0, 0)]},
    "body": {"scale": lambda s, a, h: [(0, 1, 1), (0.65, 1.015, 0.985), (1.3, 1, 1)]},
    "head": {"rotate": lambda s, a, h: [(0, 0), (0.33, 1.5), (0.98, -1.5), (1.3, 0)],  # I6：±1～2°
             # v1.4.1 頭部呼吸：頭已繼承身體的 ±1.5%，自己再加 1%、晚身體 0.1 秒（同頭髮對頭的延遲），合計約 2.5% 不改變輪廓
             "scale": lambda s, a, h: [(0, 1, 1), (0.75, 1.01, 0.99), (1.3, 1, 1)]},
    "arm": {"rotate": lambda s, a, h: [(0, 0), (0.5, 4 * s), (1.3, 0)]},
    "hair": {"rotate": lambda s, a, h: [(0, 0), (0.43, 3), (1.08, -3), (1.3, 0)]},
    "skirt": {"scale": lambda s, a, h: [(0, 1, 1), (0.75, 1.012, 0.99), (1.3, 1, 1)]},
    "prop": {"rotate": lambda s, a, h: [(0, 0), (0.65, -1 * s), (1.3, 0)]},  # P1：雙手捧著的道具 ±1°
    "accessory": {"rotate": lambda s, a, h: [(0, 0), (0.43, 1.5), (1.13, -1), (1.3, 0)]},
}

ARM_PEAK = 135  # Happy 舉起的手：從下垂舉到水平以上 45°（H4：影片 45～60°）


def _happy_arm(s, a, h):
    """H4：每個循環一隻手舉起揮動（±10°），另一隻張開往下；兩個循環左右交替。"""
    if s == a:
        return [(0, 0), (0.13, -10 * s), (0.33, ARM_PEAK * s), (0.5, (ARM_PEAK - 20) * s), (0.67, ARM_PEAK * s),
                (0.84, (ARM_PEAK - 20) * s), (1.0, 60 * s), (1.2, 0)]
    return [(0, 0), (0.33, 30 * s), (0.8, 22 * s), (1.2, 0)]


HAPPY = {  # 週期 1.2 秒，2 次（左右交替）：蹲 0.13s（H1）→ 起跳 0.2s 升 11.5%（H2）→ 落地緩衝 → 一次小彈跳 3.5%（H3）→ 回穩
    # hip 在離地、著地的瞬間都有 y=0 的關鍵格（腳鎖在地面要求每一段不跨過地面）
    "hip": {"translate": lambda s, a, h: [(0, 0, 0), (0.13, 0, -0.035 * h), (0.18, 0, 0), (0.33, 0, 0.115 * h),
                                          (0.53, 0, 0), (0.6, 0, -0.03 * h), (0.67, 0, 0), (0.79, 0, 0.035 * h),
                                          (0.91, 0, 0), (0.96, 0, -0.02 * h), (1.2, 0, 0)]},
    # Spine-SKILL P0-4：伸展最大在起跳（往上速度最大），頂點回原形，著地壓扁
    "body": {"scale": lambda s, a, h: [(0, 1, 1), (0.13, 1.05, 0.93), (0.22, 0.96, 1.06), (0.33, 1, 1), (0.6, 1.05, 0.94),
                                       (0.7, 0.98, 1.03), (0.79, 1, 1), (0.96, 1.03, 0.97), (1.2, 1, 1)],
             "rotate": lambda s, a, h: [(0, 0), (0.33, 4 * a), (1.2, 0)]},
    "head": {"rotate": lambda s, a, h: [(0, 0), (0.13, -3 * a), (0.45, 10 * a), (0.85, -3 * a), (1.2, 0)],  # H5：約 11°
             # v1.4.1 頭的擠壓伸展（D8）：頭是 body 的子骨頭，已繼承身體的 1.05×0.93／0.96×1.06（合計再翻倍就太軟）；
             # 參考影片的頭幾乎不變形（目測 Happy.mp4 f124–f147 的頭部放大圖，估計），所以只疊 2.5～3.5%，
             # 每個高點晚身體 0.03 秒（一格）：形變由軀幹傳到頭，身體回正時頭還有一點餘勢，活潑感來自時間差而不是幅度
             "scale": lambda s, a, h: [(0, 1, 1), (0.16, 1.025, 0.97), (0.25, 0.975, 1.03), (0.36, 1, 1), (0.63, 1.03, 0.965),
                                       (0.73, 0.985, 1.015), (0.82, 1, 1), (0.99, 1.015, 0.985), (1.2, 1, 1)]},
    "arm": {"rotate": _happy_arm},
    "leg": {"rotate": lambda s, a, h: [(0, 0), (0.33, 12 * s), (0.53, 0), (1.2, 0)]},
    # 被道具帶著的手（雙手抱樂器）：幅度受接觸約束限制，改用一個週期 5 次的撥弦節奏表現動作（最大轉角與 arm 相同，約束上限不變）
    "arm_strum": {"rotate": lambda s, a, h: [(0, 0), (0.2, ARM_PEAK * s), (0.4, -ARM_PEAK * s), (0.6, ARM_PEAK * s),
                                             (0.8, -ARM_PEAK * s), (1.0, ARM_PEAK * s), (1.2, 0)]},
    # 次要動作（I7、Spine-SKILL P0-6）：落後帶動它的身體 0.07～0.1 秒，著地後還有餘擺
    # v1.4.0：整組往後移 0.14 秒。原本頭髮的高點（0.43）比頭的高點（0.45）早，和參考影片（頭髮晚約 0.08 秒）相反。
    # 頭髮掛在頭下面，畫面上的角度是「頭＋頭髮自己」：自己要晚 0.14 秒，畫面上才晚得出一格（scripts/dev/motion_compare.py 實測）
    "hair": {"rotate": lambda s, a, h: [(0, 0), (0.39, -4 * a), (0.59, 6 * a), (0.82, -8 * a), (1.01, 4 * a), (1.13, -3 * a), (1.2, 0)]},
    "skirt": {"scale": lambda s, a, h: [(0, 1, 1), (0.23, 1.04, 0.95), (0.32, 0.97, 1.05), (0.43, 1, 1), (0.7, 1.04, 0.95),
                                        (0.8, 0.98, 1.03), (0.89, 1, 1), (1.06, 1.02, 0.98), (1.2, 1, 1)]},
    "prop": {"rotate": lambda s, a, h: [(0, 0), (0.23, -6 * s), (0.5, 8 * s), (0.85, -4 * s), (1.2, 0)]},
    "accessory": {"rotate": lambda s, a, h: [(0, 0), (0.23, -2 * a), (0.55, 5 * a), (0.95, -2 * a), (1.2, 0)]},
    # 地面影子留在原地：蹲下、落地時略大，跳到最高時縮小（時間對齊 hip）
    "ground": {"scale": lambda s, a, h: [(0, 1, 1), (0.13, 1.04, 1.04), (0.33, 0.8, 0.8), (0.53, 1, 1), (0.6, 1.03, 1.03),
                                         (0.79, 0.93, 0.93), (0.91, 1, 1), (0.96, 1.02, 1.02), (1.2, 1, 1)]},
}

# Walk：原地踏步循環。對照 bandicam（雙手捧花踏步，reference_analysis.md 第 1 節）：週期 1.12 秒＝左右各一步，
# 每步身體沉一次（參考 2.5%），頭髮約為頭的 4 倍且晚 0.08 秒，捧著的東西鎖在軀幹上（±1°）。
# 腿的步態另由 _walk_legs 產生（見 WALK_STRIDE 上方的說明）：s=+1 的腳在週期頭尾抬到最高，s=-1 的在半個週期。
# v1.5.1 重心轉移（審查：v1.5.0 的 walk 身體傾斜 0°、左右擺的極值落在兩腳著地，看起來是上下晃）：
#   兩腳著地（0.28、0.84）：hip 最低、回到中間、身體直立、兩腿最開；
#   單腳支撐（0、0.56，另一隻腳抬到最高）：hip 最高、移向支撐腳、身體往支撐腳傾斜 LEAN 度。
#   頭、手、頭髮、裙擺、飾品是跟隨者：照「畫面上的角度」設計（相對身體幾倍、晚幾秒），再換算成自己的旋轉。
WALK_PERIOD = 1.12
_W = 2 * math.pi / WALK_PERIOD
LEAN = 4.0  # 身體往支撐腳傾斜（度）。t=0 支撐的是畫面左的腳（s=-1），上身往左倒＝旋轉為正
WALK_SWAY = 0.009  # hip 往支撐腳的側移（角色高度的比例；參考範圍：左右擺全幅 0.8～2%）
WALK_BOB = 0.028  # 兩腳著地時 hip 下沉（參考範圍 2～3%）


def _late(z, seconds):
    """擺動 z 晚 seconds 秒。"""
    return z * cmath.exp(-1j * _W * seconds)


def _sway(z):
    """一個 walk 週期左右各一次的擺動：數值 = Re(z·e^{iωt})，|z| 是幅度，z 的角度決定極值的時間。
    關鍵格放在兩個極值與週期頭尾（首尾數值相同，可循環）。"""
    peak = round(-cmath.phase(z) / _W % WALK_PERIOD, 3) % WALK_PERIOD
    ext = {peak: abs(z), round((peak + WALK_PERIOD / 2) % WALK_PERIOD, 3): -abs(z)}
    v0 = ext.get(0.0, z.real)
    return sorted({**ext, 0.0: v0, WALK_PERIOD: v0}.items())


_HEAD = _late(0.5 * LEAN, 0.08)  # 頭在畫面上只傾斜身體的一半（自己反向補償）、晚 0.08 秒
_WALK_ARM = _late(-0.5 * LEAN, 0.1) - LEAN
HOLD_SWING = 3.0  # 單手拿著道具的手在 walk 只擺 v1.5.0 的 ±3°：道具相對身體要鎖住（參考影片 ±1°，motion_compare 上限 2°）
WALK = {
    "hip": {"translate": lambda s, a, h: [(0, -WALK_SWAY * h, 0), (0.28, 0, -WALK_BOB * h), (0.56, WALK_SWAY * h, 0),
                                          (0.84, 0, -WALK_BOB * h), (1.12, -WALK_SWAY * h, 0)]},
    "body": {"scale": lambda s, a, h: [(0, 1, 1), (0.28, 1.012, 0.988), (0.56, 1, 1), (0.84, 1.012, 0.988), (1.12, 1, 1)],
             "rotate": lambda s, a, h: _sway(LEAN)},
    "head": {"rotate": lambda s, a, h: _sway(_HEAD - LEAN)},
    # 手像鐘擺：畫面上往身體傾斜的反方向擺一半、晚 0.1 秒（兩手同向，不乘 s）
    "arm": {"rotate": lambda s, a, h: _sway(_WALK_ARM)},
    # 腿的步態由 _walk_legs 產生，這裡的峰值是它偏離垂直的最小幅度（v1.5.0 的 ±12°，不得更小）
    "leg": {"rotate": lambda s, a, h: [(0, 0), (0.28, 12 * s), (0.56, 0), (0.84, -12 * s), (1.12, 0)]},
    "hair": {"rotate": lambda s, a, h: _sway(_late(5 * _HEAD, 0.08) - _HEAD)},
    # 裙擺：下襬在畫面上擺向支撐腳 3°、晚 0.12 秒。數值是掛在身體下的裙子（身體傾斜會把下襬甩向另一邊，要先抵銷）；
    # 掛在 hip 下的裙子沒有身體傾斜要抵銷，同一組數值讓下襬擺得更大（約 7°），腳被裙子蓋住時靠它看出步伐
    "skirt": {"scale": lambda s, a, h: [(0, 1, 1), (0.36, 1.02, 0.985), (0.56, 1, 1), (0.92, 1.02, 0.985), (1.12, 1, 1)],
              "rotate": lambda s, a, h: _sway(_late(-3, 0.12) - LEAN)},
    "prop": {"rotate": lambda s, a, h: [(0, 0), (0.28, 1 * s), (0.84, -1 * s), (1.12, 0)]},
    "accessory": {"rotate": lambda s, a, h: _sway(_late(2.5 * _HEAD, 0.08) - _HEAD)},
    "ground": {"scale": lambda s, a, h: [(0, 1, 1), (0.28, 1.03, 1.03), (0.56, 1, 1), (0.84, 1.03, 1.03), (1.12, 1, 1)]},
}
WALK_LIFT = 0.04  # 擺動腳抬起的高度（角色高度的比例）
# v1.5.1 步態（審查：腳停在原圖姿勢、同一隻腳永遠在前、只有身體上下晃）。每隻腿是一張繞髖關節轉的剛性圖層（沒有膝蓋），
# 原圖常常已是跨步姿勢，所以擺動以「垂直」為中心：兩腳輪流在前、在後，在身體下交叉。
#   支撐期（WALK_DUTY）：最低點貼在地面上，從最前面等速往後滑到最後面（原地走＝腳下的地面往後跑）。
#   擺動期：抬起 WALK_LIFT、平滑地送回最前面。落地與 hip 最低、身體直立的時刻相同；單腳支撐的中段 hip 最高、重心移向支撐腳。
# 接地：腿轉開後垂直投影變短。關節留在原位（不往下拉，FO 10.4 撤回的版本拉了 1.5%，validator 量到腳沉 1.5%），
# 改沿著骨頭方向伸長剛好補上；比原圖還長時（原圖是跨步）改把關節抬起。地面＝這隻腳在原圖裡的最低點（rig 的 soles）。
WALK_STRIDE = 0.07  # 支撐腳底從關節正下方往前、往後各走多遠（角色高度的比例）
WALK_SWING_MAX = 28  # 腿偏離垂直最多幾度：剛性的腿轉更多，腳掌會翹起、腿根補圖的切邊會露出裙外
WALK_DUTY = 0.56  # 一隻腳著地的時間占週期的比例；> 0.5，交接時兩腳短暫同時著地
WALK_CONTACT = 0.28  # s=+1 的腳落地的時刻（秒），s=-1 晚半個週期

# Shake：左右搖擺循環。對照 亡灵角色 的 sway 段（reference_analysis.md 第 2 節）：週期 1.0 秒，頭左右歪約 ±9.5°。
# 上半身繞著腰傾斜，腳留在原地；手和抱著的東西跟著身體，不自己甩。
SHAKE = {
    "hip": {"translate": lambda s, a, h: [(0, 0, 0), (0.25, 0, -0.012 * h), (0.5, 0, 0), (0.75, 0, -0.012 * h), (1.0, 0, 0)]},
    "body": {"rotate": lambda s, a, h: [(0, 0), (0.25, 5), (0.75, -5), (1.0, 0)]},
    "head": {"rotate": lambda s, a, h: [(0, 0), (0.3, 9.5), (0.8, -9.5), (1.0, 0)]},
    "arm": {"rotate": lambda s, a, h: [(0, 0), (0.3, 3 * s), (0.8, -3 * s), (1.0, 0)]},
    "hair": {"rotate": lambda s, a, h: [(0, 0), (0.38, 7), (0.88, -7), (1.0, 0)]},
    "skirt": {"scale": lambda s, a, h: [(0, 1, 1), (0.33, 1.02, 0.985), (0.5, 1, 1), (0.83, 1.02, 0.985), (1.0, 1, 1)]},
    "prop": {"rotate": lambda s, a, h: [(0, 0), (0.3, 0.5), (0.8, -0.5), (1.0, 0)]},  # 抱著的東西跟著身體，幾乎不自己轉
    "accessory": {"rotate": lambda s, a, h: [(0, 0), (0.38, 3), (0.88, -3), (1.0, 0)]},
}

# 模板、週期秒數、循環次數
TEMPLATES = {"idle": (IDLE, 1.3, 1), "happy": (HAPPY, 1.2, 2), "walk": (WALK, WALK_PERIOD, 2), "shake": (SHAKE, 1.0, 2)}

# 半身（humanoid-bust）：被畫面切斷的下緣不能往上露出來。跳躍改成同節奏往下彈（一半幅度：整段往下 11.5% 會把半個角色
# 移出畫面），身體不旋轉（任何旋轉都會讓下緣一角翹起），沒有腿與地面影子。頭、手、頭髮、裙擺、道具的動作與全身相同。
# Idle 的 hip 本來就只往下沉，直接沿用。
HAPPY_BUST = {**{k: v for k, v in HAPPY.items() if k not in ("leg", "ground")},
              "hip": {"translate": lambda s, a, h: [(t, x, -abs(y) / 2) for t, x, y in HAPPY["hip"]["translate"](s, a, h)]},
              "body": {"scale": HAPPY["body"]["scale"]}}
BUST_TEMPLATES = {"idle": TEMPLATES["idle"], "happy": (HAPPY_BUST, 1.2, 2)}


def template_for(rig, motion):
    return (BUST_TEMPLATES if rig.get("preset") == "humanoid-bust" else TEMPLATES)[motion]


def applicable(rig, motion):
    """這個角色做不做得了這個動作。半身沒有腿也不能傾斜身體（下緣會翹起），只做 idle 與 happy。"""
    return motion in (BUST_TEMPLATES if rig.get("preset") == "humanoid-bust" else TEMPLATES)


def parse_motions(motion):
    """"happy,walk" → ["idle", "happy", "walk"]。idle 一律包含。"""
    names = list(dict.fromkeys(["idle", *[m.strip() for m in motion.split(",") if m.strip()]]))
    bad = [m for m in names if m not in MOTIONS]
    if bad:
        raise C2SError(f"未知的動作：{', '.join(bad)}（可用：{', '.join(MOTIONS)}，多個以逗號分隔）")
    return names


def _slopes(times, values):
    """每個關鍵格的切線斜率（Fritsch-Carlson 單調插值）：數值穿越關鍵格時保留速度，極值處為 0，不會衝過頭。
    首尾數值相同（循環）時，接縫兩側用同一個斜率，循環接起來沒有停頓（Spine-SKILL：接縫要看速度，不只看數值）。"""
    n = len(times)
    h = [times[i + 1] - times[i] for i in range(n - 1)]
    d = [(values[i + 1] - values[i]) / h[i] if h[i] else 0.0 for i in range(n - 1)]

    def fc(d0, d1, h0, h1):
        if d0 * d1 <= 0:
            return 0.0
        w1, w2 = 2 * h1 + h0, h1 + 2 * h0
        return (w1 + w2) / (w1 / d0 + w2 / d1)
    m = [0.0] * n
    for i in range(1, n - 1):
        m[i] = fc(d[i - 1], d[i], h[i - 1], h[i])
    if n > 2 and abs(values[0] - values[-1]) < 1e-9:
        m[0] = m[-1] = fc(d[-1], d[0], h[-1], h[0])
    return m


def _keys(frames, channels):
    """frames: [(time, v1[, v2])] → Spine keys，bezier 切線見 _slopes。
    4.x 的 curve 是絕對座標：每個 channel 四個數字 [t1, v1, t2, v2]，時間控制點在 1/3 處。"""
    times = [f[0] for f in frames]
    slopes = [_slopes(times, [f[1 + j] for f in frames]) for j in range(len(channels))]
    keys = []
    for i, frame in enumerate(frames):
        t, values = frame[0], frame[1:]
        key = {"time": round(t, 4)} if t else {}
        key.update({c: round(v, 3) for c, v in zip(channels, values)})
        if i < len(frames) - 1:
            t1, nxt = frames[i + 1][0], frames[i + 1][1:]
            third = (t1 - t) / 3
            key["curve"] = [round(n, 4) for j, (v, v1) in enumerate(zip(values, nxt))
                            for n in (t + third, v + slopes[j][i] * third, t1 - third, v1 - slopes[j][i + 1] * third)]
        keys.append(key)
    return keys


def _timeline(make, s, h, period, count, factor, base):
    """把一個週期重複 count 次（後續週期的第 0 格與前一週期最後一格重疊），幅度乘上 factor。"""
    frames = []
    for i in range(count):
        for t, *vals in make(s, 1 if i % 2 == 0 else -1, h)[1 if i else 0:]:
            frames.append((t + i * period, *[base + (v - base) * factor for v in vals]))
    return frames


CONTACT_TOL = 0.01  # attach 接觸點因旋轉產生的最大位移（角色高度的比例）；校準依據見 docs/DECISIONS.md D-32


def _template_role(rig, bone, template):
    """被道具帶著的手（手掛在道具骨頭下，例如雙手抱吉他）改用撥弦節奏；手裡拿著的東西（道具掛在手下）不適用。"""
    role = rig["roles"].get(bone)
    parent = next((b.get("parent") for b in rig["bones"] if b["name"] == bone), None)
    return "arm_strum" if role == "arm" and rig["roles"].get(parent) == "prop" and "arm_strum" in template else role


def contact_limits(rig, motion):
    """attach 約束：讓「模板最大轉角 × 關節到接觸點的距離 ≤ 容許位移」的幅度上限。{骨頭: 上限}"""
    template = template_for(rig, motion)[0]
    world = {b["name"]: b["world"] for b in rig["bones"] if "world" in b}
    h = rig["height"]
    parent = {b["name"]: b.get("parent") for b in rig["bones"]}

    def ancestors(n):
        while parent.get(n):
            n = parent[n]
            yield n
    limits = {}

    def limit(bone, r):
        make = template.get(_template_role(rig, bone, template), {}).get("rotate")
        peak = math.radians(max(abs(v) for _, v in make(1, 1, h))) if make else 0
        if peak and r:
            limits[bone] = min(limits.get(bone, 1.0), CONTACT_TOL * h / (peak * r))

    for c in rig.get("contacts", []):
        # 一方是另一方的祖先時（道具帶著抱它的手、手拿著道具），祖先的旋轉連同子骨頭一起帶動、不影響接觸，
        # 只限制子骨頭自己的旋轉。不再為了接觸縮小祖先的動作（「過度縮小動作」）
        pair = (c["a"], c["b"])
        for bone in [b for b in pair if not any(b in ancestors(o) for o in pair if o != b)]:
            # point 是重疊區的重心：關節在重疊區裡時重心距離近 0，但重疊區的遠端（手）仍會移動，
            # 所以加上與重疊區同面積的圓半徑（實測一個抱琴角色的右手：4px → 52px，否則撥弦照模板甩 135°）
            limit(bone, math.hypot(world[bone][0] - c["point"][0], world[bone][1] - c["point"][1])
                  + math.sqrt(c.get("area", 0) / math.pi))
    for arm, prop in ((b, parent[b]) for b, role in rig["roles"].items() if role == "arm"):
        if rig["roles"].get(prop) == "prop" and arm in world and prop in world:
            # 抱樂器的手掛在樂器下：樂器自己轉動會把肩膀（手臂關節）拖離身體，肩膀也是接觸點
            limit(prop, math.hypot(world[arm][0] - world[prop][0], world[arm][1] - world[prop][1]))
    return limits


RAISE_TARGET = ARM_PEAK - 90  # Happy 舉手的終點方向：外側水平再往上 45°（模板假設手臂下垂 -90°，舉 ARM_PEAK 到這裡）
MIN_RAISE = 30  # 已經舉起或伸直的手臂仍保留的揮動角度
PROP_TILT = 0.25  # 單手拿的道具跟著手傾斜的比例（其餘反向抵銷，保持直立）


def arm_reach(rotation, s):
    """依手臂初始方向（骨頭世界角度，y 向上）算出 Happy 舉手的比例：舉到 RAISE_TARGET 實際需要的角度 ÷ 模板的 ARM_PEAK。
    已經舉起的手臂照模板再轉 ARM_PEAK 會甩過頭、撞臉、露出背後的草稿（v1.0 只能靠縮小整段動作避開）。"""
    target = RAISE_TARGET if s > 0 else 180 - RAISE_TARGET
    need = s * ((target - rotation + 180) % 360 - 180)  # 朝外側（s 的方向）還要轉幾度
    return min(ARM_PEAK, max(MIN_RAISE, need)) / ARM_PEAK


ANCHOR_BOTTOM = ("body", "skirt")  # 擠壓伸展時下緣固定：以腰為中心縮放會讓長袍、裙襬往上縮，露出底下的腿（草稿）
# 頭不列入：頭的骨頭原點就是脖子（pivot「頭接脖子」，預設在外框 90% 高處），Spine 以原點縮放，脖子本來就不動。
# 改成固定外框下緣，頭部圖層含長髮時固定點會跑到髮尾，反而讓脖子移位（test_motions.py::test_head_squash_stays_on_the_neck）


def _bottom_drop(rig, bone):
    """骨頭原點到圖層下緣的世界距離（下緣在原點下方為正）。附件在世界座標中是正立的（rotation = -骨頭角度）。"""
    x, y, rot = next(b["world"] for b in rig["bones"] if b["name"] == bone)
    att = rig["attachments"][bone]
    r = math.radians(rot)
    center_y = y + att["x"] * math.sin(r) + att["y"] * math.cos(r)
    return y - (center_y - att["height"] / 2)


def _animation(rig, motion, tuning=None, overrides=None):
    template, period, count = template_for(rig, motion)
    world = {b["name"]: b["world"] for b in rig["bones"] if "world" in b}
    parent_of = {b["name"]: b.get("parent") for b in rig["bones"]}
    body_x = world["body"][0]
    limits = contact_limits(rig, motion)
    tune = (tuning or {}).get(motion, {})
    over = (overrides or {}).get(motion, {})  # 使用者的自然語言調整（parts.json 的 motion_overrides）
    bones = {}
    holders = {parent_of[b] for b, r in rig["roles"].items() if r == "prop"}  # 單手拿著道具的手（道具掛在手下）
    rotations = {}  # 骨頭: (rotate 影格, 幅度係數)
    factors = {}  # 骨頭: 幅度係數（walk 的腿用它決定步幅）
    hip_legs = sorted((b for b, r in rig["roles"].items() if r == "leg" and parent_of[b] == "hip"), key=lambda b: world[b][0])
    # 踏步要兩腳交替：側身的角色兩隻腳可能都在身體同一側，改依兩腳的左右順序分配相位
    stride = dict(zip(hip_legs, (-1, 1))) if motion == "walk" and len(hip_legs) == 2 else {}
    for bone, role in [("hip", "hip"), *((b, _template_role(rig, b, template)) for b in rig["roles"])]:
        s = stride.get(bone, -1 if world[bone][0] < body_x else 1)
        reach = 1.0
        if role == "arm" and motion == "happy":
            # 拿著東西的手只舉起展示，不把道具甩過頭砸到臉
            reach = MIN_RAISE / ARM_PEAK if bone in holders else arm_reach(world[bone][2], s)
        elif role == "arm" and motion == "walk" and bone in holders:
            reach = HOLD_SWING / abs(_WALK_ARM)
        wish = rig["motion"].get(bone, 1.0) * reach * over.get("energy", 1.0) * over.get(rig["roles"].get(bone, role), 1.0)
        factor = min(wish, limits.get(bone, math.inf)) * tune.get(bone, 1.0)  # 加大動作也不能讓手離開道具
        factors[bone] = factor
        if role not in template or factor == 0:
            continue
        tls = {}
        for tl, make in template[role].items():
            # squash 只乘在 v1.4.1 加的頭部擠壓伸展；身體、裙擺原有的縮放不受影響，所以 squash 0 等於 v1.4.0 的動畫
            f = factor * over.get("squash", 1.0) if tl == "scale" and role == "head" else factor
            if f == 0:
                continue
            frames = _timeline(make, s, rig["height"], period, count, f, 1 if tl == "scale" else 0)
            if tl == "scale" and role in ANCHOR_BOTTOM:
                # 畫面上的高度縮放 sy 讓下緣移動 d·(1-sy)，在父骨頭座標裡反向位移抵銷
                d, pr = _bottom_drop(rig, bone), math.radians(world.get(parent_of[bone], (0, 0, 0))[2])
                tls["translate"] = _keys([(t, d * (sy - 1) * math.sin(pr), d * (sy - 1) * math.cos(pr)) for t, _, sy in frames],
                                         CHANNELS["translate"])
            if tl == "scale" and _is_vertical(world[bone][2]):
                # 模板的 scale 是畫面上的（寬, 高）；Spine 的 scaleX 沿著骨頭，骨頭直立時要對調
                frames = [(t, sy, sx) for t, sx, sy in frames]
            tls[tl] = _keys(frames, CHANNELS[tl])
            rotations[bone] = (frames, factor) if tl == "rotate" else rotations.get(bone)
        bones[bone] = tls
    hip = bones.get("hip", {}).get("translate", [])
    if stride and hip:
        for bone, tls in _walk_legs(rig, hip, stride, factors, period, count).items():
            bones.setdefault(bone, {}).update(tls)
    elif any(k.get("y", 0) < 0 for k in hip):
        for bone in hip_legs:
            # 蹲下、落地時 hip 往下，腿是 hip 的子骨頭會一起沉進地面；hip 在地面以下的每一段取鏡像，腳留在地上
            # （Spine-SKILL：壓縮要抵著支撐面）。模板的 hip 在離地、著地的瞬間都有 y=0 的關鍵格，每一段不會跨過地面
            bones.setdefault(bone, {})["translate"] = _ground_lock(hip)
    for prop, (arm, (frames, _)) in ((p, (parent_of[p], rotations[parent_of[p]])) for p in bones
                                     if rig["roles"].get(p) == "prop" and rig["roles"].get(parent_of[p]) == "arm"
                                     and rotations.get(parent_of[p])):
        # 單手拿的道具（掛在手下）反向旋轉保持直立，只留 PROP_TILT 的傾斜：手往外舉時旗桿、托盤不會整根倒向頭。
        # 抱在身上的道具（掛在身體下）不適用：身體傾斜時它要跟著傾斜，否則會在懷裡轉動
        f = rotations[prop][1] if rotations.get(prop) else 1.0
        bones[prop]["rotate"] = _keys([(t, v * (PROP_TILT * f - 1)) for t, v in frames], CHANNELS["rotate"])
    speed = min(2.0, max(0.5, over.get("speed", 1.0)))
    if speed != 1.0:  # 只縮時間軸：關鍵格時間與曲線的時間控制點（每 4 個數的第 1、3 個）除以 speed，數值不變
        for keys in (k for tls in bones.values() for k in tls.values()):
            for key in keys:
                if "time" in key:
                    key["time"] = round(key["time"] / speed, 4)
                if "curve" in key:
                    key["curve"] = [round(n / speed, 4) if i % 2 == 0 else n for i, n in enumerate(key["curve"])]
    return {"bones": bones}


def _foot(rig, bone):
    """腿的關節世界座標 (x, y, 角度) 與腳底下凸包（骨頭本地座標）。舊的 rig.json 沒有 soles 時用圖層外框的下緣兩角。"""
    x, y, rot = next(b["world"] for b in rig["bones"] if b["name"] == bone)
    pts = rig.get("soles", {}).get(bone)
    if not pts:
        a = rig["attachments"][bone]
        r = math.radians(a["rotation"])
        pts = [(a["x"] + u * math.cos(r) - v * math.sin(r), a["y"] + u * math.sin(r) + v * math.cos(r))
               for u, v in ((-a["width"] / 2, -a["height"] / 2), (a["width"] / 2, -a["height"] / 2))]
    return x, y, rot, pts


def _walk_legs(rig, hip_keys, stride, factors, period, count, steps=32):
    """兩隻腿的步態（rotate、scale、translate），見 WALK_STRIDE 上方的說明。
    走向：原圖裡較低的腳在前。φ＝腳底相對關節偏離垂直的角度（往畫面右為正），rotate 關鍵格＝φ − 原圖的 φ。
    每格解出沿骨頭的伸長 k（scaleX）或關節的抬高，讓腳的最低點剛好在地面；translate 另外抵銷 hip 的位移（腳留在原地），
    擺動期再抬起。hip 的曲線取樣成密集的關鍵格再對消。s：-1 的腳比 s=+1 的晚半個週期落地。"""
    from .preview import _sample
    h = rig["height"]
    floor = max(abs(v) for _, v in WALK["leg"]["rotate"](1, 1, h))
    geo = {}
    for bone in stride:
        x, y, rot, pts = _foot(rig, bone)
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        world = [(x + u * c - v * s, y + u * s + v * c) for u, v in pts]
        ground = min(wy for _, wy in world)
        sole = [wx for wx, wy in world if wy <= ground + 0.01 * h]
        geo[bone] = (x, y, rot, pts, ground, sum(sole) / len(sole) - x, ground - y)
    low, high = sorted(stride, key=lambda b: geo[b][4])
    fwd = 1 if geo[low][0] + geo[low][5] >= geo[high][0] + geo[high][5] else -1
    out = {}
    for bone, s in stride.items():
        _, jy, rot0, pts, ground, dx, dy = geo[bone]
        length, phi0 = math.hypot(dx, dy), math.atan2(dx, -dy)
        f = factors.get(bone, 1.0)
        amp = max(math.radians(floor * f), min(math.radians(WALK_SWING_MAX), math.asin(min(1.0, WALK_STRIDE * h * f / length))))
        lift_h = WALK_LIFT * h * rig["motion"].get(bone, 1.0)  # 與 v1.5.0 相同的抬腳高度
        contact = WALK_CONTACT + (0 if s > 0 else period / 2)
        rot, sc, tr = [], [], []
        for i in range(steps * count + 1):
            t = round(i * period / steps, 4)
            p = ((t - contact) / period) % 1.0
            if p < WALK_DUTY:  # 支撐：腳底等速往後
                phi, lift = fwd * amp * (1 - 2 * p / WALK_DUTY), 0.0
            else:  # 擺動：抬起、送回前面
                q = (p - WALK_DUTY) / (1 - WALK_DUTY)
                phi, lift = -fwd * amp * math.cos(math.pi * q), lift_h * math.sin(math.pi * q)
            th = math.radians(rot0) + phi - phi0
            # 腳底點 (u, v) 伸長 k 後的高度＝jy + k·u·sinθ + v·cosθ；取讓最低點落在地面的 k，短了伸長、長了抬關節
            need = [(jy + v * math.cos(th) - ground) / (-u * math.sin(th)) for u, v in pts if -u * math.sin(th) > 1e-9]
            k = max(1.0, min(need, default=1.0))
            raise_ = max(0.0, ground - min(jy + u * math.sin(th) + v * math.cos(th) for u, v in pts))
            at = _sample(hip_keys, "translate", t)
            rot.append((t, math.degrees(phi - phi0)))
            sc.append((t, k, 1.0))
            tr.append((t, -at["x"], raise_ - at["y"] + lift))
        out[bone] = {"rotate": _keys(rot, CHANNELS["rotate"]), "scale": _keys(sc, CHANNELS["scale"]),
                     "translate": _keys(tr, CHANNELS["translate"])}
    return out


def _ground_lock(hip_keys):
    """hip translate 的 y 在地面以下的段落取反、其餘為 0。曲線控制點一起取反，所以腳的世界高度在整段都剛好不變。"""
    out = []
    for i, k in enumerate(hip_keys):
        key = {"time": k["time"]} if "time" in k else {}
        if k.get("y", 0) < 0:
            key["y"] = -k["y"]
        if i < len(hip_keys) - 1:
            below = min(k.get("y", 0), hip_keys[i + 1].get("y", 0)) < 0
            t1, _, t2, _, u1, v1, u2, v2 = k["curve"]
            key["curve"] = [t1, 0, t2, 0, u1, -v1 if below else 0, u2, -v2 if below else 0]
        out.append(key)
    return out


def _is_vertical(rotation_deg):
    return abs(math.sin(math.radians(rotation_deg))) > abs(math.cos(math.radians(rotation_deg)))


def build_animations(workdir, motion="happy"):
    """一律產生 idle；motion 另外指定要加上的動作（多個以逗號分隔）。每次都從頭重建 animations.json。
    角色做不了的動作（半身的 walk、shake）不產生，列在回傳的 not_applicable。"""
    wd = Path(workdir)
    names = parse_motions(motion)
    if not (wd / "rig.json").exists():
        raise NeedsInput(f"{wd} 尚未建立骨架，請先執行 c2s rig")
    rig = load_json(wd / "rig.json")
    tuning = load_json(wd / "tuning.json") if (wd / "tuning.json").exists() else {}
    overrides = load_json(wd / "parts.json").get("motion_overrides", {}) if (wd / "parts.json").exists() else {}
    anims = {m: _animation(rig, m, tuning, overrides) for m in names if applicable(rig, m)}
    save_json(wd / "animations.json", anims)
    (wd / "quality" / "quality_report.json").unlink(missing_ok=True)  # 動畫變了，舊的品質報告不再有效
    return {"status": "ok", "animations": {n: duration(a) for n, a in anims.items()},
            "not_applicable": [m for m in names if not applicable(rig, m)]}


def duration(animation):
    return max((k.get("time", 0) for tls in animation.get("bones", {}).values() for keys in tls.values() for k in keys), default=0)
