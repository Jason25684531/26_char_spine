"""同角色參考圖對位：把另一張同角色圖裡「看得見」的同名部件，對位到這張圖的部件上，當成補圖候選。

只取參考圖的原圖像素（參考工作目錄 masks/<部件>.visible.png 範圍內），不取參考圖自己補出來的內容。
對位只用相似變換（平移、旋轉、等比縮放）；姿勢不同到相似變換對不上時拒絕，交給下一種方法（design.md D6）。
候選之後仍走融合判定（fusion.judge 的凍結門檻）與目視判定。
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import load_json
from .fusion import VISIBLE_MAE_MAX

RATIO = 0.75         # Lowe 比值檢定：最近與次近的特徵距離比低於這個值才算對應
MIN_INLIERS = 12     # 相似變換的 RANSAC 內點至少這麼多，否則視為對不上
RANSAC_PX = 3.0      # 內點的重投影誤差上限（px）
SCALE_RANGE = (0.5, 2.0)  # 兩張圖的部件大小差超過這個範圍，多半是對錯了
CONTOUR_MIN = 0.6    # 對位後，這張圖部件看得見的實心像素有這個比例被參考部件蓋到
SHARP_MIN = 0.8      # 材質：對位後的參考部件，紋理清晰度（梯度強度）至少是這張圖同一處的這個比例。合成資料校準：
                     # 正確對位 0.92～0.95，模糊 σ1.5 為 0.76、σ2 為 0.68


def _gray(rgba):
    a = rgba[..., 3:4].astype(np.float32) / 255
    return (cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2GRAY)[..., None] * a + 128 * (1 - a))[..., 0].astype(np.uint8)


def similarity(cur_rgba, cur_mask, ref_rgba, ref_mask):
    """參考圖 → 這張圖的 2x3 相似變換，與內點數。對不上回傳 (None, 內點數)。"""
    sift = cv2.SIFT_create()
    k1, d1 = sift.detectAndCompute(_gray(ref_rgba), ref_mask.astype(np.uint8) * 255)
    k2, d2 = sift.detectAndCompute(_gray(cur_rgba), cur_mask.astype(np.uint8) * 255)
    if d1 is None or d2 is None or len(k1) < 2 or len(k2) < 2:
        return None, 0
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(d1, d2, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < RATIO * n.distance]
    if len(good) < MIN_INLIERS:
        return None, len(good)
    src = np.float32([k1[m.queryIdx].pt for m in good])
    dst = np.float32([k2[m.trainIdx].pt for m in good])
    M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=RANSAC_PX, maxIters=5000,
                                         confidence=0.995)
    n = int(inl.sum()) if inl is not None else 0
    if M is None or n < MIN_INLIERS:
        return None, n
    scale = float(np.hypot(M[0, 0], M[1, 0]))
    if not SCALE_RANGE[0] <= scale <= SCALE_RANGE[1]:
        return None, n
    return M, n


def candidate(cur_rgba, cur_vis, ref_rgba, ref_vis_alpha):
    """回傳 (與這張圖同尺寸的 RGBA 候選或 None, 量測)。cur_vis：這張圖部件看得見的範圍（bool）；
    ref_vis_alpha：參考圖同名部件看得見的範圍（uint8，保留半透明邊緣）。"""
    ref_vis = ref_vis_alpha > 0
    M, inliers = similarity(cur_rgba, cur_vis, ref_rgba, ref_vis)
    m = {"inliers": inliers}
    if M is None:
        m["reason"] = f"相似變換對不上（內點 {inliers} < {MIN_INLIERS}，或縮放超出範圍）"
        return None, m
    h, w = cur_rgba.shape[:2]
    part = ref_rgba.copy()
    part[..., 3] = np.minimum(ref_rgba[..., 3], ref_vis_alpha)
    warped = cv2.warpAffine(part, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    op = warped[..., 3] > 128
    solid = cur_vis & (cur_rgba[..., 3] > 200)
    both = solid & op
    m.update(scale=round(float(np.hypot(M[0, 0], M[1, 0])), 4), angle=round(float(np.degrees(np.arctan2(M[1, 0], M[0, 0]))), 2),
             shift=[round(float(M[0, 2]), 1), round(float(M[1, 2]), 1)])
    m["contour"] = round(float(both.sum()) / max(1, int(solid.sum())), 4)
    err = np.abs(warped[..., :3].astype(np.float32) - cur_rgba[..., :3]).mean(-1) / 255
    m["appearance"] = round(float(err[both].mean()), 4) if both.any() else 1.0
    m["material"] = round(_sharpness(warped, both) / max(_sharpness(cur_rgba, both), 1e-6), 4) if both.any() else 0.0
    reasons = []
    if m["appearance"] > VISIBLE_MAE_MAX:
        reasons.append(f"原貌：看得見的像素對位後誤差 {m['appearance']} > {VISIBLE_MAE_MAX}")
    if m["contour"] < CONTOUR_MIN:
        reasons.append(f"輪廓：參考部件只蓋到 {m['contour']:.0%} 看得見的像素（< {CONTOUR_MIN:.0%}）")
    if m["material"] < SHARP_MIN:
        reasons.append(f"材質：補進來的紋理清晰度只有看得見區域的 {m['material']:.0%}（< {SHARP_MIN:.0%}，放大或模糊）")
    if reasons:
        m["reason"] = "；".join(reasons)
        return None, m
    return warped, m


def _sharpness(rgba, where):
    """where 內（往內縮 2px，避開與透明區的邊界）的平均梯度強度。先輕度平滑：只看得出模糊，不受縮放插值影響。"""
    inner = cv2.erode(where.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    if inner.sum() < 30:
        return 0.0
    g = cv2.GaussianBlur(cv2.cvtColor(np.ascontiguousarray(rgba[..., :3]), cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 1.0)
    return float(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))[inner].mean())


def load_reference(ref_wd, name):
    """參考工作目錄裡同名部件看得見的像素：(原圖 RGBA, 可見 alpha) 或 None（沒有這個部件或沒有遮罩）。"""
    ref_wd = Path(ref_wd)
    vis = ref_wd / "masks" / f"{name}.visible.png"
    src = ref_wd / "source_rgba.png"
    if not vis.exists() or not src.exists():
        return None
    alpha = np.array(Image.open(vis).convert("L"))
    if not (alpha > 0).any():
        return None
    return np.array(Image.open(src).convert("RGBA")), alpha


def describe(ref_wd):
    """參考工作目錄的原始圖片（寫入來源紀錄）。"""
    meta = Path(ref_wd) / "metadata.json"
    return (load_json(meta).get("image") if meta.exists() else None) or str(ref_wd)
