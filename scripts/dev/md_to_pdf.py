"""把專案的 Markdown 報告轉成 PDF（經由 HTML，用 Edge 或 Chrome 的無頭列印）。

python scripts/dev/md_to_pdf.py docs/reference/Character-to-Spine_Iteration_Report.md

只支援報告用得到的語法：標題、段落、清單、表格、程式碼區塊、粗體、行內程式碼、連結、圖片、引言，另加：

- 圖片：相對路徑以 Markdown 檔所在資料夾解析，找不到檔案時直接報錯（不會產生缺圖的 PDF）。
- 單獨成段的圖片會加上圖說（方括號內的文字），可在後面加寬度：
  `![v1.4.0 的 Happy](img/happy.png){width=60%}`（寬度可用 %、px、mm）。
- 並排圖：同一段（中間沒有空行）連續幾行都是圖片，就排成一列，建議兩到三張：
  `![v1.2](img/a.png)` 換行 `![v1.4.0](img/b.png)`。
- 長條圖：程式碼區塊標成 chart，`title:` 一行是標題，其餘每行 `標籤 | 數值 | 註記（可省略）`，數值是一般數字：

      ```chart
      title: 人工補畫部件數
      v1.2 | 14
      v1.4.0 | 6 | 只補露出圈
      ```

shortcut: 不是完整的 Markdown 解析器，巢狀清單與 HTML 區塊不支援；報告需要時再換成 markdown 套件。
"""
import html
import os
import re
import subprocess
import sys
from pathlib import Path

BROWSERS = tuple(str(Path(os.environ.get(v, "")) / rel) for v, rel in (
    ("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"), ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
    ("ProgramFiles", r"Google\Chrome\Application\chrome.exe")) if os.environ.get(v))
CSS = """
@page { size: A4; margin: 16mm 14mm; }
body { font-family: "Microsoft JhengHei", "Noto Sans TC", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #1c1c1c; }
h1 { font-size: 21pt; border-bottom: 3px solid #c0392b; padding-bottom: 6px; margin: 0 0 10px; }
h2 { font-size: 14.5pt; color: #c0392b; margin: 20px 0 6px; page-break-after: avoid; }
h3 { font-size: 11.5pt; margin: 14px 0 4px; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 12px; font-size: 9.5pt; page-break-inside: avoid; }
th { background: #2c3e50; color: #fff; text-align: left; padding: 5px 7px; }
td { border: 1px solid #cfd4d8; padding: 4px 7px; vertical-align: top; }
tr:nth-child(even) td { background: #f6f7f8; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #eef0f2; padding: 1px 3px; border-radius: 2px; }
pre { background: #f3f4f6; border-left: 3px solid #2c3e50; padding: 8px 10px; font-size: 8.8pt; line-height: 1.35; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
blockquote { border-left: 3px solid #c0392b; margin: 8px 0; padding: 4px 10px; background: #fbf1ef; }
img { max-width: 100%; margin: 6px 0; }
ul, ol { margin: 4px 0 8px 20px; padding: 0; }
figure { margin: 8px 0 12px; text-align: center; page-break-inside: avoid; }
figcaption { font-size: 9pt; color: #555; }
.row { display: flex; gap: 10px; align-items: flex-start; page-break-inside: avoid; }
.row figure { flex: 1; min-width: 0; }
.chart figcaption { font-weight: bold; color: #1c1c1c; text-align: left; }
.chart svg { width: 100%; font-family: inherit; }
"""
IMG_LINE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)(?:\{width=(\d+(?:\.\d+)?(?:%|px|mm))\})?\s*$")


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img alt="\1" src="\2">', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)


def figure(m):
    cap, path, width = m.groups()
    style = f' style="width:{width}"' if width else ""
    caption = f"<figcaption>{inline(cap)}</figcaption>" if cap else ""
    return f'<figure><img alt="{html.escape(cap)}" src="{html.escape(path)}"{style}>{caption}</figure>'


