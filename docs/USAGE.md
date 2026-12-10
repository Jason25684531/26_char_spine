# `c2s` 指令列參考

這份給從原始碼執行、或直接用指令列的人。APP 的操作、Skill 的安裝與一句話對應的指令、Codex 產圖的步驟與已知限制，寫在使用手冊 [USER_GUIDE.md](USER_GUIDE.md)。系統怎麼運作寫在 [ARCHITECTURE_INTERNAL.md](ARCHITECTURE_INTERNAL.md)。

`c2s` 的子命令與選項以 `src/character_to_spine/cli.py` 為準，`c2s <子命令> --help` 會列出該子命令的全部選項。

## 1. 從原始碼安裝

| 需求 | 說明 |
|---|---|
| 作業系統 | Windows 10 或 11 |
| Python | 3.11 以上 |
| 選用 | NVIDIA 顯卡 8 GB 以上（本機圖層分解 See-through）、本機補圖模型 MI-GAN（只用 CPU）、Java 與官方 Skeleton Viewer 3.8.99、已登入的 Codex（產圖）、完整版 Spine（建立 `.spine`） |

```powershell
.venv\Scripts\python.exe -m pip install -e ".[build,assistant,dev]"
.venv\Scripts\c2s.exe doctor
```

`c2s doctor` 每一項回報 PASS、FAIL、BLOCKED 或 NOT_TESTED，並寫出處理方式。

要從原始碼安裝 Skill，先組出安裝包再執行裡面的 `install.ps1`：

```powershell
.venv\Scripts\python.exe scripts\release\build_skill.py
powershell -ExecutionPolicy Bypass -File dist\character-to-spine\install.ps1
```

Skill 不含核心。它的啟動器只從 `C2S_CLI`、安裝檔登記的 `cli.json`、交付資料夾的可攜版找 `c2s`。開發時把 `C2S_CLI` 設成 `python -m character_to_spine.cli`。`install.ps1` 的選項見使用手冊第 14 節。

## 2. 一條指令跑完

```powershell
c2s run hero.png --resume            # 加 --viewer：完成後在官方 Skeleton Viewer 顯示
```

| 階段 | 做什麼 | 主要輸出 |
|---|---|---|
| analyze | 去背、檢查部件描述 | `analysis.json`、`grid_overlay.png` |
| prepare | 拆圖、清理雜訊、把被遮區補成草稿 | `layers/`、`masks/`、`metadata.json` |
| rig | 建立骨架 | `rig.json` |
| animate | 產生動畫 | `animations.json` |
| expose | 只保留動畫會露出的那一圈 | `masks/<部件>.exposed.png`、`expose/` |
| refine | 逐格品質檢查、必要時調整幅度、匯出 Spine 3.8.99 JSON 與 Atlas | `quality/`、`spine/` |
| validate | 驗收 | `validation_report.json` |
| preview、report | Python 模擬預覽與檢查圖 | `preview/`、`report/` |

- 第一次沒有 `hero.parts.json` 時會停在 analyze，結束碼 2。照 `skills/character-to-spine/references/parts-format.md` 寫好部件描述後再跑一次。用 Skill 時這一步由 Agent 做。
- `--resume`：跳過輸入沒變、輸出還在的階段。被中斷後用同一條指令接續。
- `-w <資料夾>`：指定工作目錄，預設 `output/<圖片檔名>`。
- `--quality high`：High Quality 重建。
- 已有成果的工作目錄，`c2s run` 會拒絕並列出各操作該用的指令。要整個重做加 `--regenerate`，它先備份到 `backups/<時間>/`。

日常操作（調參數、換部件、Mesh、檢查、還原、匯出、產圖）每種一條固定指令，對照表在使用手冊第 14 節。

| 結束碼 | 意思 |
|---|---|
| 0 | 跑完了。仍要看 `validation_report.json` |
| 1 | 失敗，看工作目錄的 `c2s_error.log` |
| 2 | 還缺資料、要你做決定，或還沒有檢查結果 |
| 3 | 這張圖超出支援範圍 |
| 4 | 這個角色正被 APP 或另一個 `c2s` 寫入，沒有改任何檔案 |

### Skeleton Viewer

