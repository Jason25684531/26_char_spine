"""docs/ 的架構說明與使用手冊用的流程圖：SVG → PNG（Edge 無頭截圖）。

    python scripts/dev/doc_diagrams.py docs/img/v1.5.2_v2

md_to_pdf.py 不支援 Mermaid，所以要印成 PDF 的文件用這裡產生的 PNG。
"""
import html
import os
import subprocess
import sys
import tempfile
from pathlib import Path

OUT = Path(sys.argv[1]).resolve()
TMP = Path(tempfile.mkdtemp(prefix="c2s_diagrams_"))  # 中間的 HTML 不放進 repo
EDGE = next(p for p in (Path(os.environ.get(v, "")) / r"Microsoft\Edge\Application\msedge.exe"
                        for v in ("ProgramFiles(x86)", "ProgramFiles")) if p.exists())
FILL = {"in": "#d5f2e0", "core": "#ffffff", "gate": "#fbe0dc", "note": "#fbf2cf", "entry": "#d9e9f7", "cloud": "#ece4f7",
        "group": "#eef2f7"}
INK = "#4a5562"


class D:
    def __init__(self, w, h):
        self.w, self.h, self.s = w, h, []

    def box(self, x, y, w, h, text, kind="core", size=19, dash=False, bold=False):
        lines = text.split("\n")
        d = ' stroke-dasharray="7 5"' if dash else ""
        self.s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{FILL[kind]}" stroke="{INK}" stroke-width="2"{d}/>')
        lh = size * 1.38
        y0 = y + h / 2 - lh * (len(lines) - 1) / 2 + size * 0.36
        for i, t in enumerate(lines):
            wt = ' font-weight="bold"' if bold and i == 0 else ""
            self.s.append(f'<text x="{x + w / 2}" y="{y0 + i * lh:.1f}" text-anchor="middle" font-size="{size}"{wt}>{html.escape(t)}</text>')

    def group(self, x, y, w, h, title):
        self.s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{FILL["group"]}" stroke="{INK}" stroke-width="2"/>')
        self.s.append(f'<text x="{x + 16}" y="{y + 27}" font-size="18" font-weight="bold">{html.escape(title)}</text>')

    def arrow(self, pts, label="", dash=False, lpos=None):
        d = ' stroke-dasharray="7 5"' if dash else ""
        p = " ".join(f"{x},{y}" for x, y in pts)
        self.s.append(f'<polyline points="{p}" fill="none" stroke="{INK}" stroke-width="2.4" marker-end="url(#a)"{d}/>')
        if label:
            (x1, y1), (x2, y2) = pts[0], pts[1]
            lx, ly = lpos or ((x1 + x2) / 2, (y1 + y2) / 2 - 8)
            self.s.append(f'<text x="{lx}" y="{ly}" text-anchor="middle" font-size="15" fill="#333">{html.escape(label)}</text>')

    def text(self, x, y, t, size=16, anchor="start", color="#333"):
        self.s.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{color}">{html.escape(t)}</text>')

    def save(self, name):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
               f'font-family="Microsoft JhengHei, sans-serif" fill="#1c1c1c"><defs><marker id="a" markerWidth="10" markerHeight="8" '
               f'refX="9" refY="4" orient="auto"><path d="M0,0 L10,4 L0,8 z" fill="{INK}"/></marker></defs>'
               f'<rect width="100%" height="100%" fill="#fff"/>' + "".join(self.s) + "</svg>")
        page = TMP / f"{name}.html"
        page.write_text(f'<!doctype html><meta charset="utf-8"><body style="margin:0">{svg}</body>', encoding="utf-8")
        png = OUT / f"{name}.png"
        subprocess.run([str(EDGE), "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                        f"--window-size={self.w},{self.h}", f"--screenshot={png}", page.as_uri()],
                       check=True, capture_output=True, timeout=120)
        print(png.name, png.stat().st_size // 1024, "KB")


def chain(name, rows, bw=250, bh=92, gap=46, size=18, pad=24):
    """rows：[[(文字, 種類)…]…]；同列由左到右，列尾折到下一列的開頭。"""
    n = max(len(r) for r in rows)
    w = pad * 2 + n * bw + (n - 1) * gap
    vg = 56
    d = D(w, pad * 2 + len(rows) * bh + (len(rows) - 1) * vg)
    for ri, row in enumerate(rows):
        y = pad + ri * (bh + vg)
        for ci, (t, k) in enumerate(row):
            x = pad + ci * (bw + gap)
            d.box(x, y, bw, bh, t, k, size)
            if ci:
                d.arrow([(x - gap, y + bh / 2), (x - 2, y + bh / 2)])
        if ri + 1 < len(rows):
            xe = pad + (len(row) - 1) * (bw + gap) + bw / 2
            ym = y + bh + vg / 2
            d.arrow([(xe, y + bh), (xe, ym), (pad + bw / 2, ym), (pad + bw / 2, y + bh + vg - 2)])
    d.save(name)


# 1. 整體流程（pipeline.run 的階段順序）
chain("flow", [
    [("一張角色圖\nPNG 或 JPG", "in"), ("解析\n去背、AI 寫部件清單", "core"), ("拆圖\n像素歸屬、補圖草稿", "core"),
     ("骨架\n每個部件掛一根骨頭", "core"), ("動畫\nIdle、Happy、Walk、Shake", "core")],
    [("露出範圍\n只留動畫會露出的補圖", "core"), ("品質修正與匯出\nSpine 3.8.99", "gate"), ("驗收\n逐項 PASS 或 FAIL", "gate"),
     ("預覽與報告\nGIF、人工補畫清單", "core"), ("Viewer 播放\n交付資料夾", "in")]], bw=262, size=17)

# 2. 候選階梯（hq._ladder）
chain("hq_ladder", [
    [("缺口的基準\n重建前的內容", "in"), ("See-through\n候選圖層", "core"), ("MI-GAN\n本機補圖模型", "core"),
     ("紋理合成\n部件自己的紋理", "core"), ("匯入的候選\n人工提供的 PNG", "core"), ("都沒通過\n維持重建前、列人工", "gate")]],
      bw=208, gap=38, size=16)

# 3. 交易（service._transaction、workdir_snapshot）
chain("transaction", [
    [("取得專案鎖\n檢查資料夾沒有連到外部", "gate"), ("快照\n工作目錄與來源旁的\n人工修補資料夾", "note"),
     ("執行\n替換、重算露出範圍、匯出", "core"), ("同步到 Viewer\n先驗證再發佈", "core"), ("成功\n舊版存進歷史，可還原", "in")]],
      bw=262, bh=104, size=16)

# 4. Viewer 同步（viewer_bridge）
chain("viewer_sync", [
    [("新的輸出\nspine/ 的 JSON、Atlas、貼圖", "in"), ("暫存區驗證\n格式、貼圖頁、3.8 讀得進去", "gate"),
     ("保存上一版\nspine/history/，最多 20 份", "note"), ("發佈\n圖片、貼圖頁、Atlas、JSON", "core"),
     ("Viewer 重新載入一次\n視窗不重開", "in")]], bw=262, bh=96, size=16)

# 5. Skill 找 c2s（skills/character-to-spine/scripts/c2s.py）
chain("skill_lookup", [
    [("環境變數\nC2S_CLI", "core"), ("安裝檔登記的\ncli.json", "core"), ("交付資料夾固定位置\nAPP/Portable/c2s.exe", "core"),
     ("核對版本\n與 Skill 相同才執行", "gate"), ("轉呼叫 c2s", "in")]], bw=262, size=16)

# 6. Codex 產圖補單一部件（imagegen.py）
chain("imagegen", [
    [("c2s imagegen plan\n列出要產圖的部件與原因", "core"), ("c2s imagegen prepare\n隔離資料夾只放一張部件圖", "core"),
     ("Codex 產圖\n雲端，要先記錄同意", "cloud"), ("c2s imagegen apply\n本機對位，只填要補的地方", "core"),
     ("發布關卡\n沒通過就還原", "gate"), ("換上\n其他部件不變", "in")]], bw=236, bh=96, gap=40, size=16)

# 7. 系統架構（開發者版）
d = D(1500, 900)
d.box(40, 30, 300, 80, "美術\n桌面 APP（app.py）", "entry", 18)
d.box(600, 30, 300, 80, "Claude Code\n＋ Skill（SKILL.md）", "entry", 18)
d.box(960, 30, 300, 80, "Codex\n＋ Skill（SKILL.md）", "entry", 18)
d.box(40, 170, 300, 80, "APP 服務層（service.py）\n交易、還原、白話訊息", "core", 17)
d.box(600, 170, 660, 80, "Skill 啟動器（scripts/c2s.py）：只從可信位置找 c2s、核對版本\n→ c2s 指令列（cli.py）", "core", 17)
d.arrow([(190, 110), (190, 168)])
d.arrow([(750, 110), (750, 168)])
d.arrow([(1110, 110), (1110, 168)])
d.box(370, 20, 200, 100, "本機已登入的\nClaude Code／Codex\n命令列（agent.py）", "cloud", 15, dash=True)
d.arrow([(340, 70), (368, 70)], dash=True)
d.text(470, 142, "看圖寫部件清單，圖片會送雲端", 14, "middle")
d.text(470, 160, "第一次先徵求同意", 14, "middle")
d.group(40, 310, 1420, 360, "本機核心 character_to_spine（同一份，APP 直接匯入，c2s 指令列也呼叫它）")
d.arrow([(190, 250), (190, 308)])
d.arrow([(930, 250), (930, 308)])
d.box(60, 355, 1380, 50, "專案鎖 .c2s.lock：同一個角色同時只有一個寫入者；取鎖後先檢查專案資料夾沒有連到外部", "gate", 16)
names = ["解析\nanalyzer", "拆圖與像素歸屬\nimage_processor\nownership", "高品質重建\nhq", "骨架\nrig_builder",
         "動畫\nanimation_builder", "露出範圍\nexposure", "Mesh（選用）\nmesh", "匯出 3.8.99\nspine_exporter\natlas",
         "品質與驗收\nquality\nvalidator"]
bw, g = 132, 24
for i, t in enumerate(names):
    x = 60 + i * (bw + g)
    d.box(x, 425, bw, 96, t, "core", 14, bold=True)
    if i:
        d.arrow([(x - g, 473), (x - 1, 473)])
d.box(60, 545, 440, 100, "增量更新（incremental）\n沒變的階段沿用；內容沒變不重寫檔案", "note", 16)
d.box(520, 545, 440, 100, "失敗還原（workdir_snapshot）\n被擋下、失敗或取消就回到操作前", "note", 16)
d.box(980, 545, 460, 100, "本機模型（子程序、獨立環境）\nSee-through（顯示卡）、MI-GAN（CPU）", "cloud", 16)
d.box(100, 740, 380, 110, "工作目錄\nspine/、layers/、masks/、報告\n（output/<圖名>/）", "in", 17)
d.box(560, 740, 380, 110, "官方 Skeleton Viewer 3.8.99\n（使用者自己下載，viewer_bridge 同步）", "in", 17)
d.box(1020, 740, 380, 110, "交付資料夾（deliver）\nSpine JSON＋Atlas＋貼圖、\n分層 PNG、預覽、驗收摘要", "in", 17)
d.arrow([(290, 670), (290, 738)])
d.arrow([(480, 795), (558, 795)])
d.arrow([(1210, 670), (1210, 738)])
d.save("architecture")

# 7. 資料在哪裡處理（公開版也用）
d = D(1500, 590)
d.group(30, 30, 900, 530, "你的電腦")
d.box(60, 80, 250, 90, "角色圖片\nPNG 或 JPG", "in", 18)
d.box(60, 240, 250, 110, "桌面 APP\n或 AI 助理＋Skill", "entry", 18)
d.box(380, 80, 520, 270, "本機處理\n去背、拆圖、像素歸屬、補圖、\n骨架、Mesh、動畫、品質檢查、\nSpine 3.8.99 匯出\n\nSee-through 與 MI-GAN 模型也在本機執行", "core", 17)
d.box(60, 420, 250, 80, "本機已登入的\nClaude Code／Codex", "cloud", 16)
d.box(380, 420, 520, 80, "輸出：Spine JSON＋Atlas＋貼圖、分層 PNG、\n預覽 GIF、驗收摘要", "in", 17)
d.arrow([(185, 170), (185, 238)])
d.arrow([(310, 295), (378, 295)])
d.arrow([(185, 350), (185, 418)])
d.arrow([(640, 350), (640, 418)])
d.box(1010, 60, 450, 170, "Claude Code 或 Codex 的雲端\n\n分析新圖時收到這張圖片\n（看圖寫出部件清單）\n或收到你輸入的動作描述文字", "cloud", 16, dash=True)
d.box(1010, 270, 450, 130, "Codex 的影像生成\n\n只收到一個部件的標記圖\n（用 Skill 補道具或後方頭髮時）", "cloud", 16, dash=True)
d.arrow([(185, 500), (185, 535), (970, 535), (970, 145), (1008, 145)], dash=True)
d.arrow([(970, 335), (1008, 335)], dash=True)
d.text(1235, 440, "APP 第一次送圖前先問你，不同意就不送", 15, "middle")
d.text(1235, 466, "Skill 產圖前要先記錄同意（c2s consent）", 15, "middle")
d.text(1235, 506, "程式沒有遙測；其他連網只有你按下的下載", 15, "middle")
d.text(1235, 532, "（Viewer、Java、模型）", 15, "middle")
d.save("data_flow")

# 8. 像素歸屬：被整圈圍住的區塊歸前方部件（示意，不是實際角色）
d = D(1500, 450)
for k, (x, title, face) in enumerate(((60, "修正前：臉上的五官被判給後髮", "#7a4b2a"), (790, "修正後：整圈被頭圍住的區塊歸頭", "#f3d2b3"))):
    d.text(x + 310, 40, title, 19, "middle")
    d.s.append(f'<ellipse cx="{x + 310}" cy="230" rx="230" ry="165" fill="#7a4b2a" stroke="{INK}" stroke-width="2"/>')
    d.s.append(f'<ellipse cx="{x + 310}" cy="240" rx="150" ry="125" fill="#f3d2b3" stroke="{INK}" stroke-width="2"/>')
    for ex in (-55, 55):
        d.s.append(f'<ellipse cx="{x + 310 + ex}" cy="220" rx="26" ry="20" fill="{face}" stroke="{INK}" stroke-width="2" '
                   f'{"stroke-dasharray=\'5 4\'" if k else ""}/>')
    d.text(x + 310, 432, "深色＝後髮圖層　膚色＝頭圖層　" + ("虛線＝已歸回頭的區塊" if k else "臉中間的深色塊＝頭圖層上的洞"), 15, "middle")
d.arrow([(700, 230), (780, 230)])
d.save("ownership")
