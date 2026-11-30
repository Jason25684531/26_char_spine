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

## 四類常見要求（完成後都要讓 Viewer 顯示最新結果）

以 `hero.png`、部件 `hair_back` 為例；實際部件名稱以 `parts.json` 為準。Viewer 指令的細節見 `references/viewer.md`。

**(a)「將 hero.png 拆圖、補圖、建立骨架，生成 Idle 與 Happy，完成後直接在 Skeleton Viewer 顯示」**

1. `c2s doctor`：Java／Skeleton Viewer 為 BLOCKED 時先執行 `install.ps1 -Viewer`（見 `references/viewer.md`）。
2. `c2s analyze hero.png` → 照 SKILL.md 第 2 步寫 `hero.parts.json`。
3. `c2s run hero.png --resume --viewer`（Idle 一律包含，預設加 Happy）。看結果的 `steps.viewer.status`。
4. SKILL.md 第 4～8 步檢查、獨立驗收、回報。

**(b)「讓 Happy 的動作幅度增加 20%，保持原本角色外觀，並同步更新預覽」**

幅度由 `parts.json` 的 `motion_overrides` 決定（`tuning.json` 是 `c2s refine` 自動縮幅的結果，每次 refine 會重設，不要手改）。

1. 在工作目錄的 `output/hero/parts.json` 與圖片旁的 `hero.parts.json` 都把 `motion_overrides.happy.energy` 乘上 1.2（原本沒有就寫 `1.2`；已有 1.3 就寫 `1.56`）。兩邊一致，下次 `run` 才不會蓋回去。
2. `c2s animate --motion <原本全部動作，例如 happy>`（只重建 `animations.json`，不動圖片；`--motion` 要列出原本的全部動作，少列的會被移除）。
3. `c2s export` → `c2s validate` → `c2s viewer sync`。
4. 修改前後比對 `spine/images/*.png` 的 SHA-256 應完全相同。`validate` 的品質檢查項目會是 NOT_TESTED（animate 清掉了舊的品質報告），`exposure_scope` 會因動畫改變而 FAIL：照實回報「加大後露出範圍需要重算」；使用者同意重算時執行 `c2s run hero.png --resume --viewer`（只有露出圈的像素可能改變，原圖看得見的像素不變）。
5. 回報調整前後的倍率；有破圖照實說，不要自己改回去。
6. `c2s analyze hero.png`：把圖片旁改過的 `hero.parts.json` 同步回工作目錄。不做的話，下一次 `prepare`（例如接著做 (c)）會回結束碼 2，要求重跑 analyze。

每一步都要檢查結束碼，非 0 就停下處理，不可繼續 sync。

**(c)「只修正後髮破圖，不要重新製作其他部件，完成後更新 Viewer」**

1. 先記下 `spine/images/*.png` 的 SHA-256。
2. 依破圖原因擇一，只動 `hair_back`：
   - 範圍或 z 錯：改 `parts.json` 中 `hair_back` 那一筆，`c2s prepare --part hair_back`。
   - 有人工修好的圖：`c2s prepare --replace hair_back=<修好的.png>`。
   - 露出圈要重補：照 `references/generative-repair.md` 只對 `hair_back` 走一次（使用者同意雲端生圖時）。
3. `c2s expose` → `c2s export` → `c2s validate` → `c2s viewer sync`。
4. 再算一次 SHA-256：只有 `hair_back.png` 可以不同；其他部件變了要找原因並回報。

**(d)「檢查所有動畫是否有白縫、破洞、圖層錯位、跳動或異常，修正後重新驗收」**

1. `c2s refine --motion <原本全部動作>`（逐格檢查，結束時 export）→ `c2s validate` → `c2s viewer validate` → `python "<SKILL_DIR>/scripts/summary.py" output/hero`。
2. 對照 `quality/quality_report.json` 的 `unresolved`、`validation_report.json` 的 `seams`（白縫）、`exposure_scope`／`needs_manual`（破洞）、`layer_cleanliness`，並親眼看 `report/visual_check.png`、`preview/*.gif` 與 Viewer 畫面。
3. 能自行修的照 SKILL.md 第 5～6 步改（`z`、相鄰部件重疊、pivot、`--replace`），然後 `c2s run hero.png --resume --viewer`；不能自行修的列入人工清單。
4. 重跑第 1 步重新驗收，再照 SKILL.md 第 7 步獨立驗收。回報每段動畫的狀態與無法自行解決的項目。

修改後同樣要照 SKILL.md 第 7～8 步彙整、獨立驗收再回報；Viewer 開著時最後一定 `c2s viewer sync`。