```powershell
c2s viewer open              # 開啟並載入目前的角色
c2s viewer sync              # 改了動畫或圖片後同步（--restore 回到上一版）
c2s viewer validate          # 檢查 3.8 JSON、Atlas、貼圖頁
c2s viewer close
```

結束碼：0 PASS、1 FAIL、2 BLOCKED。輸出固定是 Spine 3.8.99。說明見 `skills/character-to-spine/references/viewer.md`。

### 動作

```powershell
c2s run hero.png --resume --regenerate --motion happy,walk
```

| 動作 | 內容 | 半身角色 |
|---|---|---|
| `idle` | 呼吸起伏。一律包含 | 可以 |
| `happy` | 下蹲、跳起、彈跳 | 可以，改成往下彈，不跳躍 |
| `walk` | 原地踏步，兩腳交替，手上的東西鎖在身上 | 不適用 |
| `shake` | 上半身與頭左右搖擺，腳留在原地 | 不適用 |

動作越多，會露出的範圍越大，要補的也越多。

## 3. 看結果

| 先看 | 看什麼 |
|---|---|
| `validation_report.json` | 每個檢查項目的狀態 |
| `preview/*.gif` | Python 模擬預覽。用正常速度連續看三個循環：有沒有破洞、白縫、跳動 |
| `layer_preview.png` | 原圖、圖層重組、部件外框三欄：切得對不對 |
| `layers/*.png` | 每個部件單獨看：邊緣乾不乾淨 |
| `repair_tasks.md` | 哪些部件補得不可靠、哪些要人工補 |
| `quality/quality_report.json` | 逐格品質檢查、純度缺陷、空圖層與離體區塊 |

`repair_tasks.md` 開頭會寫「補圖只對這些動畫有效」。加動作或改圖層順序後要重算。

## 4. 被擋住的部分怎麼補

prepare 先用 See-through 圖層補整個被遮區（有安裝時），補不好的部件先用邊緣延伸當草稿。expose 算出動畫會露出的那一圈後，依序嘗試下面的來源，前一個通過就不會用到後一個。沒裝、沒有素材或沒有許可的來源跳過並記下原因。

| 順序 | 來源 | 什麼時候能用 | 要不要上傳圖片 |
|---|---|---|---|
| 1 | 部件自己的邊緣往內延伸 | 一律 | 不用 |
| 2 | See-through 圖層，只取圈內 | 有 See-through 結果 | 不用 |
| 3 | 左右成對部件（`_l`、`_r`）的另一邊鏡射過來 | 另一邊對應的地方在原圖看得見、對得上 | 不用 |
| 4 | 本機補圖模型 MI-GAN | 有安裝（`install.ps1 -Inpaint`） | 不用 |
| 5 | Codex 內建 `image_gen` | 你同意過、次數沒用完；由 Agent 執行 | 要 |
| 6 | 人工補畫 | 以上都沒通過、而且動畫中露出超過門檻 | 不用 |

每個部件試過哪些來源、量測與結果寫在 `metadata.json` 的 `exposed.sources`，也列在 `repair_tasks.md` 與人工素材包的 README。本機模型補的圈數值通過，不代表看起來對，交付前要看預覽。

道具與後方頭髮的產圖用 `c2s imagegen plan`、`prepare`、`run`、`apply`，步驟見使用手冊第 14 節。舊的整張圖產圖流程（`c2s prepare --begin`、`--generated`、`--unavailable`）不在使用者的全面授權範圍內，要另外同意，細節見 `skills/character-to-spine/references/generative-repair.md`。

### 人工補畫

`manual/<部件>/` 是素材包：

| 檔案 | 內容 |
|---|---|
| `source_crop.png` | 原圖裁切 |
| `visible.png` | 這個部件看得見的像素，不要改 |
| `repair_mask.png` | 白色是要畫的範圍，只有動畫會露出的那一圈 |
| `amodal_outline.png` | 綠線是推得的完整輪廓，紅色是要畫的範圍 |
| `best_candidate.png` | 目前最好的草稿，可以當底稿 |
| `README.md` | 座標與放回指令 |

畫好後：

```powershell
c2s prepare -w <工作目錄> --replace body=fixed_body.png
```

已完成的專案只改寫這個部件並重新輸出。人工補的圖層不會被裁切。

## 5. 常見問題

