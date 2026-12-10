# Character-to-Spine 第三方元件授權（v1.5.2_v2）

本文件隨 Assistant 安裝在 `<安裝資料夾>\licenses\LICENSES.md`，也放在發佈資料夾的根目錄。

## 隨程式散布的元件（Assistant 安裝包與可攜版）

授權全文在安裝資料夾的 `licenses\`，清單見同資料夾的 `INDEX.txt`。這些檔案由 `scripts/release/build_assistant.py` 在建置時從建置環境收集，不是手打的。

| 元件 | 授權 | 全文 |
|---|---|---|
| Qt 6、PySide6 Essentials、Shiboken6 | LGPLv3（使用的選項；另可選 GPLv2／GPLv3 或 Qt 商業授權） | `LGPL-3.0.txt`、它引用的 `GPL-3.0.txt`；PySide6 wheel 附的 `LicenseRef-Qt-Commercial.txt` |
| Qt DLL 內含的第三方元件（zlib、FreeType、HarfBuzz、libpng、libjpeg-turbo、libtiff、libwebp、PCRE2 等）、`opengl32sw.dll`（Mesa llvmpipe 與 LLVM） | 各元件自己的授權（MIT、BSD、Zlib、FTL、IJG、Apache-2.0、CC0-1.0、NCSA 等） | `Qt-third-party\`，清單、版本、著作權行與收錄理由見 `Qt-third-party\NOTICE.md` |
| Python 3.12 與它內附的元件（OpenSSL、libffi、zlib、expat 等） | PSF License 與各元件的授權 | `Python-LICENSE.txt` |
| numpy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | `numpy-<版本>\` |
| opencv-python | Apache-2.0；內附第三方元件見 `LICENSE-3RD-PARTY.txt` | `opencv-python-<版本>\` |
| Pillow | MIT-CMU | `pillow-<版本>\` |
| PyInstaller bootloader | GPLv2 或更新版本，附允許散布以它建置之程式的例外條款 | `pyinstaller-<版本>\` |
| typing_extensions 4.16.0 | PSF-2.0 | `typing_extensions-<版本>\` |

Qt 以動態連結的 DLL 放在 `_internal\PySide6\`，使用者可以換成自己編譯的相容版本（LGPLv3 第 4 節）。

PySide6 的 wheel 沒有附 Qt 內部第三方元件的聲明檔，`Qt-third-party\` 由 `packaging/collect_qt_notices.py` 從 Qt 6.12.0 官方原始碼的 `qt_attribution.json` 與它們指到的授權檔收集（原樣內容），Mesa 與 LLVM 的授權取自各自專案在 `opengl32sw.dll` 內版本的原始碼。哪些元件編進了隨附的 DLL 是依 Qt 的說明與對 DLL 的檢查所做的判斷，理由逐項寫在 `NOTICE.md`；無法確認的也一併附上。Qt 官方的清單：https://doc.qt.io/qt-6/licenses-used-in-qt.html。

依 FreeType License 與 IJG License 的要求：

- Portions of this software are copyright © 2026 The FreeType Project (www.freetype.org).  All rights reserved.（本軟體部分基於 FreeType Team 的成果，FreeType 2.14.3）
- This software is based in part on the work of the Independent JPEG Group.（libjpeg-turbo 3.2.0，用在 Qt 的 JPEG 與 TIFF 外掛）

## 建置期相依（不隨產品散布）

下列工具只在建置機上使用，**不**包含在安裝包、可攜版或 Skill 中，產物裡也沒有它們的程式碼。

| 元件 | 版本 | 授權 | 用途 | 來源 |
|---|---|---|---|---|
| Cython | 3.3.2 | Apache-2.0 | 把 `character_to_spine` 專有核心編成原生 `.pyd`（`scripts/release/build_core.py`） | PyPI `Cython`（https://pypi.org/project/Cython/） |
| PyInstaller | 建置機安裝版本 | GPLv2＋散布例外（bootloader 隨產品，見下方隨包清單） | 打包 APP 與 CLI onedir | PyPI `pyinstaller` |
| MSVC Build Tools（VS 2022） | 14.4x | Microsoft 專有（免費） | Cython 產生的 C 以 `cl.exe` 編成 `.pyd` | Microsoft 官方 |

Cython 產生的 `.c` 與編譯中間檔只在建置機，`build_core.py` 編完即刪除；發布包稽核（`scripts/release/audit_package.py`）會確認產物不含 `.c`、`.pdb` 與專有核心的 `.py`／`.pyc`。

## 不隨包散布、由使用者自行取得的元件

安裝包與 Skill 安裝包都**不含**下列元件。需要時由使用者在自己的電腦上，從官方網址下載並核對 SHA-256（Assistant 的「環境設定」或 Skill 的 `install.ps1`）。

| 元件 | 從哪裡取得 | 授權 |
|---|---|---|
| Spine Skeleton Viewer 3.8.99（Esoteric Software） | https://esotericsoftware.com/files/sv/skeletonViewer-3.8.99.jar（下載頁 https://esotericsoftware.com/spine-skeleton-viewer），SHA-256 `754b7d396ede3d7bba2daf898e601e31e9f6d4b89a8eec75410c0b07c4cddeea` | Esoteric Software 的軟體，官方免費提供下載；內含的 Spine Runtimes 適用 Spine Runtimes License（https://esotericsoftware.com/spine-runtimes-license）。本專案只在本機呼叫，不重新散布 |
| Java（Eclipse Temurin 17 JRE） | 機器上已有 Java 時沿用；否則下載 https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip，SHA-256 `739d8f2fd286dc2736d55cc8c9260980baefd275ad48cda242335bb0f08e0795` | GPLv2 with Classpath Exception |
| MI-GAN 本機補圖模型 `migan_pipeline_v2.onnx` | `install.ps1 -Inpaint` 從 https://huggingface.co/andraniksargsyan/migan（固定 revision `406830d`）下載，SHA-256 `6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b` | 程式與權重皆 MIT（Picsart AI Research） |
| See-through 程式與模型權重（LayerDiff 3D、Marigold 等） | `install.ps1 -SeeThrough` 從 https://github.com/shitagaki-lab/see-through 取得，權重在第一次分解時下載 | 程式 Apache-2.0；權重為 Open RAIL 系列，細節見 Skill 的 `references/seethrough-licenses.md` |
| Spine Editor | 本專案不散布、不安裝；`.spine` 專案的建立與編輯需要使用者自己的 Spine 3.8 授權 | Esoteric Software 商業授權 |

## 原則

- 唯一隨包的 `.jar` 是本專案自己的取樣器 `spine38-sampler.jar`，只含本專案程式；執行時連結使用者自行取得的 Viewer jar。
- 建置腳本會掃描安裝內容：出現第三方 jar、Java、模型權重、金鑰或開發機路徑就失敗。
- 建置腳本會核對授權：有 Qt DLL 沒在 `Qt-third-party\` 判斷過、有隨附的套件沒列在本文件，或套件沒有授權檔，就失敗。
- 不隨包給 Qt 用的 OpenSSL（`libssl-3-x64.dll`、`libcrypto-3-x64.dll`）：建置時排除，出現就失敗。Python 自己的 `libssl-3.dll`、`libcrypto-3.dll` 隨 Python 散布，見 `Python-LICENSE.txt`。
