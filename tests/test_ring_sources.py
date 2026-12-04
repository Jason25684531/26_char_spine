"""spec（skill-v1-4-1-delivery-quality）：ring-repair-fallbacks。露出圈的補圖來源鏈。
本機補圖模型以假腳本代替（不是真實模型推論）；真實模型的試跑見 docs/acceptance/v1.4.1/inpaint_trial.md。"""
import json
import shutil
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw

from character_to_spine import C2SError, NeedsInput, exposure, gen_repair, inpaint, load_json, pipeline, save_json
from character_to_spine.fusion import fuse, judge
from character_to_spine.gen_repair import grant_consent
from character_to_spine.image_processor import prepare
from synthetic import circle, make_custom, rect

FAKE = r'''import argparse, json, os
from pathlib import Path
import numpy as np
from PIL import Image
p = argparse.ArgumentParser()
for f in ("--model", "--image", "--mask", "--out"):
    p.add_argument(f, required=True)
a = p.parse_args()
Path(__file__).with_name("calls.jsonl").open("a", encoding="utf-8").write(json.dumps(vars(a)) + "\n")
rgb = np.array(Image.open(a.image).convert("RGB"))
hole = np.array(Image.open(a.mask)) > 127
mode = os.environ.get("FAKE_INPAINT", "columns")
if mode == "fail":
    print("onnxruntime: model broken"); raise SystemExit(1)
if mode == "occluder":  # 照抄遮擋者（頭）的膚色
    rgb[hole] = (250, 215, 180)
else:  # 補得回直條紋的模型：與 synthetic.make_custom 相同的花紋（後髮裁切框的左緣 x=105，105 % 6 == 3）
    xs = np.arange(rgb.shape[1]) + 105
    stripes = np.where((xs % 6 < 3)[None, :, None], 20, 240).astype(np.uint8).repeat(rgb.shape[0], 0).repeat(3, 2)
    rgb[hole] = stripes[hole]
Image.fromarray(rgb).save(a.out)
'''

HEAD = (250, 215, 180)
HAIR = circle(200, 110, 95)


@pytest.fixture(scope="module")
def model_home(tmp_path_factory):
    h = tmp_path_factory.mktemp("inpaint")
    (h / "run.py").write_text(FAKE, encoding="utf-8")
    (h / inpaint.MODEL).write_bytes(b"fake")
    return h


@pytest.fixture
def fake_model(model_home, monkeypatch):
    """假的本機補圖模型（只對這個測試有效）。回傳呼叫紀錄的讀取函式。"""
    monkeypatch.setenv("C2S_INPAINT", str(model_home))
    monkeypatch.setattr(inpaint, "python_exe", lambda h: __import__("pathlib").Path(sys.executable))
    log = model_home / "calls.jsonl"
    log.unlink(missing_ok=True)
    return lambda: [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def _striped_parts():
    return [("hair_back", HAIR, "stripes", 0, {"parent": "head", "role": "hair"}),
            ("leg_l", rect(165, 270, 195, 340), (50, 50, 60), 1, {}), ("leg_r", rect(215, 270, 245, 340), (55, 55, 70), 2, {}),
            ("body", rect(150, 190, 260, 290), (80, 120, 200), 3, {}), ("head", circle(205, 115, 70), HEAD, 4, {}),
            ("arm_l", rect(110, 195, 152, 265), (240, 200, 170), 5, {}), ("arm_r", rect(258, 195, 300, 265), (235, 195, 160), 6, {})]


@pytest.fixture(scope="module")
def striped(tmp_path_factory):
    """後髮是邊緣延伸補不回來的直條紋、大半被頭擋住；沒有 See-through、沒有本機模型、沒有雲端許可。"""
    d = tmp_path_factory.mktemp("ring_striped")
    img = make_custom(d / "src", "striped", (420, 360), _striped_parts())
    wd = d / "w"
    assert pipeline.run(img, "happy", workdir=wd)["status"] != "needs_input"
    return wd


def _copy(src, dst):
    shutil.copytree(src, dst)
    doc = load_json(dst / "parts.json")
    doc["source"] = str(dst / "parts.json")  # 補圖紀錄寫在複本自己的 overrides/
    save_json(dst / "parts.json", doc)
    return dst


def part(wd, name):
    return next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == name)


def trail(wd, name):
    return [(s["source"], s["result"]) for s in part(wd, name)["exposed"]["sources"]]


