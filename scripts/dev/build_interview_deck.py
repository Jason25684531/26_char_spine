"""產生面試簡報 docs/v1.5.2/Interview-Presentation.pptx（與 PDF）。可重跑；缺圖時放佔位框並在結尾列出。

用法：python scripts/dev/build_interview_deck.py [--root <專案根目錄>] [--no-pdf]
開發工具，不進產品。需要 python-pptx（MIT）與 Pillow。
"""
from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

# ---------------------------------------------------------------- 圖片來源表（都相對於專案根目錄）
CHAR_DIR = "output/v1.5.2/characters/Interview"
SRC_DIR = "Ref_pic/面試作業"
CHARS = ["人", "人物 拷贝", "转场2", "预中奖"]  # 面試四張
HERO = "人"  # 各說明頁用來示範的角色


def char_img(char: str, rel: str) -> str:
    return f"{CHAR_DIR}/{char}/{rel}"


IMAGES = {
    **{f"source:{c}": f"{SRC_DIR}/{c}.png" for c in CHARS},
    **{f"exploded:{c}": char_img(c, "review/exploded.png") for c in CHARS},
    **{f"happy:{c}": char_img(c, "preview/happy_python_simulation_preview.gif") for c in CHARS},
    "grid": char_img(HERO, "grid_overlay.png"),
    "layer_preview": char_img(HERO, "layer_preview.png"),
    "fill_range": char_img(HERO, "review/fill_range.png"),
    "part_checker": char_img(HERO, "review/parts/guitar_checker.png"),
    "part_dark": char_img(HERO, "review/parts/guitar_dark.png"),
    "part_white": char_img(HERO, "review/parts/guitar_white.png"),
    "idle": char_img(HERO, "preview/idle_python_simulation_preview.gif"),
    "mesh_compare": char_img(HERO, "review/mesh_compare.png"),
    "app_mesh": "docs/acceptance/v1.5.2/ui/screenshots/mesh_settings_real_core_2000_with_lines.png",
    "app_main": "docs/acceptance/v1.5.2/ui/screenshots/mesh_settings_core_without_mesh.png",
}
MESH_STATUS = char_img(HERO, "review/mesh_status.json")
# 最終輪 Codex 雲端產圖的修復前後比較圖：<代號>_<部件>.png（三欄：原圖裁切｜上一版交付｜新版）
FIX_DIR = "docs/v1.5.2/img/visual/final_ig"
CODES = {"renwu_kaobei": "人物 拷贝", "zhuanchang2": "转场2", "yuzhongjiang": "预中奖", "ren": "人"}  # 長的代號先比對
PART_TEXT = {"hair_back": "後髮", "guitar": "吉他", "body": "身體", "head": "頭部", "arm_l": "左手臂", "arm_r": "右手臂", "skirt": "裙子"}
# 後髮、吉他最明顯；人 的 body、head 兩位審查者都判比交付版好，排在其他部件前面
FIX_FIRST = ("renwu_kaobei_hair_back", "renwu_kaobei_guitar", "ren_hair_back", "ren_guitar", "ren_body", "ren_head")
OUT_PPTX = "docs/v1.5.2/Interview-Presentation.pptx"
KEYFRAMES = (0.05, 0.35, 0.6)  # 動畫關鍵影格在 GIF 中的位置（0～1）

# ---------------------------------------------------------------- 樣式
NAVY = RGBColor(0x1F, 0x2A, 0x44)
ORANGE = RGBColor(0xE0, 0x7B, 0x0A)
TEAL = RGBColor(0x1F, 0x8A, 0x7E)
GREY = RGBColor(0x6B, 0x72, 0x80)
LIGHT = RGBColor(0xF3, 0xF4, 0xF6)
LINE = RGBColor(0xD1, 0xD5, 0xDB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT_LATIN, FONT_EA = "Segoe UI", "Microsoft JhengHei"
SW, SH = 13.333, 7.5  # 16:9，英吋

ROOT = Path(__file__).resolve().parents[2]
missing: list[str] = []


def style(run, size, bold=False, color=NAVY):
    f = run.font
    f.size, f.bold, f.name = Pt(size), bold, FONT_LATIN
    f.color.rgb = color
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", FONT_EA)


def fill_text(tf, lines, size, bold=False, color=NAVY, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, gap=4):
    """lines：字串，或 (字串, 字級, 粗體, 顏色) 的清單。"""
    if isinstance(lines, str):
        lines = [lines]
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.08)
    tf.margin_top = tf.margin_bottom = Inches(0.04)
    for i, ln in enumerate(lines):
        t, s, b, c = (ln, size, bold, color) if isinstance(ln, str) else ln
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(gap)
        style(p.add_run(), s, b, c)
        p.runs[0].text = t


def txt(slide, x, y, w, h, lines, size=14, **kw):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    fill_text(tb.text_frame, lines, size, **kw)
    return tb


