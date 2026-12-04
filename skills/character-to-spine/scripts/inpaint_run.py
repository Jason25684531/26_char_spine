"""本機補圖模型（MI-GAN 的 ONNX pipeline）的執行腳本。install.ps1 -Inpaint 把它複製成 <C2S_INPAINT>/run.py，
c2s 以那個獨立環境的 Python 子程序呼叫；只依賴 onnxruntime、numpy、Pillow，不載入 c2s。

python run.py --model migan_pipeline_v2.onnx --image in.png --mask mask.png --out out.png
mask：白＝要補的像素。輸出與輸入同尺寸的 RGB PNG，已知像素由模型原樣貼回。
"""
import argparse

import numpy as np
import onnxruntime as ort
from PIL import Image


def main():
    ap = argparse.ArgumentParser()
    for flag in ("--model", "--image", "--mask", "--out"):
        ap.add_argument(flag, required=True)
    a = ap.parse_args()
    rgb = np.array(Image.open(a.image).convert("RGB"))
    hole = np.array(Image.open(a.mask).convert("L")) > 127
    session = ort.InferenceSession(a.model, providers=["CPUExecutionProvider"])
    # 官方 pipeline 的遮罩語意與 c2s 相反：255＝已知、0＝要補（MI-GAN README「For Developers」）
    image, mask = (i.name for i in session.get_inputs())
    out = session.run(None, {image: rgb.transpose(2, 0, 1)[None], mask: np.where(hole, 0, 255).astype(np.uint8)[None, None]})[0]
    Image.fromarray(out[0].transpose(1, 2, 0).astype(np.uint8)).save(a.out)


if __name__ == "__main__":
    main()
