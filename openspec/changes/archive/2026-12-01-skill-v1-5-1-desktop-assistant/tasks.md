# Tasks

## 1. Phase A：Viewer 同步安全與清理

- [x] 1.1 `viewer_bridge`：被移除的舊貼圖頁先存入 history，還原時整版放回（測試：兩頁縮一頁後還原）
- [x] 1.2 `viewer_bridge`：貼圖頁只認 `character.png` 與 `character<數字>.png`（測試：`character_ref.png` 不被動到）
- [x] 1.3 `viewer_bridge`：`JAVA_TOOL_OPTIONS` 的 `user.home` 加引號（測試：含空白路徑，有 Java 時實際啟動確認）
- [x] 1.4 `viewer_bridge`：history 只留最近 20 份（測試：同步 30 次）
- [x] 1.5 測試：發佈四版後連續還原三次逐版往回
- [x] 1.6 `spine_exporter.export`：先貼圖頁與 Atlas、最後 JSON（測試：修改時間順序）
- [x] 1.7 `test_spine38_export`：恰 180°、0→540°、起訖相同但有起伏的曲線
- [x] 1.8 全專案稽核（ponytail-audit），列出死碼、死檔、過度設計
- [x] 1.9 逐項確認沒有引用後刪除，清單寫入 `docs/acceptance/v1.5.0/cleanup.md`
- [x] 1.10 本機 commit（Phase A 基準）

## 2. Phase A：正式版驗收（獨立工作樹，固定在 1.10 的 commit）

- [ ] 2.1 完整回歸：全部測試檔，記錄 commit 與每檔結果；失敗修正後整輪重跑（未完成：回歸仍在跑，RELEASE_GATE 判 NOT_TESTED；test_delivery／test_layout 只做單檔重跑，未整輪重跑）
- [x] 2.2 10 角色重新匯出後跑官方 runtime 逐格比對與算圖比對（門檻不變）
- [x] 2.3 Viewer 新構圖下 24 段播放證據；兩個角色的熱更新實測
- [ ] 2.4 四句自然語言以獨立 headless session 實測（Claude Code；Codex 不可用記 BLOCKED）（未完成：(c) 只修一個部件實測 FAIL（其他部件補圖圈也變），(d) 未跑）
- [x] 2.5 兩位獨立目視審查（新舊算圖、Viewer 畫面）
- [ ] 2.6 備份 RC 安裝包；重新打包；對同一份最終 ZIP 做完整 Clean Install（未完成：RC 備份與最終 ZIP 已產生，但 output/v1.5.0/final 的 ZIP 尚未做 Clean Install）
- [x] 2.7 產生 `qa_matrix.json`、`gates.json`、`RELEASE_GATE.md`、`ACCEPTANCE_REPORT.md`
- [x] 2.8 判定正式版或 RC；正式版則 archive `skill-v1-5-0-spine38-viewer`，並把 `feat/v1-5-0-spine38-viewer` 快轉到該 commit

## 3. Phase B：核心服務與 Agent

- [x] 3.1 `animation_builder`：`motion_overrides.<動畫>.speed`（0.5～2.0）縮放關鍵格時間（測試：長度減半、數值不變）
- [x] 3.2 `character_to_spine_assistant/service.py`：開啟專案、階段狀態、讀寫參數、生成、參數更新、局部補圖、品質檢查、還原、匯出、環境檢查與元件下載（不含 Qt；每項有測試）
- [x] 3.3 `character_to_spine_assistant/agent.py`：偵測 Claude Code／Codex、非互動產生 `parts.json`、自然語言轉 `motion_overrides`（測試以假的 CLI 驗證指令與失敗處理）
- [x] 3.4 專案鎖與最近專案清單（測試：同一專案第二個工作被拒）

## 4. Phase B：桌面 UI

- [x] 4.1 `app.py`：依參考圖的版面與深色樣式、拖放、最近專案、輸出資料夾、環境設定頁
- [x] 4.2 背景工作（QThread）、進度與紀錄、取消、失敗訊息與下一步
- [x] 4.3 滑桿（數值、還原、放開後送出、合併連續調整）、動畫類型、階段依賴
- [x] 4.4 預覽：原圖、分層合成、部件選擇、原圖與結果切換
- [x] 4.5 Viewer 狀態列：執行中、行程、重新載入方式、最後同步時間
- [x] 4.6 UI 測試（offscreen）：開啟既有角色、階段標示、滑桿寫入參數、重複觸發被擋

## 5. Phase B：打包與驗收

- [x] 5.1 `packaging/assistant.spec`（PyInstaller onedir）與 `packaging/assistant.iss`（Inno Setup）；`scripts/release/build_assistant.py` 一條指令產生 Setup.exe 與 Portable ZIP
- [ ] 5.2 以打包後的 exe 在不含原始碼的位置實跑：開啟既有角色、Viewer、調幅度同步、還原、匯出（未完成：安裝版只有 selftest 紀錄，還原在真實視窗驗收 FAIL，修正（1c2706b）後尚未以重建的 exe 重跑）
- [x] 5.3 `scripts/release/assistant_evidence.py`：驅動真實視窗並存 UI 與 Viewer 畫面；10 次以上連續同步、行程不變
- [x] 5.4 全新角色經 Agent 生成一次（合成圖；無可用 Agent 記 BLOCKED）
- [ ] 5.5 安裝程式 Clean Install：安裝、首次啟動、含中文與空白路徑、解除安裝不刪專案（未完成：installed_run.json 全部通過，但那份 Setup.exe 是在最後修正前建置，待重建後重跑）
- [ ] 5.6 獨立目視審查：以不熟程式的美術角度審 UI 截圖與流程，記錄步數與人工介入次數（未完成：找不到 v1.5.1 UI 的獨立目視審查紀錄）
- [x] 5.7 內容掃描：無 Viewer jar、Java、模型、金鑰、開發機路徑

## 6. 文件與交付

- [ ] 6.1 `USER_GUIDE.md`（五個主題、真實截圖）、README、CHANGELOG、LICENSES（未完成：USER_GUIDE_v1.5.1.md 與截圖已有，README、CHANGELOG 沒有 v1.5.1 內容，v1.5.1 的 LICENSES 未找到）
- [x] 6.2 架構與開發邏輯說明書（Markdown → PDF）
- [ ] 6.3 v1.5.1 的 `ACCEPTANCE_REPORT.md`、`RELEASE_GATE.md`、`SHA256SUMS.txt`（未完成：三份都不存在）
- [ ] 6.4 `/openspec-verify-change` 與 `/ponytail:ponytail-review`；處理 CRITICAL 與必須修正項目後重新打包、重跑受影響的驗收（未完成：verify 本次執行中，尚未處理 CRITICAL、重新打包與重跑）
- [ ] 6.5 全部交付物放入 `output/v1.5.1/`；最終本機 commit；最終回報（五項）（未完成：依賴 6.3、6.4）
