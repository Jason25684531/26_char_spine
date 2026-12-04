"""scripts/dev/md_to_pdf.py 的 Markdown → HTML 轉換（列印成 PDF 的瀏覽器步驟不在這裡測）。"""
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("md_to_pdf", ROOT / "scripts" / "dev" / "md_to_pdf.py")
md = importlib.util.module_from_spec(spec)
spec.loader.exec_module(md)


@pytest.fixture
def images(tmp_path):
    (tmp_path / "img").mkdir()
    for name in ("a.png", "b.png", "c.png"):
        (tmp_path / "img" / name).write_bytes(b"\x89PNG")
    return tmp_path


def test_table_still_renders():
    page = md.to_html("| 版本 | 數量 |\n|---|---|\n| v1.2 | **14** |\n| v1.4.0 | 6 |")
    assert page.count("<th>") == 2 and page.count("<tr>") == 3
    assert "<td><b>14</b></td>" in page


def test_single_image_gets_caption_width_and_absolute_path(images):
    page = md.to_html("![v1.4.0 的 Happy](img/a.png){width=60%}", images)
    assert "<figcaption>v1.4.0 的 Happy</figcaption>" in page
    assert 'style="width:60%"' in page
    assert f'src="{(images / "img" / "a.png").as_uri()}"' in page
    assert 'class="row"' not in page


def test_consecutive_image_lines_render_as_one_row(images):
    page = md.to_html("前文\n\n![v1.2](img/a.png)\n![v1.3.1](img/b.png)\n![v1.4.0](img/c.png)\n\n後文", images)
    row = re.search(r'<div class="row">(.*?)</div>', page)[1]
    assert row.count("<figure>") == 3
    assert re.findall(r"<figcaption>(.*?)</figcaption>", row) == ["v1.2", "v1.3.1", "v1.4.0"]
    assert "<p>前文</p>" in page and "<p>後文</p>" in page


def test_image_inside_text_paragraph_stays_inline(images):
    page = md.to_html("見圖 ![x](img/a.png) 說明", images)
    assert page.count("<figure>") == 0 and "<p>見圖 <img" in page


def test_missing_image_raises_clear_error(images):
    with pytest.raises(FileNotFoundError, match="img/none.png"):
        md.to_html("![缺圖](img/none.png)", images)


def test_chart_block_draws_one_bar_per_line():
    page = md.to_html("```chart\ntitle: 人工補畫部件數\nv1.2 | 14\nv1.3.1 | 9\nv1.4.0 | 6 | 只補露出圈\n```")
    svg = re.search(r"<svg.*?</svg>", page)[0]
    widths = [float(w) for w in re.findall(r'<rect [^>]*width="([\d.]+)"', svg)]
    assert len(widths) == 3 and widths[0] > widths[1] > widths[2] > 0
    for text in ("v1.2", "v1.3.1", "v1.4.0", "只補露出圈"):
        assert text in svg
    assert "<figcaption>人工補畫部件數</figcaption>" in page
    assert "<pre>" not in page


def test_chart_line_without_number_is_rejected():
    with pytest.raises(ValueError, match="v1.2 \\| 很多"):
        md.to_html("```chart\nv1.2 | 很多\n```")


def test_plain_code_block_unchanged():
    page = md.to_html("```\nc2s run <image>\n```")
    assert "<pre><code>c2s run &lt;image&gt;</code></pre>" in page
