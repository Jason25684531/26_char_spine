"""本機補圖模型（MI-GAN，Picsart AI Research，程式與權重皆 MIT；docs/acceptance/v1.4.1/LICENSES.md）的執行器。

和 See-through 一樣裝在主套件之外（install.ps1 -Inpaint），以子程序執行，主套件不需要 onnxruntime。
位置（C2S_INPAINT 可改向）：<home>/venv、<home>/run.py（skills/character-to-spine/scripts/inpaint_run.py 的複本）、
<home>/migan_pipeline_v2.onnx。只用 CPU；角色圖片只在本機處理。
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from . import C2SError

MODEL = "migan_pipeline_v2.onnx"
# 官方 README 指向的 ONNX pipeline（huggingface andraniksargsyan/migan，revision 406830d），install.ps1 下載後核對
MODEL_SHA256 = "6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b"
TIMEOUT = 600


def home():
    return Path(os.environ.get("C2S_INPAINT") or
                Path(os.environ.get("LOCALAPPDATA", Path.home())) / "character-to-spine" / "inpaint")


def python_exe(h):
    return h / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def missing(h=None):
    """沒裝好的項目（空清單＝可以用）。"""
    h = h or home()
    return [str(p) for p in (python_exe(h), h / "run.py", h / MODEL) if not p.exists()]


def repair(rgb, unknown):
    """與 providers.REPAIR_PROVIDERS 相同的介面：unknown 的像素由模型補上，其餘原樣。"""
    h = home()
    if missing(h):
        raise C2SError(f"本機補圖模型未安裝（缺 {', '.join(missing(h))}）。請執行 Skill 資料夾內的 install.ps1 -Inpaint")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        Image.fromarray(np.ascontiguousarray(rgb)).save(tmp / "image.png")
        Image.fromarray(unknown.astype(np.uint8) * 255).save(tmp / "mask.png")
        # -I：不從目前目錄或環境變數載入模組，獨立環境只用自己裝的套件
        try:
            r = subprocess.run([str(python_exe(h)), "-I", str(h / "run.py"), "--model", str(h / MODEL), "--image", str(tmp / "image.png"),
                                "--mask", str(tmp / "mask.png"), "--out", str(tmp / "out.png")],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT)
        except (subprocess.TimeoutExpired, OSError) as e:  # 卡住或啟動不了：當成這個來源失敗，補圖鏈接著試下一個
            raise C2SError(f"本機補圖模型無法執行：{e}") from e
        if r.returncode or not (tmp / "out.png").exists():
            raise C2SError(f"本機補圖模型執行失敗（exit {r.returncode}）：{(r.stdout + r.stderr)[-600:]}")
        out = np.array(Image.open(tmp / "out.png").convert("RGB"))
    if out.shape != rgb.shape:
        raise C2SError(f"本機補圖模型的輸出尺寸 {out.shape} 與輸入 {rgb.shape} 不同")
    return np.where(unknown[..., None], out, rgb)