def box(slide, x, y, w, h, lines, size=13, fill=LIGHT, color=NAVY, bold=False, border=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE,
        align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE):
    sp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        sp.adjustments[0] = min(0.5, 0.12 / min(w, h))  # 固定約 0.12 吋的圓角
    sp.fill.solid()
    sp.fill.fore_color.rgb = fill
    if border is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = border
        sp.line.width = Pt(1)
    sp.shadow.inherit = False
    fill_text(sp.text_frame, lines, size, bold=bold, color=color, align=align, anchor=anchor)
    return sp


def arrow(slide, a, b, a_site=3, b_site=1, color=GREY):
    """原生連接線：從 a 的連接點接到 b 的連接點（矩形：0 上、1 左、2 下、3 右），帶箭頭。"""
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 0, 0)
    c.begin_connect(a, a_site)
    c.end_connect(b, b_site)
    c.line.color.rgb = color
    c.line.width = Pt(1.5)
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle"}))
    return c


def load(key, frac=None):
    """回傳 (可給 add_picture 的來源, 寬, 高)；缺圖回傳 None。frac 給 GIF 抽影格用。"""
    path = ROOT / IMAGES[key]
    if not path.is_file():
        if IMAGES[key] not in missing:
            missing.append(IMAGES[key])
        return None
    with Image.open(path) as im:
        if frac is None:
            return str(path), im.width, im.height
        im.seek(min(im.n_frames - 1, int(frac * im.n_frames)))
        buf = io.BytesIO()
        im.convert("RGBA").save(buf, "PNG")
        buf.seek(0)
        return buf, im.width, im.height


def pic(slide, key, x, y, w, h, caption=None, frac=None, frame=False):
    """把圖等比例放進 (x, y, w, h) 的框並置中；caption 放在框下方。缺圖畫佔位框。"""
    got = load(key, frac)
    if got is None:
        sp = box(slide, x, y, w, h, [("缺圖", 12, True, GREY), (IMAGES[key], 9, False, GREY)], fill=WHITE, border=GREY)
        sp.line.dash_style = 4  # 虛線
    else:
        src, iw, ih = got
        r = min(w / iw, h / ih)
        pw, ph = iw * r, ih * r
        p = slide.shapes.add_picture(src, Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2), Inches(pw), Inches(ph))
        if frame:
            p.line.color.rgb = LINE
            p.line.width = Pt(0.75)
    if caption:
        txt(slide, x - 0.1, y + h + 0.03, w + 0.2, 0.3, caption, 10.5, color=GREY, align=PP_ALIGN.CENTER)


class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(SW), Inches(SH)
        self.titles: list[str] = []

    def slide(self, title, subtitle, notes):
        s = self.prs.slides.add_slide(self.prs.slide_layouts[6])  # 空白版面
        n = len(self.titles) + 1
        bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(0.52), Inches(0.09), Inches(0.78))
        bar.fill.solid()
        bar.fill.fore_color.rgb = ORANGE
        bar.line.fill.background()
        bar.shadow.inherit = False
        txt(s, 0.78, 0.42, 11.5, 0.55, title, 28, bold=True)
        txt(s, 0.78, 0.95, 11.5, 0.4, subtitle, 14, color=GREY)
        txt(s, 0.6, 7.02, 6, 0.3, "Character-to-Spine v1.5.2（PoC）", 9, color=GREY)
        txt(s, 11.7, 7.02, 1.03, 0.3, f"{n:02d}", 10, color=GREY, align=PP_ALIGN.RIGHT)
        s.notes_slide.notes_text_frame.text = notes
        self.titles.append(title)
        return s


def mesh_fact():
    """示範角色實際的 Mesh 面數；沒有檔案就不寫數字。"""
    p = ROOT / MESH_STATUS
    if not p.is_file():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    if not d.get("enabled") or "triangles" not in d:
        return None
    return f"{d['target']:,}", f"{d['triangles']:,}"


def fix_images():
    """存在的修復前後比較圖：[(IMAGES 鍵, 圖說)]，FIX_FIRST 優先，其餘依檔名；缺的直接略過（比較圖由交付線另外產生）。"""
    found = {p.stem: p for p in (ROOT / FIX_DIR).glob("*.png")} if (ROOT / FIX_DIR).is_dir() else {}
    out = []
    for stem in [s for s in FIX_FIRST if s in found] + sorted(set(found) - set(FIX_FIRST)):
        code = next((c for c in CODES if stem.startswith(c + "_")), None)
        if code is None:
            continue
        part = stem[len(code) + 1:]
        IMAGES[f"fix:{stem}"] = f"{FIX_DIR}/{stem}.png"
        out.append((f"fix:{stem}", f"{CODES[code]}　{PART_TEXT.get(part, part)}"))
    return out