def _truth_hair(size=(420, 360)):
    """後髮本來的樣子（直條紋，與 synthetic.make_custom 相同），整張畫布 RGBA。"""
    w, h = size
    out = np.zeros((h, w, 4), np.uint8)
    for x in range(w):
        out[:, x] = (20, 20, 20, 255) if x % 6 < 3 else (240, 240, 240, 255)
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon([tuple(p) for p in HAIR], fill=255)
    out[np.array(mask) == 0] = 0
    return out


def _ring(wd, name):
    return np.array(Image.open(wd / "masks" / f"{name}.exposed.png")) > 0


def _covered_ring(wd):
    """露出圈裡原圖真的被頭蓋住的像素（遮罩邊緣有幾個像素原圖其實畫的就是後髮，融合時視同遮擋物，不拿來比）。"""
    src = np.array(Image.open(wd / "source_rgba.png"))
    return _ring(wd, "hair_back") & (np.abs(src[..., :3].astype(int) - _truth_hair()[..., :3]).mean(-1) > 30)


def _layer_canvas(wd, name):
    e = part(wd, name)
    src = np.array(Image.open(wd / "source_rgba.png"))
    out = np.zeros_like(src)
    lay = np.array(Image.open(wd / e["file"]).convert("RGBA"))
    out[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]] = lay
    return out


# ---------- 3.1 來源鏈：依序嘗試、不可用就跳過並記錄 ----------

def test_without_any_local_source_every_skip_is_recorded_and_the_run_finishes(striped):
    """沒有 See-through、不是成對部件、沒裝本機模型、沒有雲端許可：每個來源都記下原因，流程照常完成並列人工。"""
    hair = part(striped, "hair_back")
    assert trail(striped, "hair_back") == [("edge", "fail"), ("seethrough", "unavailable"), ("mirror", "unavailable"),
                                           ("inpaint", "unavailable"), ("generated", "unavailable"), ("manual", "pending")]
    why = {s["source"]: s.get("reason", "") for s in hair["exposed"]["sources"]}
    assert "成對" in why["mirror"] and "install.ps1 -Inpaint" in why["inpaint"] and "許可" in why["generated"]
    assert hair["status"] == "needs_manual" and hair["exposed"]["reliable"] is False
    readme = (striped / "manual" / "hair_back" / "README.md").read_text(encoding="utf-8")
    tasks = (striped / "repair_tasks.md").read_text(encoding="utf-8")
    for text in (readme, tasks):
        assert "本機補圖模型" in text and "成對部件鏡射" in text


def test_the_local_model_fills_the_ring_and_the_part_is_no_longer_manual(striped, tmp_path, fake_model):
    """邊緣延伸補不回直條紋；本機模型（假腳本）補得回來：圈內像素採用模型的結果，部件不再列人工，雲端生圖沒有被啟動。"""
    wd = _copy(striped, tmp_path / "w")
    assert pipeline.run(wd / "source_rgba.png", "happy", workdir=wd, resume=True)["status"] != "needs_input"
    hair = part(wd, "hair_back")
    assert trail(wd, "hair_back") == [("edge", "fail"), ("seethrough", "unavailable"), ("mirror", "unavailable"), ("inpaint", "pass")]
    assert hair["exposed"]["reliable"] is True and hair["exposed"]["source"] == "inpaint" and hair["status"] == "auto_repaired"
    calls = fake_model()
    assert calls and all(c["model"].endswith(inpaint.MODEL) for c in calls)
    ring = _covered_ring(wd)
    got, truth = _layer_canvas(wd, "hair_back"), _truth_hair()
    assert ring.sum() > 200 and np.abs(got[ring, :3].astype(int) - truth[ring, :3]).mean() < 8
    vis = np.array(Image.open(wd / "masks" / "hair_back.visible.png")) > 0
    assert (got[vis] == _layer_canvas(striped, "hair_back")[vis]).all()  # 看得見的像素和沒有來源鏈時相同
    assert "本機補圖模型" in (wd / "repair_tasks.md").read_text(encoding="utf-8")


def _with_seethrough(wd, candidates):
    """把候選圖當成 prepare 時 See-through 給過的候選（含當時整個被遮區判定未通過的）。"""
    meta = load_json(wd / "metadata.json")
    attempts = []
    for i, cand in enumerate(candidates):
        (wd / "seethrough_candidates").mkdir(exist_ok=True)
        Image.fromarray(cand).save(wd / "seethrough_candidates" / f"hair_back_seethrough_seed{i}.png")
        attempts.append({"strategy": "seethrough", "seed": i, "tags": ["hair"], "result": "整個被遮區判定未通過"})
    meta["seethrough"] = {"status": "ok", "parts": {"hair_back": {"attempts": attempts}}}
    save_json(wd / "metadata.json", meta)


