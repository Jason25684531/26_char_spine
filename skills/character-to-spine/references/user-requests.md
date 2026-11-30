# 使用者用一句話修改

> 何時讀：使用者不是要跑完整流程，而是用一句話要求局部修改、加動作、調幅度、只要拆補圖或操作 Spine 專案時。

- 「只要拆補圖」：`c2s analyze` → 寫 parts.json → `c2s prepare` → 生成式補圖（僅在使用者主動要求時，見 `references/generative-repair.md`）→ 回報圖層，不建骨架與動畫。
- 「重新補齊某個部件，其他保持不變」「修正右手的補圖」：只對那個部件做生成式補圖第 2～6 步（見 `references/generative-repair.md`；次數已用完時，使用者這句話就是重開的理由），再 `c2s run <圖片> --resume`。其他部件的圖層檔案不會改變。
- 「加一段走路」「原地踏步」：`c2s run <圖片> --resume --motion happy,walk`。「左右搖」「搖擺」：`--motion happy,shake`。動作變多，露出範圍會變大，可能多出要補的部件，照實回報。
- 「動作更活潑」「頭髮多擺一點」「Idle 小一點」：在 parts.json 寫 `motion_overrides`（見 `references/parts-format.md`），再 `c2s run`。回報調整前後的倍率；有破圖時照實說，不要自己把倍率改回去。
- 「頭不要變形」「彈性再多一點」：`motion_overrides` 的 `squash`（頭部擠壓伸展的倍率，0 為關閉、約 1.5 更有彈性），再 `c2s run <圖片> --resume`。
- 「輸出 Spine 動畫專案」：`c2s spine import`，會另存成 `spine/projects/character_vNNN.spine`，不覆蓋既有的版本。沒有完整版 Spine（試用版、找不到）時回報 BLOCKED，只交付 Spine JSON，不要把 JSON 或 GIF 稱為 Spine 原始專案。
- 「開啟 Spine 預覽」：`c2s spine open`（開最新版本的專案）。沒有專案時說明原因，改給 `preview/*.gif`（Python Simulation Preview）。
- 「只更新右手的圖」等只改圖片、尺寸不變的修改：改好圖層後 `c2s spine sync --part <部件>`，只替換該部件的 PNG（上一版保留在 `spine/history/`，`--restore` 可還原），Spine 會自動重新載入圖片。骨架或動畫的修改要重新 `c2s spine import` 產生新版本，使用者在舊版本手動改的關鍵影格需要人工搬過去，回報時要說明。
- 「檢查環境」或任何指令因環境失敗：`c2s doctor`。

修改後同樣要照 SKILL.md 第 7～8 步彙整、獨立驗收再回報。
