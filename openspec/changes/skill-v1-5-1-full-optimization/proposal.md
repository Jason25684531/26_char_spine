## Why

v1.5.0 與 v1.5.1 目前都停在 Release Candidate。擋住正式版的原因是實測出來的，不是文件問題：

- 命令列、Agent 與 Assistant 沒有共用專案鎖，同時操作同一個專案時，Assistant 的失敗還原會蓋掉對方剛寫的檔案。
- 「只修一個部件」實際上會改到其他部件的補圖圈（自然語言驗收 (c) FAIL）。
- 調一次參數要等 29～79 秒，約九成時間花在重算露出範圍；每拖一次滑桿就同步一次。
- 獨立 UI 審查判定「不建議交給美術」：同步中不知道在等什麼、畫面出現命令列指令、品質結果是工程用語。
- 七個重點角色仍有已知美術缺陷（袖口分離、辮子碎片、合成角色身體接縫、Walk 像原地搖擺）。
- v1.5.1 的 Skill 沒有更新也沒有打包；v1.5.1 的程式沒有跑過完整回歸；安裝包沒有附 Qt／PySide6 授權全文。
- 兩份舊提案共 19 個 CRITICAL 未結。

這一輪把以上全部收斂成一份完整的 v1.5.1，並先清掉死碼與過度設計，再在較簡單的基礎上加東西。

## What Changes

- **清理（先做）**：依全專案稽核結果刪除沒有引用的程式、腳本、文件與 4.x 專用輸出路徑；每一項刪除前有引用檢查，刪除後跑回歸。
- **共用專案鎖**：鎖放進核心，CLI 的寫入指令、Assistant、Agent 透過 CLI 的操作都拿同一把；行程當掉時鎖自動釋放。
- **局部補圖真正隔離**：預設只寫指定部件；先算出會受影響的其他部件並回報，使用者明確選擇擴大時才跨部件寫入。
- **唯讀品質檢查**：品質檢查與自動修正分開，檢查不寫任何專案檔。
- **增量更新與快取**：以輸入內容雜湊＋參數＋演算法版本決定哪些階段要重做；純速度調整只改時間；露出範圍、補圖、貼圖打包沒變就不重做。
- **批次同步**：滑桿只改暫存值，按「套用參數並同步 Viewer」才執行一次；另有選用的自動同步（停手 1.5 秒）。狀態分 Pending／Processing／Applied／Failed。
- **AI 解析快取與呼叫成本**：同一張圖、同樣條件直接讀已驗證的解析結果；提供手動重新解析；指定 Provider 後不會改送另一家。
- **以缺陷為中心的回修**：結構化缺陷清單、依根因只重跑必要階段、同根因合併一次修、快速驗證與完整驗收分開、回修紀錄與預算。
- **Assistant UI**：進度區（階段、已等秒數、取消、重試）、AI Provider 設定頁、白話錯誤訊息、工程資訊收進進階紀錄。
- **美術修復**：七個重點角色逐一修復並重新產出資產；Walk 要有可辨識的踏步與重心轉移；04～06 作回歸。
- **精簡匯出與參數**：新增單一的交付匯出，只留美術接手與驗收要用的檔案（Spine 檔、分層 PNG、原圖、動畫預覽、總覽圖、一份白話驗收摘要）；CLI 移除無作用的選項，SKILL.md 只列日常指令，進階選項移到參考文件。工作目錄內部的中間檔位置不變。
- **Skill、打包、文件、驗收**：更新並打包 v1.5.1 Skill；重建 Setup.exe 與可攜版並附授權全文；三份 PDF；效能報告；完整回歸與所有 Gate 都對同一個最終 commit 執行；依規定的資料夾結構組成最終交付包。
- **承接舊提案**：`skill-v1-5-0-spine38-viewer` 與 `skill-v1-5-1-desktop-assistant` 未完成的工項全部列入本提案的 tasks，不另外追蹤。

不做：Mesh、IK、表情變化、Spine 4.x 雙版本輸出、常駐模型服務（除非實測證明有明顯效益）、Spine Editor 原生 .spine 驗收（無授權，維持 BLOCKED）。

## Capabilities

### New Capabilities
- `architecture-cleanup`: 死碼與死檔清除的規則、共用核心的邊界、4.x 輸出封存。
- `project-lock`: 跨行程的專案寫入鎖與交易範圍。
- `partial-repair-isolation`: 局部補圖的影響範圍計算與預設不跨部件寫入。
- `readonly-validation`: 不寫檔的品質檢查，以及快速驗證與完整驗收兩種模式。
- `incremental-update`: 階段相依、Dirty State、各種快取與失效條件。
- `assistant-batch-sync`: 手動批次套用、選用自動同步、四種狀態、同步中可編下一批。
- `assistant-progress-feedback`: 進度區、白話訊息、進階紀錄。
- `ai-provider-settings`: Provider 選擇、可用性檢查、逾時與重試、不跨服務傳送素材。
- `analysis-cache`: AI 圖片解析結果的快取鍵、失效與手動重新解析。
- `incremental-repair`: 缺陷清單、最小修復範圍、批次合併、回修紀錄與預算。
- `path-portability`: 不綁開發機路徑，安裝位置、工具位置、專案位置都可變。
- `art-repair-acceptance`: 七個重點角色的修復目標、紀錄、獨立目視審查與新的品質基準。
- `performance-acceptance`: 效能基準、量測方法、目標與報告。
- `handoff-export`: 精簡的交付資料夾、單一驗收摘要、必要參數。
- `release-v151`: Skill 統一、安裝包、文件、Gate 與最終交付包結構。

### Modified Capabilities
（無。既有主規格的行為不變；本輪新增的行為都放在上列新能力。3.8.99 一致性門檻沿用 `spine38-runtime-parity`，不修改。）

## Impact

- 核心：`src/character_to_spine/`（`__init__`、`pipeline`、`cli`、`image_processor`、`exposure`、`quality`、`animation_builder`、`spine_exporter`、`atlas`、`viewer_bridge`），新增少量模組（專案鎖、增量更新、缺陷與回修紀錄）。
- Assistant：`service.py`、`agent.py`、`app.py`、`API.md`。
- Skill：`skills/character-to-spine/`（SKILL.md、references、scripts、install.ps1）。
- 打包：`packaging/`、`scripts/release/`。
- 資料：新的角色輸出放在 `output/v1.5.1/`；`output/v1.4.1`、`output/v1.5.0` 不寫入。
- 相容性：`parts.json`、`rig.json`、`animations.json` 的格式不變；Spine 輸出仍是 3.8.99；CLI 既有指令與參數保留，新增的是選項。
- 風險：增量更新若失效條件寫錯會沿用過期結果，所以每種快取都要有「輸入改了就重做」的測試，最終驗收一律走完整驗收。