def _deep_wrong(wd):
    """圈內正確（直條紋），露出圈以外的被遮區畫成遮擋者（頭）的顏色。"""
    cand = _truth_hair()
    src = np.array(Image.open(wd / "source_rgba.png"))
    deep = (np.array(Image.open(wd / "masks" / "hair_back.repair.png")) > 0) & ~_ring(wd, "hair_back")
    cand[deep] = src[deep]
    return cand


def test_a_seethrough_candidate_wrong_deep_inside_but_right_in_the_ring_is_adopted(striped, tmp_path, fake_model):
    wd = _copy(striped, tmp_path / "w")
    cand = _deep_wrong(wd)
    src = np.array(Image.open(wd / "source_rgba.png"))
    vis = np.array(Image.open(wd / "masks" / "hair_back.visible.png")) > 0
    hid = np.array(Image.open(wd / "masks" / "hair_back.repair.png")) > 0
    assert judge(fuse(src, vis | hid, hid, cand)[1], precomposite_check=False)  # 以整個被遮區判定：不通過
    _with_seethrough(wd, [cand])
    exposure.expose(wd)
    assert trail(wd, "hair_back") == [("edge", "fail"), ("seethrough", "pass")]  # 通過就不啟動後面的來源
    assert part(wd, "hair_back")["exposed"]["reliable"] is True and fake_model() == []
    ring = _covered_ring(wd)
    assert np.abs(_layer_canvas(wd, "hair_back")[ring, :3].astype(int) - _truth_hair()[ring, :3]).mean() < 8


def test_a_seethrough_candidate_with_the_occluder_in_the_ring_is_rejected(striped, tmp_path, fake_model):
    """候選在露出圈內帶著遮擋者的顏色：拒絕（原因寫明），接著試下一個來源。"""
    wd = _copy(striped, tmp_path / "w")
    cand = _truth_hair()
    src = np.array(Image.open(wd / "source_rgba.png"))
    ring = _ring(wd, "hair_back")
    cand[ring] = src[ring]
    _with_seethrough(wd, [cand])
    exposure.expose(wd)
    assert trail(wd, "hair_back") == [("edge", "fail"), ("seethrough", "fail"), ("mirror", "unavailable"), ("inpaint", "pass")]
    st = part(wd, "hair_back")["exposed"]["sources"][1]
    assert "遮擋者" in "；".join(st["reasons"]) and st["metrics"]["occluder_copy"] > 0.6


def test_a_local_model_that_copies_the_occluder_is_rejected_and_errors_do_not_stop_the_run(striped, tmp_path, fake_model, monkeypatch):
    wd = _copy(striped, tmp_path / "w")
    monkeypatch.setenv("FAKE_INPAINT", "occluder")
    exposure.expose(wd)
    assert ("inpaint", "fail") in trail(wd, "hair_back") and part(wd, "hair_back")["exposed"]["reliable"] is False
    monkeypatch.setenv("FAKE_INPAINT", "fail")
    exposure.expose(wd, cache=False)  # 假模型的行為由環境變數決定，補圖快取看不到；真的模型換了，模型檔不同就不會命中
    st = next(s for s in part(wd, "hair_back")["exposed"]["sources"] if s["source"] == "inpaint")
    assert st["result"] == "fail" and "model broken" in st["reason"]


# ---------- 3.5 本機補圖模型：假腳本驗證呼叫與結果匯入 ----------

def test_inpaint_repair_sends_image_and_mask_and_keeps_known_pixels(fake_model, monkeypatch):
    monkeypatch.setenv("FAKE_INPAINT", "occluder")  # 假模型把洞補成固定顏色
    rgb = np.zeros((40, 30, 3), np.uint8)
    rgb[:, ::2] = (200, 10, 10)
    hole = np.zeros((40, 30), bool)
    hole[15:25, 5:20] = True
    out = inpaint.repair(rgb, hole)
    assert (out[~hole] == rgb[~hole]).all() and (out[hole] == HEAD).all()
    assert len(fake_model()) == 1


