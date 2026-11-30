"""spec: quality-guardrails。品質門檻與動畫幅度不得為了過關而調降（D8）。

基準是 v1.3.0 結束時的程式數值。要改這裡的數字，必須先有決策紀錄說明為什麼不是放寬判定。
角色專用規則的掃描在 test_export_validate.py::test_no_character_specific_code。
"""
import importlib

import pytest

from character_to_spine import animation_builder as ab

FROZEN = {
    "fusion.VISIBLE_MAE_MAX": 0.10,
    "fusion.OCCLUDER_COPY_MAX": 0.60,
    "fusion.SEAM_DELTA_MAX": 0.12,
    "fusion.COVERAGE_MIN": 0.30,
    "fusion.MIN_VISIBLE": 200,
    "fusion.SEAM_BAND": 6,
    "fusion.PRECOMPOSITED_MAE": 0.002,
    "gen_repair.MAX_ATTEMPTS": 3,
    "image_processor.MAX_AUTO_HIDDEN_RATIO": 0.35,
    "image_processor.HOLDOUT_MAX": 0.08,
    "image_processor.CONTOUR_HIDDEN_MAX": 0.25,
    "quality.THRESHOLDS.hole": 0.003,
    "quality.THRESHOLDS.gap": 0.1,
    "quality.THRESHOLDS.attach": 0.6,
    "quality.THRESHOLDS.intrude": 0.02,
    "quality.THRESHOLDS.exposure": 0.02,
    "quality.THRESHOLDS.occluded": 0.2,
    "quality.SHRINK_FLOOR": 0.5,
    "quality.MAX_ROUNDS": 3,
    "validator.SETUP_POSE_MAX_MAE": 0.02,
    "validator.HAPPY_MIN_SECONDS": 2.0,
    "validator.FOOT_SINK_MAX": 0.2,
    "validator.LOOP_JUMP_MAX": 0.5,
    # v1.4.0：圖層雜訊門檻（docs/acceptance/v1.4.0/noise_survey.md、DECISIONS D-93）與露出圈的取樣、餘量
    "cleanliness.LIMITS.islands": 2,
    "cleanliness.LIMITS.pinholes": 2,
    "cleanliness.LIMITS.fringe_px": 3.5,
    "cleanliness.LIMITS.bleed": 0.10,
    "exposure.FPS": 30,
    "exposure.MARGIN_FRAC": 0.01,
    "exposure.MARGIN_MIN": 4,
    # v1.4.1：露出計算的解析度與部件交界細縫（docs/acceptance/v1.4.1/seam_calibration.md、DECISIONS D-98）
    "exposure.MAX_SIDE": 1024,
    "quality.SEAM_MAX": 0.15,
    "quality.SEAM_MAX_SIDE": 1024,
    "quality.SEAM_ALPHA": 0.95,
    "quality.SEAM_WIDTH": 5,
}

# 每個模板、每個 role 的 rotate（度）／translate（角色高度比例）關鍵影格最大絕對值，motion = 1
AMPLITUDE = {
    # v1.4.1 頭部擠壓伸展（expressive-motion）：scale 量的是倍率本身（1 為原比例），保護的是最大的放大倍率
    "IDLE": {("hip", "translate"): 0.02, ("head", "rotate"): 1.5, ("arm", "rotate"): 4, ("hair", "rotate"): 3,
             ("prop", "rotate"): 1, ("accessory", "rotate"): 1.5, ("head", "scale"): 1.01},
    "HAPPY": {("hip", "translate"): 0.115, ("body", "rotate"): 4, ("head", "rotate"): 10, ("arm", "rotate"): 135,
              ("leg", "rotate"): 12, ("arm_strum", "rotate"): 135, ("hair", "rotate"): 8, ("prop", "rotate"): 8,
              ("accessory", "rotate"): 5, ("head", "scale"): 1.03},
    # v1.4.0 新增（對照 bandicam 與 亡灵角色 的 sway 段，docs/motion/reference_analysis.md）
    "WALK": {("hip", "translate"): 0.025, ("leg", "rotate"): 12, ("hair", "rotate"): 8, ("head", "rotate"): 2},
    "SHAKE": {("body", "rotate"): 5, ("head", "rotate"): 9.5, ("hair", "rotate"): 7},
    "HAPPY_BUST": {("hip", "translate"): 0.0575, ("head", "rotate"): 10, ("arm", "rotate"): 135,
                   ("arm_strum", "rotate"): 135, ("hair", "rotate"): 8, ("prop", "rotate"): 8, ("accessory", "rotate"): 5,
                   ("head", "scale"): 1.03},
}


@pytest.mark.parametrize("name", FROZEN)
def test_frozen_threshold(name):
    module, attr, *key = name.split(".")
    value = getattr(importlib.import_module(f"character_to_spine.{module}"), attr)
    value = value[key[0]] if key else value
    assert value == FROZEN[name], f"凍結門檻 {name} 被改成 {value}（基準 {FROZEN[name]}）"


def _peak(keys_fn):
    # s（左右側）、a（循環方向）兩種正負號都算，取關鍵影格中時間以外的數值
    return max(abs(v) for s in (-1, 1) for a in (-1, 1) for k in keys_fn(s, a, 1.0) for v in k[1:])


@pytest.mark.parametrize("template", AMPLITUDE)
def test_animation_amplitude_not_below_v130(template):
    tpl = getattr(ab, template)
    for (role, channel), base in AMPLITUDE[template].items():
        assert channel in tpl.get(role, {}), f"{template}.{role}.{channel} 被移除"
        peak = _peak(tpl[role][channel])
        assert peak >= base - 1e-9, f"{template}.{role}.{channel} 幅度 {peak} 低於 v1.3.0 的 {base}"