| 現象 | 原因與處理 |
|---|---|
| `exposure_scope` 是 FAIL | 補圖之後動畫或圖層順序改過。重跑 `c2s run <圖片> --resume` |
| `layer_cleanliness` 是 FAIL | 訊息會指出部件與項目，例如空圖層。多半是 `parts.json` 的範圍把別的部件包進來，修正範圍後重跑 |
| `manual_repairs` 是 BLOCKED | 有部件要人工補畫，見 `repair_tasks.md`。原因裡若寫「把某根骨頭的幅度降到約 ×N 就不會露出」，可以選擇降幅度而不補畫（`parts.json` 的 `motion_overrides`） |
| `visual_review` 是 NOT_TESTED | See-through 或生成式補圖還沒有人看過。開 `visual_review/<部件>.png` 後執行 `c2s review` |
| `spine_import` 是 BLOCKED | 沒有完整版 Spine。設定環境變數 `SPINE_EXE` 指向 `Spine.com` 後重跑 |
| 回報「可用記憶體不足」 | See-through 需要記憶體。關掉其他程式後重跑，或加 `--engine legacy` 不用 See-through |
| Walk、Shake 沒有產生 | 半身角色不適用，結果的 `not_applicable` 會列出 |
| 換電腦 | 帶走圖片、`<圖名>.parts.json`、`<圖名>.overrides/`。`output/` 可以重建；See-through 的快取在 `%LOCALAPPDATA%`，沒帶走會重新分解 |

## 6. 開發者工具

```powershell
.venv\Scripts\python.exe scripts\release\run_tests.py --name dev --resume
.venv\Scripts\python.exe scripts\release\check_layout.py
.venv\Scripts\python.exe scripts\release\batch.py --config <batch.json> --out output\<版本>\acceptance
.venv\Scripts\python.exe scripts\release\art_scorecard.py <角色根資料夾> --out <檔名.json> [--review <REVIEW.json>]
.venv\Scripts\python.exe scripts\release\art_scorecard.py --compare <舊根資料夾> <新根資料夾> --out <檔名.json>
.venv\Scripts\python.exe scripts\dev\md_to_pdf.py docs\USER_GUIDE.md
.venv\Scripts\python.exe scripts\dev\doc_diagrams.py docs\img\v1.5.2_v2
```

建置、發布包稽核與交付組裝的指令在 [ARCHITECTURE_INTERNAL.md](ARCHITECTURE_INTERNAL.md) 第 18 節。

| 腳本 | 產出 |
|---|---|
| `scripts/release/run_tests.py` | 一個測試檔一批的回歸，檢查點在 `output/test_runs/<名稱>.json`，`--resume` 接續 |
| `scripts/release/check_layout.py` | 目錄規範、沒有引用的腳本、現行文件裡不存在的路徑（規則見 [CONVENTIONS.md](CONVENTIONS.md)） |
| `scripts/release/batch.py` | 依設定檔批次處理多張圖，記憶體不足時延後重試，中斷後重跑只處理沒完成的圖 |
| `scripts/release/art_scorecard.py` | 美術計分表：逐圖層的不透明像素、離體區塊、硬邊比例，並與審查判定並列；比較模式比較兩個版本，有項目變壞時結束碼 1 |
| `scripts/release/incremental_gate.py` | 增量更新與全部重算的輸出逐位元比對 |
| `scripts/release/perf.py` | 各階段耗時量測，優化前後用同一支 |
| `scripts/release/package_deliverables.py` | 舊版的發佈資料夾打包（`Character-to-Spine-Deliverables-v<版本>/`）。打包前先刪掉 `dist/` 的舊 zip（K-84） |
| `scripts/dev/noise_survey.py` | 每個圖層的雜訊量測 |
| `scripts/dev/motion_compare.py` | 成品動畫對參考影片的逐項比對與並排影片 |
| `scripts/dev/seam_survey.py` | 部件交界細縫的量測與標出細縫的影格 |
| `scripts/dev/md_to_pdf.py` | Markdown 轉 PDF。支援圖說、並排圖與長條圖，不支援巢狀清單與 Mermaid |
| `scripts/dev/doc_diagrams.py` | 架構說明與使用手冊用的流程圖 PNG |
| `scripts/dev/diagnose_candidates.py` | 補圖候選的快取診斷 |