def test_inpaint_not_installed_is_reported_with_the_install_command(tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_INPAINT", str(tmp_path / "none"))
    assert inpaint.missing()
    with pytest.raises(C2SError, match="install.ps1 -Inpaint"):
        inpaint.repair(np.zeros((4, 4, 3), np.uint8), np.ones((4, 4), bool))


def test_doctor_shows_the_local_model_state(tmp_path, monkeypatch, model_home):
    from character_to_spine.doctor import inpaint_checks
    monkeypatch.setenv("C2S_INPAINT", str(tmp_path / "none"))
    (c,) = inpaint_checks()
    assert c["status"] == "NOT_TESTED" and "install.ps1 -Inpaint" in c["fix"]
    monkeypatch.setenv("C2S_INPAINT", str(model_home))
    monkeypatch.setattr(inpaint, "python_exe", lambda h: __import__("pathlib").Path(sys.executable))
    (c,) = inpaint_checks()
    assert c["status"] == "FAIL" and "SHA-256" in c["detail"]  # 假模型檔的雜湊和官方不同


# ---------- 3.3 成對部件鏡射 ----------

def _texture(seed, size=(60, 170)):
    rng = np.random.default_rng(seed)
    img = Image.new("RGB", size, (60, 80, 160))
    d = ImageDraw.Draw(img)
    for _ in range(110):
        x, y, r = (int(v) for v in (rng.integers(0, size[0]), rng.integers(0, size[1]), rng.integers(3, 8)))
        d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(v) for v in rng.integers(40, 230, 3)))
    return np.array(img)


def _paired_legs(out_dir):
    """兩條腿左右對稱、有花紋（右腿＝左腿的鏡像）；左腿中段被掛在身上的包包擋住，右腿完全看得見。"""
    w, h = 480, 520
    img = np.zeros((h, w, 4), np.uint8)
    tex = _texture(1)
    img[300:470, 170:230, :3], img[300:470, 170:230, 3] = tex, 255
    img[300:470, 250:310, :3], img[300:470, 250:310, 3] = tex[:, ::-1], 255
    # 身體只碰到腿、不蓋住腿：兩條腿的上緣都被蓋住時，鏡射補不了那一排（另一邊也看不見），會照規則被拒絕
    flat = [("body", rect(160, 180, 320, 299), (80, 120, 200)), ("head", circle(240, 110, 70), HEAD),
            ("arm_l", rect(120, 190, 158, 280), (240, 200, 170)), ("arm_r", rect(322, 190, 360, 280), (235, 195, 160)),
            ("bag", rect(160, 340, 240, 420), (150, 90, 40))]
    pil = Image.fromarray(img)
    d = ImageDraw.Draw(pil)
    for _, poly, color in flat:
        d.polygon([tuple(p) for p in poly], fill=(*color, 255))
    out_dir.mkdir(parents=True, exist_ok=True)
    pil.save(out_dir / "legs.png")
    parts = [{"name": "leg_l", "polygon": rect(170, 300, 229, 469), "z": 1}, {"name": "leg_r", "polygon": rect(250, 300, 309, 469), "z": 2},
             {"name": "body", "polygon": flat[0][1], "z": 3}, {"name": "head", "polygon": flat[1][1], "z": 4},
             {"name": "arm_l", "polygon": flat[2][1], "z": 5}, {"name": "arm_r", "polygon": flat[3][1], "z": 6},
             {"name": "bag", "polygon": flat[4][1], "z": 7, "parent": "body", "role": "prop"}]
    save_json(out_dir / "legs.parts.json", {"version": 1, "parts": parts})
    return out_dir / "legs.png"


@pytest.fixture(scope="module")
def legs(tmp_path_factory):
    d = tmp_path_factory.mktemp("ring_legs")
    wd = d / "w"
    assert pipeline.run(_paired_legs(d / "src"), "happy", workdir=wd)["status"] != "needs_input"
    return wd


def test_a_symmetric_partner_fills_the_ring_by_mirroring(legs):
    leg = part(legs, "leg_l")
    assert ("edge", "fail") in trail(legs, "leg_l") and trail(legs, "leg_l")[-1] == ("mirror", "pass")
    assert leg["exposed"]["reliable"] is True and leg["status"] == "auto_repaired"
    mirror = leg["exposed"]["sources"][-1]
    assert mirror["candidate"] == "leg_r 鏡射" and mirror["align"]["inliers"] >= 12
    ring = _ring(legs, "leg_l")
    truth = _texture(1)
    got = _layer_canvas(legs, "leg_l")[300:470, 170:230]
    assert ring.sum() > 200 and np.abs(got[ring[300:470, 170:230], :3].astype(int) - truth[ring[300:470, 170:230]]).mean() < 20


def test_a_partner_drawn_differently_is_not_used_and_the_reason_is_recorded(legs, tmp_path):
    """另一邊的樣子對不上（姿勢或畫法差太多）：不使用鏡射，記錄原因，繼續下一個來源。"""
    wd = _copy(legs, tmp_path / "w")
    src = np.array(Image.open(wd / "source_rgba.png"))
    src[300:470, 250:310, :3] = _texture(5)[:, ::-1]
    Image.fromarray(src).save(wd / "source_rgba.png")
    exposure.expose(wd)
    mirror = next(s for s in part(wd, "leg_l")["exposed"]["sources"] if s["source"] == "mirror")
    assert mirror["result"] == "fail" and mirror["reason"]
    assert part(wd, "leg_l")["exposed"]["reliable"] is False and trail(wd, "leg_l")[-1] == ("manual", "pending")