def build() -> Deck:
    d = Deck()
    fixes = fix_images()

    # 1 ---------------------------------------------------------------
    s = d.slide("Project Overview", "一張 2D 角色圖，自動變成 Spine 動畫",
                "這是面試作業的延伸：題目給了四張角色圖，要做成 Spine 動畫。我沒有只把四張圖手工做完，而是把整個製作流程做成一個工具。"
                "接下來十分鐘，我會講我怎麼拆解這個問題、AI 跟程式怎麼分工，還有現在實際做到哪裡。")
    txt(s, 0.78, 1.75, 5.2, 2.6, [
        ("目標", 12, True, ORANGE),
        ("輸入一張角色圖，自動拆圖、補圖、綁骨架、做動畫，輸出 Spine 3.8.99 可播放的檔案。", 17, False, NAVY),
        ("", 6, False, NAVY),
        ("背景", 12, True, ORANGE),
        ("面試作業提供四張角色圖。我把製作過程整理成可重複使用的流程，而不是只交四份手工成果。", 15, False, NAVY),
    ], gap=6)
    box(s, 0.78, 5.35, 5.2, 0.95, [("定位：概念驗證（PoC）", 13, True, NAVY), ("重點是設計思路與 AI 整合，不是上市產品", 12, False, GREY)],
        align=PP_ALIGN.LEFT)
    for i, c in enumerate(CHARS):
        pic(s, f"source:{c}", 6.45 + (i % 2) * 3.2, 1.6 + (i // 2) * 2.68, 3.0, 2.3, caption=f"面試原圖：{c}")

    # 2 ---------------------------------------------------------------
    s = d.slide("Design Challenge", "手工做一個角色，痛在哪裡",
                "先講問題。一個角色要拆成十多個部件，每一個都要手工圈選、切層。"
                "更麻煩的是被擋住的地方，像吉他後面的身體，動起來會露出來，得憑空畫出來。最後綁骨架、調動畫又是反覆試。"
                "（部件數出處：四個角色的 parts.json。）")
    pic(s, f"source:{HERO}", 0.78, 1.7, 3.6, 4.9, caption="一張圖裡，手、吉他、頭髮、裙子互相遮擋")
    cards = [
        ("01", "人工拆圖", "一個角色十多個部件，逐一圈選、切成透明圖層；邊界差一點，動起來就穿幫。"),
        ("02", "遮擋補圖", "被前面部件擋住的地方，動畫時會露出來。原圖沒有的畫面，得憑空補。"),
        ("03", "動畫製作", "綁骨架、調曲線、反覆預覽。改一個小地方，常常要整個重來。"),
    ]
    for i, (no, head, body) in enumerate(cards):
        y = 1.7 + i * 1.68
        box(s, 4.95, y, 7.75, 1.48, "", fill=LIGHT)
        txt(s, 5.15, y + 0.3, 1.0, 0.8, no, 30, bold=True, color=ORANGE)
        txt(s, 6.2, y + 0.18, 6.3, 0.45, head, 18, bold=True)
        txt(s, 6.2, y + 0.66, 6.3, 0.75, body, 12, color=GREY)

    # 3 ---------------------------------------------------------------
    s = d.slide("Design Thinking", "AI 負責看懂，程式負責動手",
                "我的核心想法是分工。AI 擅長看懂畫面，所以讓它判斷有哪些部件、誰在前誰在後。"
                "但 AI 直接改像素不穩定，所以切圖、補圖、骨架都交給本機程式，同樣的輸入會得到同樣的結果。"
                "最後品質由人把關，補不好的地方會列成人工補畫清單，不會假裝沒問題。")
    a = box(s, 0.78, 1.75, 4.6, 3.4, [
        ("AI Agent", 20, True, WHITE), ("Claude Code／Codex", 12, False, WHITE), ("", 6, False, WHITE),
        ("看懂畫面", 16, True, WHITE),
        ("有哪些部件、大概位置", 13, False, WHITE), ("誰在前、誰在後", 13, False, WHITE), ("哪些是道具與特效", 13, False, WHITE),
    ], fill=ORANGE)
    b = box(s, 7.95, 1.75, 4.6, 3.4, [
        ("本機程式", 20, True, WHITE), ("Python＋本機模型", 12, False, WHITE), ("", 6, False, WHITE),
        ("處理像素", 16, True, WHITE),
        ("去背、拆圖、像素歸屬", 13, False, WHITE), ("補圖、骨架、動畫、檢查", 13, False, WHITE), ("同樣輸入，同樣結果", 13, False, WHITE),
    ], fill=NAVY)
    arrow(s, a, b)
    txt(s, 5.4, 2.85, 2.55, 0.5, "parts.json", 15, bold=True, color=NAVY, align=PP_ALIGN.CENTER)
    txt(s, 5.4, 3.55, 2.55, 0.5, "部件說明檔", 11, color=GREY, align=PP_ALIGN.CENTER)
    box(s, 0.78, 5.5, 11.77, 0.95, [
        ("人把關", 14, True, TEAL), ("美術品質靠目視審查；自動補不好的地方列入人工補畫清單。圖片送雲端前要先取得同意。", 13, False, NAVY),
    ], fill=WHITE, border=TEAL)

    # 4 ---------------------------------------------------------------
    s = d.slide("System Workflow", "從一張圖到 Viewer 播放的九個步驟",
                "這是整條流程。橘色是 AI 做判斷的地方，深藍是本機程式處理，綠色是輸出。"
                "下面四張是流程中實際產生的圖：原圖、拆開的部件、補圖範圍，還有動畫預覽。"
                "Mesh 是選用步驟，預設關閉。")
    steps = [("原圖", "PNG／JPG", TEAL), ("解析", "AI 判斷部件", ORANGE), ("拆圖", "透明分層", NAVY), ("補圖", "補被擋住的", NAVY),
             ("骨架", "部件掛骨頭", NAVY), ("動畫", "Idle／Happy", NAVY), ("Mesh", "選用", NAVY), ("Spine 3.8.99", "JSON＋Atlas", TEAL),
             ("Viewer", "播放檢查", TEAL)]
    bw, gap = 1.12, (SW - 1.2 - 9 * 1.12) / 8
    prev = None
    for i, (head, sub, col) in enumerate(steps):
        sp = box(s, 0.6 + i * (bw + gap), 1.75, bw, 0.95, [(head, 13 if len(head) < 6 else 11, True, WHITE), (sub, 9.5, False, WHITE)],
                 fill=col)
        if prev is not None:
            arrow(s, prev, sp)
        prev = sp
    for i, (lab, col) in enumerate([("AI 判斷", ORANGE), ("本機程式", NAVY), ("輸入與輸出", TEAL)]):
        box(s, 0.6 + i * 1.6, 2.9, 0.22, 0.22, "", fill=col, shape=MSO_SHAPE.RECTANGLE)
        txt(s, 0.85 + i * 1.6, 2.83, 1.3, 0.3, lab, 10.5, color=GREY)
    strip = [(f"source:{HERO}", "原圖", None), (f"exploded:{HERO}", "拆圖：部件分開排列", None), ("fill_range", "補圖範圍（紫色是補的）", None),
             (f"happy:{HERO}", "動畫預覽（模擬）", KEYFRAMES[1])]
    for i, (key, cap, frac) in enumerate(strip):
        pic(s, key, 0.6 + i * 3.1, 3.4, 2.85, 3.15, caption=cap, frac=frac)

    # 5 ---------------------------------------------------------------
    s = d.slide("AI Analysis", "讓 AI 看圖，寫出部件說明",
                "解析這一步，我給 AI 一張疊了座標格線的圖，讓它能用座標講出每個部件在哪裡。"
                "AI 只輸出一份文字的部件說明檔，不直接碰像素。這樣 AI 判斷錯了，改說明檔就好，後面流程不用動。"
                "同一張圖的解析結果會快取，不會重複呼叫。")
    pic(s, "grid", 0.78, 1.7, 3.5, 4.75, caption="給 AI 看的圖：原圖加座標格線")
    pic(s, "layer_preview", 4.75, 1.7, 7.95, 3.1, caption="解析結果檢視：最右邊是 AI 標出的各部件範圍")
    for i, (head, body) in enumerate([("部件清單", "頭、頭髮、身體、手、腳、道具"), ("前後順序", "誰蓋住誰"), ("道具與特效", "吉他、花瓣另外處理")]):
        box(s, 4.75 + i * 2.7, 5.35, 2.55, 1.1, [(head, 14, True, NAVY), (body, 11, False, GREY)], fill=LIGHT)

    # 6 ---------------------------------------------------------------
    s = d.slide("Layer Separation", "依語意拆圖，每個像素只歸一個部件",
                "拆圖不是照多邊形硬切。我發現補圖出錯追到底，多半是某個像素歸錯了部件，所以改成每個看得見的像素只歸一個部件。"
                "右邊是同一個部件放在三種背景上檢查，邊緣有沒有殘留別的顏色一眼就看得出來。"
                "老實說，目前單獨看每個部件，美術品質還沒有全部通過目視。")
    pic(s, f"exploded:{HERO}", 0.78, 1.7, 4.2, 4.85, caption="部件分開排列圖（框出各部件範圍）")
    for i, (key, cap) in enumerate([("part_checker", "透明格"), ("part_dark", "深色底"), ("part_white", "白底")]):
        pic(s, key, 5.4 + i * 2.45, 1.7, 2.3, 2.5, caption=cap, frame=True)
    txt(s, 5.4, 4.55, 7.2, 0.35, "同一個部件，三種背景檢查邊緣", 12, color=GREY)
    for i, (head, body) in enumerate([("語意拆圖", "照「這是什麼部件」來切"), ("像素歸屬", "一個像素只歸一個部件")]):
        box(s, 5.4 + i * 3.7, 5.1, 3.5, 1.4, [(head, 15, True, NAVY), (body, 12, False, GREY)], fill=LIGHT)

    # 7 ---------------------------------------------------------------
    s = d.slide("Occlusion Reconstruction", "被擋住的地方：本機補法，加上 Codex 雲端產圖",
                "補圖有好幾種來源，每一塊缺口各自比較，要比補之前好才採用。原圖看得見的像素不動。"
                "12/02 那一輪我加了 Codex ImageGen：只把單一部件、被遮範圍塗成洋紅的圖送去產圖，回來後在本機對位融合，"
                "看得見的原圖像素一律保留，再過純度關卡，最後由兩位獨立審查者目視。"
                "左邊是修復前後：補上了被遮住的後髮，但仍有接縫需要人工修整；複雜遮擋重建與部件整合仍有優化空間。"
                "兩位審查者都判定比上一版交付好，但單獨看仍待優化，所以這些部件仍在人工補畫清單上。"
                "12/03 晚上，我把純度檢查的誤判修掉：深色後髮補在深色彩繪後方時改看部件自己的材質，誤判降到 0。"
                "在測試複本上，人物 拷贝 的後髮用新的 Codex 產圖通過發布關卡並換上，只有那一張圖層改變；沿頭部輪廓還有一條接縫待優化。")
    left = fixes[:2]
    if left:  # 每張比較圖：三欄（原圖裁切｜上一版交付｜新版），上排透明格、下排深灰底
        h = 4.85 / len(left) - 0.35
        for i, (key, cap) in enumerate(left):
            pic(s, key, 0.78, 1.7 + i * (h + 0.35), 5.2, h, caption=f"{cap}：原圖裁切｜上一版交付｜新版")
    else:
        pic(s, "fill_range", 0.78, 1.7, 5.0, 4.85, caption="補圖範圍示意：綠＝原圖保留　紫＝補圖")
    txt(s, 6.3, 1.7, 6.3, 0.35, "補圖來源，依序嘗試", 13, bold=True)
    ladder = ["邊緣延伸", "See-through 候選", "左右鏡射", "本機補圖模型", "Codex 產圖", "人工補畫"]
    prev = None
    for i, name in enumerate(ladder):
        last = i == len(ladder) - 1
        sp = box(s, 6.3 + (i % 3) * 2.15, 2.15 + (i // 3) * 0.95, 1.9, 0.65, name, 12, fill=TEAL if last else LIGHT,
                 color=WHITE if last else NAVY, bold=last)
        if prev is not None and i != 3:
            arrow(s, prev, sp)
        prev = sp
    for i, (head, body) in enumerate([
        ("Codex ImageGen 的角色（需同意）", "只送單一部件的洋紅標記圖去產圖；本機對位融合，看得見的原圖像素一律保留"),
        ("之後的把關", "純度關卡擋下混進別的部件的像素，再由兩位獨立審查者目視"),
        ("12/03 晚：Codex 產圖換得上去", "純度誤判修正後，後髮新候選通過發布關卡（測試複本）；接縫待優化"),
    ]):
        box(s, 6.3, 4.1 + i * 0.85, 6.35, 0.78, [(head, 13, True, NAVY), (body, 10.5, False, GREY)], fill=WHITE, border=LINE,
            align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE)

    # 8 ---------------------------------------------------------------
    s = d.slide("Rig & Animation", "部件掛上骨頭，套用動作模板",
                "每個部件掛到一根骨頭上，程式決定旋轉中心和前後順序。動作是照參考影片的節奏做成模板，再依角色原本的姿勢調整。"
                "美術可以調四個參數，不用碰曲線。"
                "這幾張是 Python 模擬的動畫預覽，不是 Spine 的算圖。")
    for i, frac in enumerate((0.0, 0.2, 0.4, 0.6, 0.8)):
        pic(s, f"happy:{HERO}", 0.78 + i * 2.4, 1.65, 2.2, 2.95, frac=frac)
    txt(s, 0.78, 4.63, 11.9, 0.3, "Happy 動畫預覽（模擬）的五個影格", 10.5, color=GREY, align=PP_ALIGN.CENTER)
    txt(s, 0.78, 5.15, 3.0, 0.35, "內建動作", 13, bold=True)
    for i, name in enumerate(["Idle", "Happy", "Walk", "Shake"]):
        box(s, 0.78 + i * 1.3, 5.6, 1.15, 0.6, name, 13, fill=NAVY if i < 2 else LIGHT, color=WHITE if i < 2 else NAVY, bold=True)
    txt(s, 0.78, 6.25, 5.2, 0.3, "Idle、Happy 為基本；Walk、Shake 可加選", 10.5, color=GREY)
    txt(s, 6.7, 5.15, 4.0, 0.35, "美術可調的四個參數", 13, bold=True)
    for i, name in enumerate(["動作幅度", "頭髮擺動", "身體彈性", "播放速度"]):
        box(s, 6.7 + i * 1.5, 5.6, 1.35, 0.6, name, 12.5, fill=WHITE, border=ORANGE)

    # 9 ---------------------------------------------------------------
    fact = mesh_fact()
    s = d.slide("Mesh", "選用的網格變形：100～3,000 面",
                "Mesh 是這一版新增的選用功能，把部件切成三角網格，讓 Spine 可以做柔軟的變形。"
                "面數可以設 100 到 3,000，細節多的地方會自動密一點。3,000 是上限，不是每個角色都到得了，到不了會顯示實際面數。"
                + ("（本例面數出處：示範角色 review 資料夾的 mesh_status.json。）" if fact else ""))
    pic(s, "mesh_compare", 0.78, 1.7, 6.0, 4.4, caption="同一個角色：沒有 Mesh／加上 Mesh 的網格線")
    rows = [("目標面數", "全角色 100～3,000 個三角面"), ("分布方式", "自適應（細節處較密）或均勻"), ("預設", "關閉；關閉時輸出不變"),
            ("上限說明", "3,000 是上限，到不了時顯示實際面數")]
    if fact:
        rows.append(("本例", f"目標 {fact[0]} 面，實際 {fact[1]} 面"))
    tbl = s.shapes.add_table(len(rows), 2, Inches(7.2), Inches(1.7), Inches(5.45), Inches(0.42 * len(rows))).table
    tbl.columns[0].width, tbl.columns[1].width = Inches(1.3), Inches(4.15)
    tbl.first_row = False
    for r, (k, v) in enumerate(rows):
        for c, (t, bold) in enumerate(((k, True), (v, False))):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = LIGHT if r % 2 == 0 else WHITE
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            fill_text(cell.text_frame, t, 12, bold=bold, gap=0)
    pic(s, "app_mesh", 7.2, 1.95 + 0.42 * len(rows), 5.45, 6.45 - (1.95 + 0.42 * len(rows)), caption="Windows APP 的 Mesh 設定畫面", frame=True)

    # 10 --------------------------------------------------------------
    s = d.slide("Product Experience", "美術用 APP，也可以用一句話操作",
                "同一套核心有兩種用法。美術可以用 Windows APP，用按鈕和滑桿調動畫；也可以在 Claude Code 或 Codex 裡用一句話操作。"
                "兩邊背後跑的是同一個指令，所以結果一致。"
                "我特別處理了一件事：說「調一下參數」時只更新參數，不會把整個角色重新生成。")
    pic(s, "app_main", 0.78, 1.7, 7.0, 4.75, caption="Windows APP 實際畫面", frame=True)
    txt(s, 8.2, 1.7, 4.5, 0.35, "用自然語言操作（Skill）", 13, bold=True)
    box(s, 8.2, 2.15, 4.4, 0.75, "「頭髮擺動大一點。」", 14, fill=LIGHT, align=PP_ALIGN.LEFT)
    say = s.shapes[-1]
    ask = box(s, 8.2, 3.15, 4.4, 0.75, [("Skill 選對應的固定指令", 12, False, WHITE), ("c2s update", 14, True, WHITE)], fill=ORANGE)
    res = box(s, 8.2, 4.25, 4.4, 0.75, [("只更新參數，不重新生成", 13, True, WHITE)], fill=NAVY)
    arrow(s, say, ask, 2, 0)
    arrow(s, ask, res, 2, 0)
    for i, (head, body) in enumerate([("Windows APP", "按鈕與滑桿"), ("Skill", "Claude Code／Codex")]):
        box(s, 8.2 + i * 2.25, 5.35, 2.15, 1.1, [(head, 14, True, NAVY), (body, 11, False, GREY)], fill=WHITE, border=LINE)

    # 11 --------------------------------------------------------------
    s = d.slide("Version Evolution", "每一版，都是被一個具體問題推著走",
                "這是最近四版的演進。1.4.1 補強檢查與補圖來源，1.5.0 改成 Spine 3.8.99 並接上官方 Viewer，1.5.1 做了桌面 APP 和增量更新，1.5.2 是這次的概念驗證版。"
                "只改速度從 107.7 秒降到 1.05 秒，是 1.5.1 在同一台電腦的實測。"
                "（出處：CHANGELOG.md 各版段落、docs/v1.5.2/Architecture.md 第六節。）")
    line = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(0.9), Inches(2.45), Inches(12.45), Inches(2.45))
    line.line.color.rgb = LINE
    line.line.width = Pt(2.5)
    vers = [
        ("v1.4.1", "品質補強", ["部件交界的細縫檢查", "補圖來源鏈＋本機補圖模型", "每段動畫各自的驗收結論"]),
        ("v1.5.0", "接上 Spine 3.8.99", ["輸出 Spine 3.8.99 JSON＋Atlas", "官方 Viewer 即時預覽與同步", "環境檢查指令"]),
        ("v1.5.1", "給美術用", ["Windows 桌面 APP", "只改速度：107.7 → 1.05 秒", "只修一個部件", "共用專案鎖"]),
        ("v1.5.2", "PoC RC（發布候選）", ["區域級混合重建", "Mesh 100～3,000 面", "輕量 Skill、固定指令", "既有成果不被誤覆寫"]),
    ]
    for i, (ver, theme, items) in enumerate(vers):
        x = 0.78 + i * 3.0
        last = i == len(vers) - 1
        dot = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + 0.05), Inches(2.32), Inches(0.26), Inches(0.26))
        dot.fill.solid()
        dot.fill.fore_color.rgb = ORANGE if last else NAVY
        dot.line.fill.background()
        txt(s, x - 0.05, 1.7, 2.8, 0.5, ver, 22, bold=True, color=ORANGE if last else NAVY)
        box(s, x, 2.85, 2.75, 2.7, [(theme, 15, True, NAVY), ("", 4, False, NAVY)] + [("・" + t, 12, False, NAVY) for t in items],
            fill=LIGHT, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP)

    # 12～13 -----------------------------------------------------------
    for page, pair in enumerate((CHARS[:2], CHARS[2:]), 1):
        s = d.slide(f"Visual Showcase {page}/2", "面試四張的實際成果：原圖、部件分開排列圖、動畫關鍵影格",
                    "這是面試四張圖的實際成果，每一列是一個角色：左邊原圖，中間是拆開的部件分開排列、框出各部件範圍，右邊是 Happy 動畫的三個影格。"
                    "右邊的影格是 Python 模擬的預覽，不是 Spine 算圖。"
                    "部件單獨看還有需要人工補畫的地方，我沒有修飾，直接放目前的輸出。")
        for col, (head, x, w) in enumerate([("原圖", 0.78, 2.5), ("部件分開排列圖", 3.5, 2.5), ("Happy 動畫預覽（模擬）關鍵影格", 6.25, 6.4)]):
            txt(s, x, 1.5, w, 0.3, head, 11, bold=True, color=GREY, align=PP_ALIGN.CENTER)
        for row, c in enumerate(pair):
            y = 1.9 + row * 2.55
            pic(s, f"source:{c}", 0.78, y, 2.5, 2.4)
            pic(s, f"exploded:{c}", 3.5, y, 2.5, 2.4)
            for k, frac in enumerate(KEYFRAMES):
                pic(s, f"happy:{c}", 6.25 + k * 2.15, y, 2.0, 2.4, frac=frac)
            if row:
                sep = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(0.78), Inches(y - 0.08), Inches(12.65), Inches(y - 0.08))
                sep.line.color.rgb = LINE
                sep.line.width = Pt(0.75)

    # 修復前後（最終輪）：沒有比較圖就不放這一頁 -------------------------
    shown = (fixes[2:] or fixes)[:4]
    if shown:
        s = d.slide("Visual Showcase：修復前後", "12/02 輪 Codex 雲端產圖混合補圖：原圖裁切｜上一版交付｜新版",
                    "這一頁是 12/02 那一輪的修復前後。每張圖三欄：左邊是原圖裁切，中間是上一版交付的部件，右邊是換上的新版；上排透明格、下排深灰底。"
                    "補上了被遮住的後髮，但仍有接縫需要人工修整；複雜遮擋重建與部件整合仍有優化空間。"
                    "兩位獨立審查者判定新版比上一版交付好，但單獨看仍待優化，所以我照實列為還要人工補畫。")
        cols = 2 if len(shown) > 1 else 1
        w, h = (11.77 - 0.3 * (cols - 1)) / cols, (2.1 if len(shown) > 2 else 4.6)
        for i, (key, cap) in enumerate(shown):
            pic(s, key, 0.78 + (i % cols) * (w + 0.3), 1.55 + (i // cols) * (h + 0.4), w, h, caption=cap)
        txt(s, 0.78, 6.6, 11.77, 0.35, "兩位獨立審查者：比上一版交付好，單獨看仍待優化（FAIL）；仍有接縫需人工修整。", 11.5, bold=True, color=ORANGE,
            align=PP_ALIGN.CENTER)

    # 14 --------------------------------------------------------------
    s = d.slide("Deliverables", "這次交付了什麼",
                "交付的內容分三類：每個角色的 Spine 檔案和分層、可以操作的工具、還有說明文件。"
                "要先說清楚兩件沒有包含的事：輸出是 Spine 3.8.99 的 JSON，不是原生的 .spine 專案檔；軟體授權系統這一版沒有做。")
    rows = [("類別", "內容"),
            ("Spine 檔案", "Spine 3.8.99 JSON＋Atlas＋貼圖，可在官方 Skeleton Viewer 播放"),
            ("分層與預覽", "每個部件的透明 PNG、動畫預覽 GIF（模擬）、總覽圖"),
            ("檢查結果", "驗收摘要與人工補畫清單"),
            ("工具", "Windows APP、可攜版、Claude Code／Codex 用的 Skill"),
            ("文件", "系統架構說明、使用手冊")]
    tbl = s.shapes.add_table(len(rows), 2, Inches(0.78), Inches(1.75), Inches(11.77), Inches(0.58 * len(rows))).table
    tbl.columns[0].width, tbl.columns[1].width = Inches(2.4), Inches(9.37)
    for r, (k, v) in enumerate(rows):
        for c, t in enumerate((k, v)):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if r == 0 else (LIGHT if r % 2 else WHITE)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            fill_text(cell.text_frame, t, 13, bold=(r == 0 or c == 0), color=WHITE if r == 0 else NAVY, gap=0)
    box(s, 0.78, 5.55, 11.77, 0.95, [
        ("這一版沒有包含", 13, True, ORANGE), ("原生 .spine 專案檔（輸出是 JSON＋Atlas＋貼圖）；軟體授權系統。", 13, False, NAVY),
    ], fill=WHITE, border=ORANGE, align=PP_ALIGN.LEFT)

    # 15 --------------------------------------------------------------
    s = d.slide("Future Optimization", "下一步優化方向",
                "最後是我認為接下來最值得做的事。最優先的是複雜遮擋區的重建品質，現在這些地方還需要美術人工補畫，每個部件單獨看也還沒全部通過目視。"
                "再來是讓它適用更多不同造型的角色，還有減少重複運算讓調整更快。"
                "謝謝，歡迎提問。")
    nexts = [
        ("提升複雜遮擋區的重建品質", "目前仍需人工補畫；讓每個獨立部件單獨看也站得住"),
        ("強化不同造型的通用性", "用更多沒見過的角色來驗證與調整"),
        ("減少重複運算", "改一個小地方，只重做受影響的部分"),
        ("補上原生 .spine 專案輸出", "目前輸出是 Spine 3.8.99 JSON＋Atlas＋貼圖"),
        ("讓走路動作更自然", "落地與重心的細節再打磨"),
        ("產品化需要的部分", "軟體授權系統等，這一版還沒有做"),
    ]
    for i, (head, body) in enumerate(nexts):
        x, y = 0.78 + (i % 2) * 6.0, 1.75 + (i // 2) * 1.6
        box(s, x, y, 5.77, 1.4, "", fill=LIGHT)
        txt(s, x + 0.2, y + 0.33, 0.9, 0.7, f"{i + 1:02d}", 24, bold=True, color=ORANGE)
        txt(s, x + 1.1, y + 0.22, 4.5, 0.45, head, 16, bold=True)
        txt(s, x + 1.1, y + 0.72, 4.5, 0.6, body, 12, color=GREY)
    return d


def self_check(d: Deck):
    """簡報的基本規格：頁數、每頁有標題與講稿、文字層沒有開發機路徑。"""
    assert 12 <= len(d.titles) <= 16, len(d.titles)
    for i, s in enumerate(d.prs.slides, 1):
        words = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame]
        words += [c.text for sh in s.shapes if sh.has_table for c in sh.table.iter_cells()]
        words.append(s.notes_slide.notes_text_frame.text)
        assert s.notes_slide.notes_text_frame.text.strip(), f"第 {i} 頁沒有講者備註"
        for w in words:
            assert ":\\" not in w and ":/" not in w and "Users" not in w, f"第 {i} 頁文字含路徑：{w[:60]}"


def to_pdf(pptx: Path) -> str:
    """先用 PowerPoint（不開視窗），沒有再用 LibreOffice。回傳用了哪一個；都沒有回傳空字串。"""
    pdf = pptx.with_suffix(".pdf")
    pdf.unlink(missing_ok=True)
    # WithWindow=0 不顯示視窗；使用者自己開著簡報時不關掉他的 PowerPoint。
    ps = ("$ErrorActionPreference='Stop';$a=New-Object -ComObject PowerPoint.Application;"
          f"$p=$a.Presentations.Open('{pptx}',-1,0,0);$p.SaveAs('{pdf}',32);$p.Close();"
          "if($a.Presentations.Count -eq 0){$a.Quit()}")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], check=True, capture_output=True, timeout=300)
        if pdf.is_file():
            return "PowerPoint"
    except (OSError, subprocess.SubprocessError):
        pass
    soffice = shutil.which("soffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(pdf.parent), str(pptx)], check=False, timeout=300)
        if pdf.is_file():
            return "LibreOffice"
    return ""


def main() -> int:
    global ROOT
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT, help="專案根目錄（素材與輸出都在這裡），預設是本腳本所在的專案")
    ap.add_argument("--no-pdf", action="store_true")
    args = ap.parse_args()
    ROOT = args.root.resolve()
    d = build()
    self_check(d)
    out = ROOT / OUT_PPTX
    out.parent.mkdir(parents=True, exist_ok=True)
    d.prs.save(out)
    print(f"PPTX：{OUT_PPTX}（{len(d.titles)} 頁）")
    for i, t in enumerate(d.titles, 1):
        print(f"  {i:02d} {t}")
    if not args.no_pdf:
        how = to_pdf(out)
        print(f"PDF：{'由 ' + how + ' 轉出' if how else '沒有轉出（找不到 PowerPoint 與 LibreOffice）'}")
    print(f"缺圖 {len(missing)} 張" + ("：" if missing else ""))
    for m in missing:
        print("  " + m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