def chart(lines):
    """```chart 區塊 → 橫向長條圖（inline SVG，列印時一定有顏色）。"""
    title, bars = "", []
    for line in filter(str.strip, lines):
        if line.startswith("title:"):
            title = line[6:].strip()
            continue
        parts = [p.strip() for p in line.split("|")]
        try:
            bars.append((parts[0], parts[1], float(parts[1]), parts[2] if len(parts) > 2 else ""))
        except (IndexError, ValueError):
            raise ValueError(f"長條圖的這一行要寫成「標籤 | 數值 | 註記」：{line!r}") from None
    top = max([b[2] for b in bars] + [0]) or 1
    row, left, span = 26, 150, 330
    rects = "".join(
        f'<text x="{left - 8}" y="{i * row + 17}" text-anchor="end" font-size="12">{html.escape(label)}</text>'
        f'<rect x="{left}" y="{i * row + 4}" width="{max(value, 0) / top * span:.1f}" height="18" fill="#c0392b"/>'
        f'<text x="{left + max(value, 0) / top * span + 6:.1f}" y="{i * row + 17}" font-size="12">'
        f'<tspan font-weight="bold">{html.escape(shown)}</tspan>{"　" + html.escape(note) if note else ""}</text>'
        for i, (label, shown, value, note) in enumerate(bars))
    svg = f'<svg viewBox="0 0 680 {len(bars) * row + 6}" xmlns="http://www.w3.org/2000/svg">{rects}</svg>'
    return f'<figure class="chart">{f"<figcaption>{inline(title)}</figcaption>" if title else ""}{svg}</figure>'


def image_uri(src, base):
    if re.match(r"^(https?|data|file):", src):
        return src
    path = (base / src).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"找不到圖片：{src}（以 {base} 解析為 {path}）")
    return path.as_uri()


def to_html(md, base=Path(".")):
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            j = next(k for k in range(i + 1, len(lines) + 1) if k == len(lines) or lines[k].startswith("```"))
            if line.strip() == "```chart":
                out.append(chart(lines[i + 1:j]))
            else:
                out.append("<pre><code>" + html.escape("\n".join(lines[i + 1:j])) + "</code></pre>")
            i = j + 1
        elif line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1]):
            cells = lambda row: [c.strip() for c in row.strip().strip("|").split("|")]
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            head = "".join(f"<th>{inline(c)}</th>" for c in cells(line))
            body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells(r)) + "</tr>" for r in lines[i + 2:j])
            out.append(f"<table><tr>{head}</tr>{body}</table>")
            i = j
        elif m := re.match(r"^(#{1,3}) (.*)", line):
            out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
            i += 1
        elif re.match(r"^(\d+\.|-) ", line):
            tag = "ol" if line[0].isdigit() else "ul"
            j = i
            items = []
            while j < len(lines) and re.match(r"^(\d+\.|-) ", lines[j]):
                items.append(re.sub(r"^(\d+\.|-) ", "", lines[j]))
                j += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            i = j
        elif line.startswith("> "):
            out.append(f"<blockquote>{inline(line[2:])}</blockquote>")
            i += 1
        elif line.strip():
            j = i
            while j < len(lines) and lines[j].strip() and not re.match(r"^(#|\||```|> |-\s|\d+\. )", lines[j]):
                j += 1
            j = max(j, i + 1)
            images = [IMG_LINE.match(x) for x in lines[i:j]]
            if all(images):
                figures = "".join(figure(m) for m in images)
                out.append(figures if len(images) == 1 else f'<div class="row">{figures}</div>')
            else:
                out.append("<p>" + inline(" ".join(lines[i:j])) + "</p>")
            i = j
        else:
            i += 1
    body = re.sub(r'<img alt="([^"]*)" src="([^"]+)"', lambda m: f'<img alt="{m[1]}" src="{image_uri(html.unescape(m[2]), base)}"',
                  "\n".join(out))
    return f'<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><style>{CSS}</style><body>' + body + "</body></html>"


def main():
    src = Path(sys.argv[1]).resolve()
    page = src.with_suffix(".html")
    page.write_text(to_html(src.read_text(encoding="utf-8"), src.parent), encoding="utf-8")
    browser = next((b for b in BROWSERS if Path(b).exists()), None)
    if browser is None:
        sys.exit(f"找不到 Edge 或 Chrome，無法列印成 PDF。HTML 已寫到 {page}")
    pdf = src.with_suffix(".pdf")
    subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", page.as_uri()],
                   check=True, capture_output=True, timeout=120)
    page.unlink()
    print(f"{pdf}（{pdf.stat().st_size // 1024} KB）")


if __name__ == "__main__":
    main()
