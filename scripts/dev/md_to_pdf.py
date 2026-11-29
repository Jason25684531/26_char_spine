"""把專案的 Markdown 報告轉成 PDF（經由 HTML，用 Edge 或 Chrome 的無頭列印）。

python scripts/dev/md_to_pdf.py docs/reference/Character-to-Spine_Iteration_Report.md

只支援報告用得到的語法：標題、段落、清單、表格、程式碼區塊、粗體、行內程式碼、連結、圖片、引言。
shortcut: 不是完整的 Markdown 解析器，巢狀清單與 HTML 區塊不支援；報告需要時再換成 markdown 套件。
"""
import html
import re
import subprocess
import sys
from pathlib import Path

BROWSERS = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe")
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
"""


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img alt="\1" src="\2">', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)


def to_html(md):
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            j = next(k for k in range(i + 1, len(lines) + 1) if k == len(lines) or lines[k].startswith("```"))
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
            out.append("<p>" + inline(" ".join(lines[i:j])) + "</p>")
            i = j
        else:
            i += 1
    return f'<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><style>{CSS}</style><body>' + "\n".join(out) + "</body></html>"


def main():
    src = Path(sys.argv[1]).resolve()
    page = src.with_suffix(".html")
    page.write_text(to_html(src.read_text(encoding="utf-8")), encoding="utf-8")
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
