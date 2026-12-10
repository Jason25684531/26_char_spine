# 進階指令

> 何時讀：日常操作（SKILL.md 的表格）不夠用時：要分步執行、強制全部重做、換拆補圖引擎、用同角色參考圖、操作 Spine Editor，或要解釋補圖來源鏈。

## 分步執行

同一個工作目錄，後面的指令不必再帶圖片：

`c2s analyze <圖片>` → `c2s prepare` → `c2s rig` → `c2s animate --motion happy` → `c2s expose` → `c2s refine --motion happy` → `c2s validate` → `c2s preview`

- `c2s prepare` 會把圖層還原成草稿，之後一定要重跑 `c2s expose`（或直接 `c2s run <圖片> --resume`）。
- `c2s prepare --part <部件>`：強制重寫這個部件的圖層（其他圖層只在內容有變時才重寫）。
- `c2s animate --motion <全部動作>`：只重建 `animations.json`；`--motion` 要列出角色原有的全部動作，少列的會被移除。
- `c2s expose`：改了動畫之後單獨重算露出圈。
- `c2s refine --motion <全部動作>`：逐格檢查並自動修正動作幅度（最多 3 輪），結束時 export。
- `c2s validate`：重算 `validation_report.json`。和 `c2s check` 不同，它會寫入工作目錄。
- `c2s check --part <部件> --motion <動作>`：只看這些部件與相接的部件、這些動畫（快速驗證，結果標示 `mode: fast`，不能當交付驗收）；`--out <檔案>` 把結果另存到工作目錄外。

## 強制全部重做

`c2s run <圖片> --regenerate --no-cache`（`c2s expose` 也有）：每個階段都重做，不沿用任何快取或先前的結果。最終驗收或懷疑快取時用；平常用 `--resume`。

## 補圖來源鏈

被前面部件擋住的區域（臉後面的頭髮、吉他後面的身體）原圖沒有畫。`c2s run` 先把整個被遮區補成草稿（`expose/draft/`），動畫產生後逐格（30 fps 加全部關鍵影格）找出每個部件實際露出的像素，外加接縫餘量，得到露出圈（`masks/<部件>.exposed.png`）。圖層只留「原圖看得見的像素＋露出圈」，其餘透明。

露出圈的來源依序是：部件自己的邊緣往內延伸 → See-through 圖層（只看圈內）→ 左右成對部件（`_l`／`_r`）的鏡射 → 本機補圖模型 MI-GAN（`install.ps1 -Inpaint`）→ 使用者同意過時用 Codex 內建 `image_gen`（`c2s run` 的輸出 `needs_generation`，見 `references/generative-repair.md`）→ 人工補畫。前一個通過就不用後一個；每個部件試了什麼寫在 `repair_tasks.md`。由 MI-GAN 補上的部件，看預覽時特別注意那一圈：數值判定看不出補進了不相干的紋理。

`validate` 的 `exposure_scope` 為 FAIL 表示動畫或圖層順序在補圖之後改過，要重跑 `c2s run <圖片> --resume --regenerate`。

## 拆補圖引擎與同角色參考圖

- `--engine auto|legacy|seethrough`（`c2s run`、`c2s analyze`、`c2s prepare`）：預設 `auto`，本機裝了 See-through（`c2s doctor` 為 PASS）時，第一次處理一張圖會先做圖層分解（8 GB 顯卡約 10 分鐘，之後有快取），結果比原有引擎好的部件才採用。細節見 `references/seethrough.md`。
- `--reference <工作目錄>`（`c2s run`、`c2s prepare`，可重複）：同角色、已處理過的工作目錄；被遮住的部件以它看得見的像素對位補上，只在本機處理。

## 生成式補圖的選項

- `c2s consent <圖片>`：SKILL.md 流程第 4 步在全面授權下直接執行；使用者說不要上傳時不執行。部件只做 `c2s imagegen plan` 列出的。
- `c2s review <部件> --verdict … --note …`，以及 `c2s prepare` 的 `--begin`、`--generated`、`--prompt`、`--strategy`、`--from-reference`、`--rollback`、`--unavailable`：舊的整張圖流程，不在全面授權內，先問使用者。`--reopen`、`--reason` 用來重開次數用完的部件。流程見 `references/generative-repair.md`。

## Spine Editor 橋接（需要 Spine 3.8 授權）

本機沒有完整版 Spine（只有試用版或沒有安裝）時，這一節的指令回報 BLOCKED，只交付 Spine JSON＋Atlas，不要把 JSON 或 GIF 稱為 Spine 原始專案。

- 設定環境變數 `SPINE_EXE` 指向 `Spine.com`，或加 `--spine-exe <路徑>`：`c2s export` 會一併嘗試建立 `.spine`。
- `c2s spine import`：另存成 `spine/projects/character_vNNN.spine`，不覆蓋既有的版本。
- `c2s spine open`（`--project <檔案>` 指定版本）：開啟最新版本的專案。
- `c2s spine sync --part <部件>`：只替換該部件的 PNG（尺寸不變），上一版留在 `spine/history/`，加 `--restore` 還原。骨架或動畫的修改要重新 `c2s spine import`，使用者在舊版本手動改的關鍵影格需要人工搬過去。
