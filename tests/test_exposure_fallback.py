"""spec（skill-v1-4-0-exposure-driven-pipeline）：exposure-driven-repair 的雲端生圖、備案與人工素材"""
import numpy as np
import pytest
from PIL import Image

from character_to_spine import C2SError, gen_repair, load_json, pipeline
from character_to_spine.fusion import MARKER
from character_to_spine.gen_repair import grant_consent
from character_to_spine.image_processor import overrides_dir
from synthetic import circle, make_custom, rect


@pytest.fixture(scope="module")
def striped(tmp_path_factory):
    """後髮是補不回來的細條紋、大半被頭擋住：露出圈不可靠，動畫中露出超過門檻 → 列人工。"""
    d = tmp_path_factory.mktemp("striped")
    parts = [("hair_back", circle(200, 110, 95), "stripes", 0, {"parent": "head", "role": "hair"}),
             ("leg_l", rect(165, 270, 195, 340), (50, 50, 60), 1, {}), ("leg_r", rect(215, 270, 245, 340), (55, 55, 70), 2, {}),
             ("body", rect(150, 190, 260, 290), (80, 120, 200), 3, {}), ("head", circle(205, 115, 70), (250, 215, 180), 4, {}),
             ("arm_l", rect(110, 195, 152, 265), (240, 200, 170), 5, {}), ("arm_r", rect(258, 195, 300, 265), (235, 195, 160), 6, {})]
    img = make_custom(d / "src", "striped", (420, 360), parts)
    wd = d / "w"
    result = pipeline.run(img, "happy", workdir=wd)
    assert result["status"] != "needs_input", result
    return wd


def part(wd, name):
    return next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == name)


def test_everything_else_is_delivered_when_one_part_needs_manual(striped):
    """所有方法都沒通過的部件列人工；流程照常完成並匯出，該圖的驗收不是通過。"""
    assert part(striped, "hair_back")["status"] == "needs_manual"
    assert (striped / "spine" / "character.json").exists() and list((striped / "preview").glob("*.gif"))
    report = load_json(striped / "validation_report.json")
    assert report["status"] != "PASS"
    assert {c["check"]: c["status"] for c in report["checks"]}["manual_repairs"] == "BLOCKED"


def test_manual_kit_asks_only_for_the_exposed_ring(striped):
    kit = striped / "manual" / "hair_back"
    asked = np.array(Image.open(kit / "repair_mask.png")) > 0
    hair = part(striped, "hair_back")
    assert 0 < asked.sum() <= hair["exposed"]["px"] < hair["exposed"]["hidden_px"]  # 一圈，不是整個被遮區
    readme = (kit / "README.md").read_text(encoding="utf-8")
    assert "動畫會露出的那一圈" in readme and "happy" in readme and "idle" in readme


def test_report_states_what_the_repair_is_valid_for(striped):
    tasks = (striped / "repair_tasks.md").read_text(encoding="utf-8")
    assert "補圖只對這些動畫有效" in tasks and "happy" in tasks and "重算露出範圍" in tasks


def test_report_suggests_a_quieter_motion_without_applying_it(striped):
    """報告列出「幅度降到多少就不會露出」供參考；動畫本身沒有被縮小。"""
    hair = part(striped, "hair_back")
    assert "供參考" in hair["reason"] and "工具沒有套用" in hair["reason"]
    assert 0 <= hair["quiet_motion"]["factor"] < 1
    tuning = load_json(striped / "quality" / "quality_report.json")["tuning"]
    assert all(hair["quiet_motion"]["bone"] not in bones for bones in tuning.values())


def test_generation_input_marks_only_the_ring(striped):
    """要交給生成工具的圖：只有露出圈塗成標記色，被遮區的其餘部分保持原圖。"""
    marked = np.array(Image.open(striped / "gen_inputs" / "hair_back.png").convert("RGBA"))
    ring = np.array(Image.open(striped / "masks" / "hair_back.exposed.png")) > 0
    is_marker = (np.abs(marked[..., :3].astype(int) - MARKER).max(-1) < 3) & (marked[..., 3] == 255)
    assert (is_marker == ring).all()


def test_local_generation_input_shows_only_the_part_itself(striped):
    """局部輸入圖：只有這個部件看得見的像素與標記色的圈，遮擋物不在畫面上（生成工具才不會把它重畫回去）。"""
    x0, y0, x1, y1 = load_json(striped / "gen_inputs" / "hair_back_local.json")["box"]
    local = np.array(Image.open(striped / "gen_inputs" / "hair_back_local.png").convert("RGBA"))
    seen = (np.array(Image.open(striped / "masks" / "hair_back.visible.png")) > 0)[y0:y1, x0:x1]
    ring = (np.array(Image.open(striped / "masks" / "hair_back.exposed.png")) > 0)[y0:y1, x0:x1]
    assert ring.any() and not (local[..., 3] > 0)[~seen & ~ring].any()


def test_an_unavailable_tool_does_not_use_up_an_attempt(tmp_path, striped):
    """雲端生圖用不了（沒登入、額度用完）：撤回剛登記的那一次，不計次數，原因留在紀錄裡。"""
    import shutil
    wd = tmp_path / "w"
    shutil.copytree(striped, wd)
    doc = load_json(wd / "parts.json")
    doc["source"] = str(wd / "parts.json")
    from character_to_spine import save_json
    save_json(wd / "parts.json", doc)
    grant_consent(wd)
    before = gen_repair.begin(wd, "hair_back", "prompt")["remaining"]
    out = gen_repair.unavailable(wd, "hair_back", "codex 未登入")
    assert out["status"] == "BLOCKED" and out["withdrawn_pending_attempt"] and out["remaining"] == before + 1
    rec = load_json(overrides_dir(wd, load_json(wd / "parts.json")) / "provenance.json")["parts"]["hair_back"]
    assert rec["attempts"] == [] and rec["unavailable"][0]["reason"] == "codex 未登入"
    with pytest.raises(C2SError, match="原因"):
        gen_repair.unavailable(wd, "hair_back", " ")
