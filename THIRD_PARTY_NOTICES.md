# Character-to-Spine 第三方元件聲明（v1.5.2_v2）

這份文件列出隨 Assistant 安裝包與可攜版散布的第三方元件。授權全文在安裝資料夾的 `licenses\`，逐項說明見同一份交付中的 `LICENSES.md`；每次建置實際打包的版本清單由 `scripts/release/build_assistant.py` 寫在建置輸出的 `third_party_components.md`。

| 元件 | 授權 |
|---|---|
| Qt 6、PySide6 Essentials、Shiboken6 | LGPLv3（動態連結，可替換） |
| Qt 內含的第三方元件（zlib、FreeType、HarfBuzz、libpng、libjpeg-turbo、libtiff、libwebp、PCRE2 等） | 各元件授權，聲明檔在 `licenses\Qt-third-party\` |
| Python 3.12 與內附元件 | PSF License 與各元件授權 |
| numpy | BSD-3-Clause 等 |
| opencv-python | Apache-2.0 |
| Pillow | MIT-CMU |
| PyInstaller bootloader | GPLv2 或更新版本，附散布例外條款 |
| typing_extensions | PSF-2.0 |

建置期使用、不隨產品散布：Cython（Apache-2.0）、PyInstaller、Inno Setup。

不隨產品散布、由使用者自行取得：Esoteric Software 的 Skeleton Viewer 3.8.99 與其中的 Spine Runtimes（適用 Spine Runtimes License）、Java 執行環境、See-through 與 MI-GAN 的模型權重。

本交付是內部概念驗證（PoC），沒有取得商業散布授權；本專案自身的授權條款由權利人決定，這份文件不代表任何開源或商業授權聲明。
