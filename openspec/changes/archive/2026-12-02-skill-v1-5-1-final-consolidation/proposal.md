# Proposal

## Why

v1.5.1 的修正已合併到 `63d2362`，但使用者手上的安裝包仍是 `1085970` 打的，合併後沒有跑過整輪回歸，五項程式審查問題還在，兩組吉他角色的分層圖仍有跨部件污染（手臂帶琴弦、吉他帶手、後髮帶臉、裙子帶腿）。`skill-v1-5-1-full-optimization`（以下稱 FO）還有 34 個未完成工項，而且 `openspec/` 整個被 `.gitignore` 排除，規格無法跟程式一起追溯。

這一輪不加版本、不重構。目標是把剩下的問題實際修掉，交出一個不壓縮、可以直接人工驗收的資料夾（APP、Skills、角色資產）。正式 PDF 延後。

本提案只放 FO 沒有涵蓋的新要求。FO 既有的未完成工項留在 FO 追蹤，本提案的工項以編號指向它們，不重複計數。

## What Changes

- **規格進版控**：`openspec/` 的規格、提案、設計、工項、封存紀錄納入 Git（先備份、逐路徑加入，不用大範圍強制加入）；補齊 29 個空白的主規格用途；核對 FO 第 9 節的 19 個承接項與 34 個未完成項。
- **部件純度 Gate（審查第 3 項）**：新增「別的部件的可見像素出現在這個圖層」與「補圖超出允許範圍」兩種檢查，能抓到與部件本體相連的污染。任何必要 Gate 不過時，局部補圖與發布回傳 FAIL 或 BLOCKED、不發布、不蓋掉上一個安全版本、保留候選供比較。
- **Viewer 不搶前景、工作階段可辨識（審查第 2、4 項）**：刪掉「搶走再還回去」的作法；自動化一律在隔離桌面；工作階段記錄專案、PID、桌面、是否由本程式啟動；隔離桌面的 Viewer 不算使用者已開啟；擷取中斷時只清掉自己啟動的行程。
- **參數來源三方比較（審查第 5 項）**：`c2s update` 以「上次同步的值／正式檔／工作目錄」三方比較決定每個參數是誰改的；新增明確的恢復預設；刪除不再被當成人工修改。順手修掉 `c2s repair-log list` 的 `'key'` 錯誤。
- **透明規則（審查第 1 項）**：規則本身已在 `0f890a5` 修好並由 FO 10.3 追蹤；本提案只補「對合併後的 commit 跑整輪回歸」與外緣破洞、動畫新露出區域的反例測試。
- **高品質拆補圖模式**：保留 Standard，新增 High Quality（See-through 候選＋像素歸屬精修＋逐部件遮擋重建＋純度 Gate 強制＋邊緣處理）；候選 PNG 匯入與自動對位合併；推測性補圖留紀錄。七個重點角色以高品質流程重做，另挑一個沒參與開發的角色驗證通用性。
- **Assistant 部件檢視與修復**：原圖／合成／單一部件切換、放大與三種背景、問題部件標記與缺陷位置、局部重拆重補、前後比較、候選選擇、品質模式與補圖模式選擇。每個按鈕都接到後端。
- **不壓縮的人工驗收交付**：新資料夾 `Character-to-Spine-v1.5.1-Human-Acceptance/`，含 Setup.exe、可直接執行的 Portable、未壓縮的 Skill、角色資產、驗收證據、Source 與雜湊；不產生任何 ZIP；所有驗收對同一個 release commit。
- **2026-12-01 15:05 修訂**：純度判定改為多來源（像素歸屬、獨立分割、語意與遮擋、補圖來源、獨立視覺審查），來源矛盾時待複核；Standard 不再要求整體雜湊相同，只要求沒有缺陷的部件不變；High Quality 建立完整部件輪廓與四種區域；`--reset` 全部重設需 `--all`；repair-log 相容舊格式且 `list` 唯讀；背景模式只走隔離桌面，不做使用者桌面原型；雲端限制涵蓋產圖、解析與視覺審查；Walk 與面試驗收分開；定版前完成所有影響建置的修改；每個檔案單一負責人。
- **延後（不在本輪）**：三份 PDF 與簡報排版（FO 7.5、10.10 的 PDF 部分）、Full-Release ZIP（FO 8.11、10.10 的壓縮包部分）。這些工項留在 FO，維持未完成。

不做：新版本號、全面重寫核心、Mesh、IK、Spine 4.x 輸出、Spine 原生 `.spine` 驗收（無授權，維持 BLOCKED）、未經授權上傳角色圖片。

## Capabilities

### New Capabilities
- `part-purity-gate`: 單一圖層內的跨部件污染與補圖越界的偵測，以及不合格時阻擋發布。
- `motion-param-provenance`: 動畫參數的來源判定（預設、已套用、使用者、Agent、重設、未套用）與三方合併。
- `high-quality-reconstruction`: Standard／High Quality 兩種拆補圖模式、候選來源、候選匯入與推測性補圖紀錄。
- `spec-traceability`: 規格文件與程式一起進版控，以及規格與實作狀態一致的要求。
- `human-acceptance-delivery`: 不壓縮的人工驗收交付資料夾的內容、版本一致性與標示。

### Modified Capabilities
- `skeleton-viewer-bridge`: 新增「不改變使用者前景視窗」「工作階段身分」「只清理自己啟動的行程」的要求。
- `desktop-assistant`: 新增部件檢視、缺陷標記、局部重補、候選選擇、品質與補圖模式的要求。

## Impact

- 程式：`quality.py`（新檢查）、`pipeline.py`（`expose_part` 與發布阻擋）、`viewer_bridge.py`（刪 `_send_to_back`、工作階段欄位）、`incremental.py`（`update_from_source`）、`repair_log.py`、`image_processor.py`／`ownership.py`／`gen_repair.py`（高品質模式）、`cli.py`（`--quality`、`update --reset`）、`src/character_to_spine_assistant/`、`scripts/release/viewer_evidence.py`、`scripts/release/assemble_v151.py`。
- 版控：`.gitignore` 改寫 `openspec/*` 一行；新增 `openspec/` 的文字檔。
- 相容性：`parts.json`、`rig.json`、`animations.json` 格式不變；Spine 輸出仍是 3.8.99；`c2s update` 既有的 `--keep-workdir`、`--from-source` 保留。Standard 模式的輸出不變。
- 資料安全：歷史輸出（`output/v1.4.1`、`output/v1.5.0`）不寫入；新成果放 `output/v1.5.1/`；既有 RC 資料夾不覆蓋。
- Git：只在新分支與 worktree 工作；不 push、不 amend、不 rebase、不再合併 main。
- 風險：純度檢查依賴像素歸屬圖，歸屬圖錯時檢查也會錯，所以門檻要以已知缺陷與已知乾淨的部件校準，並由兩位獨立視覺審查者把關。
