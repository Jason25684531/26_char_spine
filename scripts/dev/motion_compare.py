"""成品動畫對參考影片的量測比對（docs/motion/reference_ranges.json）。

python scripts/dev/motion_compare.py <工作目錄>...  --out docs/acceptance/v1.4.0/motion_vs_reference.md [--videos Ref_pic/ref_video --sbs <資料夾>]

每個動畫量：循環週期、身體上下與左右幅度、跳起與下蹲、頭部傾斜、頭髮是否比頭擺得大而且晚、道具是否鎖在身上、
雙腳是否交替、流暢度。結果是 達標／未達／不適用。臉部表情、布料變形、肢體關節不在量測範圍，列在報告的「未涵蓋的差距」。
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np

from character_to_spine import load_json
from character_to_spine.animation_builder import duration
from character_to_spine.preview import world_matrices

FPS = 30
RANGES = Path(__file__).resolve().parents[2] / "docs" / "motion" / "reference_ranges.json"
PASS, FAIL, NA = "達標", "未達", "不適用"
# 跳格：某一格偏離前後兩格的中點超過 SPIKE_MIN（角色高度的比例），而且前後兩格是往反方向偏（跳出去又跳回來）。
# 只看偏離量不行：參考影片的起跳 6 格升 11.5%，快動作本身就有很大的加速度，但加速度的方向是連續的，不會一格一格反轉
SPIKE_MIN = 0.01
LOOP_GAP_MAX = 0.005  # 與 validator.LOOP_JUMP_MAX 相同（0.5%）
TOLERANCE = 0.02  # 與基準比較時的相對容差：30 fps 取樣不一定剛好取到極值那一格


def _angle(m):
    return math.degrees(math.atan2(m[1, 0], m[0, 0]))


def sample(skel, anim):
    """每 1/FPS 秒取樣：{骨頭: (N, 3) 的世界 x、y、角度}，角度已展開成連續值。"""
    n = max(2, round(duration(skel["animations"][anim]) * FPS) + 1)
    out = {b["name"]: np.zeros((n, 3)) for b in skel["bones"]}
    for i in range(n):
        for name, m in world_matrices(skel, anim, i / FPS).items():
            out[name][i] = (m[0, 2], m[1, 2], _angle(m))
    for track in out.values():
        track[:, 2] = np.degrees(np.unwrap(np.radians(track[:, 2])))
    return out


def period(signal):
    """訊號重複一次的時間（秒）：自相關的第一個主峰。訊號幾乎不動時回傳 None。"""
    x = signal - signal.mean()
    if np.abs(x).max() < 1e-6:
        return None
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    ac /= ac[0]
    peaks = [i for i in range(2, len(ac) - 1) if ac[i] > ac[i - 1] and ac[i] >= ac[i + 1] and ac[i] > 0.3]
    return peaks[0] / FPS if peaks else None


def lag(follower, leader):
    """follower 比 leader 晚幾秒（互相關的峰值，正值＝較晚）。任一訊號不動時回傳 None。"""
    a, b = follower - follower.mean(), leader - leader.mean()
    if np.abs(a).max() < 1e-6 or np.abs(b).max() < 1e-6:
        return None
    shifts = range(-(FPS // 2), FPS // 2 + 1)
    score = [float((np.roll(a, -s) * b).sum()) for s in shifts]
    return shifts[int(np.argmax(score))] / FPS


def measure(skel, anim, roles, height):
    """roles：{骨頭: role}（rig.json）。回傳量測值；缺少對應部位的項目不出現在結果裡。"""
    tracks = sample(skel, anim)
    of = lambda role: [b for b, r in roles.items() if r == role and b in tracks]
    hip = tracks["hip"]
    out = {"bob": float(np.ptp(hip[:, 1]) / height), "sway": float(np.ptp(hip[:, 0]) / height),
           "jump": float(max(0.0, hip[:, 1].max() - hip[0, 1]) / height),
           "crouch": float(max(0.0, hip[0, 1] - hip[:, 1].min()) / height)}
    head = tracks.get("head")
    if head is not None:
        out["head_tilt"] = float(np.ptp(head[:, 2]))
    hair = of("hair")
    if hair and head is not None:
        h = tracks[hair[0]]
        out["hair_swing"] = float(np.ptp(h[:, 2]))
        out["hair_lag"] = lag(h[:, 2], head[:, 2])  # 畫面上頭髮的角度比頭的角度晚多少（與參考影片的量法相同）
    props = of("prop")
    if props and "body" in tracks:
        out["prop_turn"] = max(float(np.ptp(tracks[p][:, 2] - tracks["body"][:, 2])) for p in props)
    legs = of("leg")
    out["has_legs"] = len(legs) >= 2
    if out["has_legs"]:
        ra, rb = (tracks[leg][:, 2] for leg in legs[:2])
        out["feet_corr"] = float(np.corrcoef(ra, rb)[0, 1]) if np.ptp(ra) > 1 and np.ptp(rb) > 1 else None
    # 週期：身體上下每走一步就沉一次，所以先用左右擺或頭的角度找「左右各一次」的週期，找不到才用上下
    for signal in (hip[:, 0], head[:, 2] if head is not None else hip[:, 1], hip[:, 1]):
        out["period"] = period(signal)
        if out["period"]:
            break
    else:  # 整段動畫裡找不到更短的重複：這段循環本身就是一個週期
        out["period"] = duration(skel["animations"][anim])
    # 流暢度：相鄰兩格的位移不應該突然比前後大很多；最後一格要接回第一格
    out["skip_at"], out["loop_gap"] = [], 0.0  # 跳格：(動畫內的秒數, 骨頭)
    for bone, t in tracks.items():
        bend = (t[2:, :2] - 2 * t[1:-1, :2] + t[:-2, :2]) / height  # 每一格偏離前後中點的兩倍
        size = np.linalg.norm(bend, axis=1)
        flips = ((bend[1:-1] * bend[:-2]).sum(1) < 0) & ((bend[1:-1] * bend[2:]).sum(1) < 0)
        # bend[i] 是第 i+1 格；flips[j] 對應 bend[j+1]，也就是第 j+2 格
        out["skip_at"] += [(round((j + 2) / FPS, 4), bone) for j in np.flatnonzero(flips & (size[1:-1] > 2 * SPIKE_MIN))]
        out["loop_gap"] = max(out["loop_gap"], float(np.linalg.norm(t[-1, :2] - t[0, :2]) / height))
    out["skips"] = len(out["skip_at"])
    return out


def _range_row(key, spec, value):
    unit = "秒" if key == "period" else "°" if key == "head_tilt" else ""
    fmt = (lambda x: f"{x:.2f} {unit}" if unit == "秒" else f"{x:.1f}{unit}") if unit else (lambda x: f"{x:.1%}")
    lo, hi = spec.get("range", (spec.get("min"), None))
    want = f"{fmt(lo)}～{fmt(hi)}" if hi is not None else f"≥ {fmt(lo)}"
    ok = value is not None and value >= lo * (1 - TOLERANCE) and (hi is None or value <= hi * (1 + TOLERANCE))
    return spec["label"], "量不到" if value is None else fmt(value), want, PASS if ok else FAIL


def judge(motion, m, ranges):
    """回傳 [(項目名稱, 成品數值的文字, 基準的文字, 達標／未達／不適用)]。"""
    rows = []
    for key, spec in ranges[motion]["checks"].items():
        label = spec["label"]
        if spec.get("needs") == "legs" and not m["has_legs"]:
            rows.append((label, "—", "—", NA))
        elif key == "hair_follows":
            if "hair_swing" not in m:
                rows.append((label, "沒有頭髮部件", "—", NA))
            else:
                late = m["hair_lag"] or 0.0
                ok = m["hair_swing"] > m.get("head_tilt", 0) and late > 0
                rows.append((label, f"頭髮 {m['hair_swing']:.1f}°、頭 {m.get('head_tilt', 0):.1f}°、晚 {late:.2f} 秒",
                             "頭髮較大且較晚", PASS if ok else FAIL))
        elif key == "prop_locked":
            if "prop_turn" not in m:
                rows.append((label, "沒有道具", "—", NA))
            else:
                rows.append((label, f"{m['prop_turn']:.1f}°", f"≤ {spec['max']}°", PASS if m["prop_turn"] <= spec["max"] * (1 + TOLERANCE) else FAIL))
        elif key == "feet_alternate":
            c = m.get("feet_corr")
            rows.append((label, "腳沒有擺動" if c is None else f"兩腳相關係數 {c:.2f}", "< -0.5", PASS if c is not None and c < -0.5 else FAIL))
        elif key == "smooth":
            ok = m["skips"] == 0 and m["loop_gap"] <= LOOP_GAP_MAX
            at = {}
            for t, bone in m["skip_at"]:
                at.setdefault(t, []).append(bone)
            where = "（" + "；".join(f"{t:.2f} 秒 {'、'.join(b)}" for t, b in sorted(at.items())) + "）" if at else ""
            rows.append((label, f"跳格 {m['skips']} 次{where}、首尾差 {m['loop_gap']:.2%}",
                         f"0 次、≤ {LOOP_GAP_MAX:.1%}", PASS if ok else FAIL))
        else:
            rows.append(_range_row(key, spec, m.get(key)))
    return rows


def _video_frames(path, first, last):
    """OpenCV 在 Windows 打不開中文檔名：先複製成 ASCII 檔名的暫存檔。"""
    import shutil
    import tempfile

    import cv2
    with tempfile.TemporaryDirectory() as tmp:
        ascii_path = Path(tmp) / "ref.mp4"
        shutil.copyfile(path, ascii_path)
        cap = cv2.VideoCapture(str(ascii_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
        frames = []
        for _ in range(last - first + 1):
            ok, frame = cap.read()
            if not ok:
                break
            frames.append(frame)
        cap.release()
    return frames, fps


def side_by_side(wd, motion, ranges, videos, out_dir, index):
    """參考影片的對照段落與成品預覽並排成一支 mp4（各自循環、時間對齊）。找不到影片或預覽時回傳 None。"""
    import cv2
    from PIL import Image
    ref = ranges[motion]["reference"]
    video, gif = Path(videos) / ref["video"], wd / "preview" / f"{motion}_python_simulation_preview.gif"
    if not video.exists() or not gif.exists():
        return None
    ref_frames, fps = _video_frames(video, *ref["frames"])
    g = Image.open(gif)
    ours = []
    for i in range(g.n_frames):
        g.seek(i)
        ours.append(np.array(g.convert("RGB"))[..., ::-1])
    if not ref_frames or not ours:
        return None
    height = 480
    fit = lambda im: cv2.resize(im, (round(im.shape[1] * height / im.shape[0]) // 2 * 2, height))
    gif_fps = 1000 / g.info.get("duration", 50)
    seconds = max(len(ref_frames) / fps, len(ours) / gif_fps)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{index:02d}_{motion}_vs_reference.mp4"  # 檔名只用 ASCII：OpenCV 在 Windows 寫不出中文檔名
    width = fit(ref_frames[0]).shape[1] + fit(ours[0]).shape[1]
    writer = cv2.VideoWriter(str(out_dir / name), cv2.VideoWriter_fourcc(*"mp4v"), 30, (width, height))
    for i in range(round(seconds * 30)):
        t = i / 30
        writer.write(np.ascontiguousarray(np.hstack([fit(ref_frames[int(t * fps) % len(ref_frames)]),
                                                     fit(ours[int(t * gif_fps) % len(ours)])])))
    writer.release()
    return out_dir / name


def compare(wd, ranges):
    """{動畫: (量測, 判定列)}。"""
    skel, rig = load_json(wd / "spine" / "character.json"), load_json(wd / "rig.json")
    out = {}
    for motion in skel["animations"]:
        if motion in ranges:
            m = measure(skel, motion, rig["roles"], rig["height"])
            out[motion] = (m, judge(motion, m, ranges))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--videos")
    ap.add_argument("--sbs", help="並排對照影片的輸出資料夾")
    a = ap.parse_args()
    ranges = load_json(RANGES)
    head = ["# 成品動畫對參考影片的比對", "",
            "基準：`docs/motion/reference_ranges.json`（來自 `docs/motion/reference_analysis.md` 的逐格量測）。"
            "成品數值由 Spine JSON 以 30 fps 取樣算出。預覽是 Python 模擬，不是 Spine 算圖。", ""]
    body, total = [], {PASS: 0, FAIL: 0, NA: 0}
    for index, wd in enumerate(map(Path, a.workdirs), 1):
        for motion, (_, rows) in compare(wd, ranges).items():
            ref = ranges[motion]["reference"]
            body += [f"## {wd.name}｜{motion}", "", f"對照：`{ref['video']}` 第 {ref['frames'][0]}～{ref['frames'][1]} 格（{ref['note']}）", ""]
            if a.videos and a.sbs:
                clip = side_by_side(wd, motion, ranges, a.videos, Path(a.sbs), index)
                body += [f"並排對照影片：`{clip.as_posix()}`" if clip else "並排對照影片：未產生（找不到影片或預覽）", ""]
            body += ["| 項目 | 成品 | 基準 | 結果 |", "|---|---|---|---|"]
            for label, got, want, verdict in rows:
                total[verdict] += 1
                body.append(f"| {label} | {got} | {want} | {verdict} |")
            body.append("")
    tail = ["## 未涵蓋的差距（本輪不做，不計入達標）", ""] + [f"- {x}" for x in ranges["not_covered"]] + [""]
    summary = [f"合計：達標 {total[PASS]}、未達 {total[FAIL]}、不適用 {total[NA]}。", ""]
    Path(a.out).write_text("\n".join(head + summary + body + tail), encoding="utf-8")
    print(f"達標 {total[PASS]}、未達 {total[FAIL]}、不適用 {total[NA]} → {a.out}")


if __name__ == "__main__":
    sys.exit(main())