# ---------- 3.6 雲端生圖：回報部件與輸入圖、只判露出圈、可續跑 ----------

def _generated_image(wd, ring_fill, path, seed=0):
    """整張畫布的生成圖：露出圈畫成 ring_fill，其餘是原圖（生成工具的重畫誤差以 ±4 的雜訊模擬）。"""
    src = np.array(Image.open(wd / "source_rgba.png"))
    ring = _ring(wd, "hair_back")
    img = src.copy()
    img[ring] = ring_fill[ring]
    noise = np.random.default_rng(seed).integers(-4, 5, img.shape[:2] + (3,))
    img[..., :3] = np.clip(img[..., :3].astype(int) + noise, 0, 255)
    Image.fromarray(img).save(path)
    return path


def test_consent_lists_the_part_and_its_input_and_unavailable_does_not_stall(striped, tmp_path):
    wd = _copy(striped, tmp_path / "w")
    grant_consent(wd)
    out = pipeline.run(wd / "source_rgba.png", "happy", workdir=wd, resume=True)
    assert out["needs_generation"] == [{"part": "hair_back", "input": "gen_inputs/hair_back.png"}]
    assert trail(wd, "hair_back")[-1] == ("generated", "needs_agent")
    assert "gen_inputs/hair_back.png" in (wd / "repair_tasks.md").read_text(encoding="utf-8")
    gen_repair.begin(wd, "hair_back", "p")
    gen_repair.unavailable(wd, "hair_back", "codex 未登入")
    out = pipeline.run(wd / "source_rgba.png", "happy", workdir=wd, resume=True)
    assert out["status"] != "needs_input" and "needs_generation" not in out
    st = part(wd, "hair_back")["exposed"]["sources"]
    assert (st[-2]["source"], st[-2]["result"]) == ("generated", "unavailable") and "codex 未登入" in st[-2]["reason"]
    assert part(wd, "hair_back")["status"] == "needs_manual"


def test_a_generated_ring_is_adopted_and_the_rest_of_the_hidden_region_stays_transparent(striped, tmp_path):
    wd = _copy(striped, tmp_path / "w")
    grant_consent(wd)
    gen_repair.begin(wd, "hair_back", "把洋紅色的窄帶補成直條紋")
    prepare(wd, generated=("hair_back", _generated_image(wd, _truth_hair(), tmp_path / "gen.png"), "p"))
    assert part(wd, "hair_back")["status"] == "ai_repaired"
    assert pipeline.run(wd / "source_rgba.png", "happy", workdir=wd, resume=True)["status"] != "needs_input"
    hair = part(wd, "hair_back")
    assert hair["status"] == "ai_repaired" and hair["exposed"]["reliable"] is True
    lay, ring = _layer_canvas(wd, "hair_back"), _ring(wd, "hair_back")
    hid = np.array(Image.open(wd / "masks" / "hair_back.repair.png")) > 0
    assert not (lay[..., 3][hid & ~ring] > 0).any()  # 圈外的被遮區透明
    covered = _covered_ring(wd)
    assert np.abs(lay[covered, :3].astype(int) - _truth_hair()[covered, :3]).mean() < 10


def test_three_failed_generations_end_in_manual_painting(striped, tmp_path):
    wd = _copy(striped, tmp_path / "w")
    grant_consent(wd)
    src = np.array(Image.open(wd / "source_rgba.png"))
    for i in range(gen_repair.MAX_ATTEMPTS):
        gen_repair.begin(wd, "hair_back", f"第 {i + 1} 次")
        bad = _generated_image(wd, src, tmp_path / f"bad{i}.png", seed=i)  # 圈內照抄遮擋者
        try:
            prepare(wd, generated=("hair_back", bad, "p"))
        except NeedsInput:
            pass
    assert pipeline.run(wd / "source_rgba.png", "happy", workdir=wd, resume=True)["status"] != "needs_input"
    hair = part(wd, "hair_back")
    assert hair["status"] == "needs_manual" and (wd / "manual" / "hair_back").is_dir()
    gen = next(s for s in hair["exposed"]["sources"] if s["source"] == "generated")
    assert gen["result"] == "unavailable" and "3" in gen["reason"]
