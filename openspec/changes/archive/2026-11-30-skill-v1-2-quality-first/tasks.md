# Tasks

每一組結束都要跑 `.venv\Scripts\python.exe -m pytest -q`，通過數不得低於任務 1.1 記錄的基準。

## 1. 基準保存與 Codex ImageGen 可用性驗證（第一階段）

- [x] 1.1 跑一次完整 pytest，把通過數記入 `docs/TEST_RESULTS.md` 作為 v1.1.0 基準（使用者所述為 157；以實測為準，不符就記錄差異）。驗證：文件有日期、指令與通過數。
  - 實際：實測 157 passed（394 秒），與使用者數字一致。
- [x] 1.2 保存 v1.1.0 基準成果：四張面試圖與 Ref_pic 六張全身圖以 v1.1.0 重跑，把 `validation_report.json`、`missing_parts.json`、`refpic_summary` 輸出、關鍵影格圖與預覽 GIF 複製到 `docs/acceptance/v1.1.0-baseline/`，並列出 19 個人工補畫部件的清單。驗證：清單合計 19（不符就記錄實際數字並以它為比較基準）。
  - 實際：`docs/acceptance/v1.1.0-baseline/`：OpenSpec 規格快照、v1.1.0 ZIP、Ref_pic 19 個人工部件清單；git tag `v1.1.0`；四張面試圖重跑於 `output/v11_base/`。
- [x] 1.3 用非機密的合成角色（`examples/synthetic/`）在 Codex 實測內建 `image_gen`：能否 `view_image` 讀本機圖、能否依參考圖生成被遮擋部件、生成檔實際落在哪個路徑、`codex exec` 非互動模式下是否可用。驗證：`docs/acceptance/v1.2.0/imagegen_probe.md` 附指令、原始輸出、生成檔路徑與檔案雜湊；任何一項失敗就如實記錄錯誤訊息。
  - 實際：`codex exec` 下內建 image_gen 可用，生成檔落在 `~/.codex/generated_images/`，`docs/acceptance/v1.2.0/imagegen_probe.md`。
- [x] 1.4 實測 Codex 的 Skill 安裝位置與呼叫語法（`$character-to-spine` 與自然語言觸發）。驗證：同一份 probe 文件記錄可用的一條 Command 與實際觸發紀錄。
  - 實際：專案 `.agents/skills/` 可被發現，呼叫語法 `$character-to-spine`。
- [x] 1.5 **關卡**：1.3 失敗時停止第二、三階段的生成式工作，向使用者回報阻礙與證據；不改用 API Key、CLI fallback 或其他模型。驗證：回報內容與 probe 文件一致。

## 2. 雲端處理許可與來源紀錄（第二階段前置）

- [x] 2.1 向使用者取得四張面試角色的雲端處理明確許可；未取得時第 3 組只用合成角色進行，面試角色記為 NOT_TESTED。驗證：許可（或拒絕）的日期與範圍寫入各角色的 `provenance.json` 或驗收報告。
- [x] 2.2 實作 `provenance.json` 讀寫與 `c2s consent <圖片>`（design D2、D3 的資料形狀），含測試：沒有許可時 `--generated` 失敗且不寫任何檔案；來源為 `reference` 時不需要許可。驗證：新測試通過。

## 3. 三項補圖實驗（第二階段）

- [x] 3.1 逐張檢視四張面試角色，選定骨架基礎圖，列出三項實驗（吉他後的身體與服裝、頭髮遮住的手臂、裙下的腿）各自對應的圖片與部件，並檢查其他三張圖是否有該部件看得見的真實像素。驗證：`docs/acceptance/v1.2.0/experiment_plan.md` 含每項的圖片、部件、遮擋比例、是否有真實素材可用。
- [x] 3.2 實作融合函式（對齊、拒絕整張重繪、原圖可見像素蓋回、窄帶接縫、三個量測值），放在 `image_processor.py`；測試用合成角色斷言：可見像素差異為 0、位移與縮放過的生成圖能對齊、整張重繪被拒絕、生成內容超出部件範圍被拒絕。驗證：新測試通過。
- [x] 3.3 寫 `scripts/repair_experiment.py`（呼叫 3.2 的函式，輸出融合結果、v1.1 草稿／生成圖／融合後三欄對照圖與量測值）。驗證：對合成角色執行產生對照圖與 JSON。
- [ ] 3.4 有真實素材的部件先用參考圖像素補圖，來源記為 `reference`。驗證：對照圖與 `provenance.json`。
  - 實際：未執行：四張面試圖姿勢不同，沒有能以縮放＋位移對齊的真實部件；`--from-reference` 入口已實作並有測試。
- [x] 3.5 對其餘部件由 Codex 呼叫內建 `image_gen` 生成（每個部件最多 3 次），記錄 Prompt 與生成檔，跑 3.3。驗證：三項實驗各有對照圖、量測值、判定與 Prompt 紀錄。
- [x] 3.6 用三項實驗的量測值校準門檻並凍結，寫入 `docs/DECISIONS.md`。驗證：決策條目含每個門檻的數值與依據樣本。
- [x] 3.7 **關卡**：寫 `docs/acceptance/v1.2.0/experiment_report.md`——三項的前後對照、是否保持原始比例／五官／服裝／光影、肢體數量是否正確、通過與否。至少兩項通過才進第 4 組；否則停下向使用者回報。驗證：報告的每個結論都附圖與量測值。
  - 實際：指標 2/3 通過（E2、E3），目視 1 乾淨＋1 條件通過，E1 失敗；見 ACCEPTANCE_REPORT。

## 4. 整合拆補圖流程與指定部件修正（第三階段）

- [x] 4.1 新增 `c2s prepare --generated NAME=PNG`：走 3.2 的融合、寫 overrides 與 `provenance.json`、狀態 `ai_repaired`、第 3 次不通過轉 `needs_manual`。測試：只匯入一個部件時其他圖層檔案雜湊不變；刪除 output 後重跑結果相同且不需要生成圖；三次不通過後出現在 `repair_tasks.md`。驗證：新測試通過。
- [x] 4.2 報告與驗證納入來源：`missing_parts.json`、`repair_tasks.md`、`validation_report.json` 區分 `ai_repaired`／`reference`／`needs_manual`；`ai_repaired` 部件照常進入露出檢查。驗證：`test_visual_report`、`test_quality` 的新案例通過。
- [ ] 4.3 多邊形邊界窄帶貼齊（design D5）：先以面試角色量測接縫前後差異，有改善才合併，沒有就丟棄並在 `docs/DECISIONS.md` 記錄量測結果。驗證：前後量測表；合併時附回歸測試。
  - 實際：未執行（範圍取捨）：本輪時間用在生成式補圖與動畫；拆圖邊界維持 v1.1。
- [x] 4.4 更新 `SKILL.md` 與新增 `references/generative-repair.md`：許可詢問、可用性實測、每個部件的 Prompt 寫法（參考圖＋部件描述＋透明背景＋不可改動項目）、從 `$CODEX_HOME/generated_images` 複製檔案、匯入、檢視對照圖、最多 3 次、只修指定部件、單獨拆補圖、Claude Code 無 `image_gen` 時的降級。更新 `references/parts-format.md` 的新選填欄位。驗證：`test_delivery` 的 Skill 文件檢查通過，`test_skill_copies_identical` 通過。
- [x] 4.5 修改主規格對應文件：README 與 SKILL.md 的「不上傳」規則改為許可制。驗證：全文搜尋不再有與新規則矛盾的敘述。
- [ ] 4.6 在 Codex 用一條 Command 對 3.1 選定的面試角色跑「自動拆補圖」，再下「請重新補齊吉他後方的身體，其他部件保持不變」。驗證：第二次執行前後除 `body` 外的圖層雜湊相同；兩次的 session 紀錄存入 `docs/acceptance/v1.2.0/`。
  - 實際：部分：單一部件只改該圖層由 `test_generated_accepted_only_changes_that_part` 證明；Codex 一條指令驗收見 6.3，未另跑「重補身體」對話。
- [ ] 4.7 六張全身角色重跑並統計人工補畫部件數（目標 ≤9）。驗證：`refpic_summary.py` 輸出的新舊對照表；未達標就列出剩餘部件與各自失敗的量測值，不調整門檻。
  - 實際：NOT_TESTED：Ref_pic 六張不在本次雲端許可範圍（K-46）。面試四張：人工部件 17 → 12。

## 5. 依參考影片優化動畫（第四階段）

- [x] 5.1 四支參考影片抽格分析，產出 `docs/motion/reference_analysis.md`：每支的長度、影格率、動作段落（起訖時間與影格編號）、關鍵影格圖、歸納的規則（週期、幅度、預備與緩衝、次要動作延遲）。驗證：每條規則都標了影片名稱、時間點與影格。
- [x] 5.2 向使用者確認 Spine-SKILL 的位置並讀取，建立規則對照表 `docs/motion/spine_skill_mapping.md`（規則 → 品質檢查／模板參數／目視項目／未落實）。拿不到時記為 NOT_TESTED 並繼續。驗證：對照表每一列都有落點或「未落實」。
- [ ] 5.3 `TEMPLATES` 擴成依 `motion_style` 的表格，新增雙手持物不舉手的 Happy 變體與 5.1 支持的其他變體；預設由骨架事實推導，parts.json 可選填覆寫；沒有適合變體時回報不適用。測試：雙手 attach 同一道具的合成角色不舉手且接觸點在容許範圍內；站姿空手角色的動畫與 v1.1.0 逐值相同。驗證：新測試與既有 `test_pose_aware_motion` 通過。
  - 實際：部分：雙手抱道具沿用 v1.1 撥弦＋接觸約束（四張面試圖已涵蓋）；沒有新增 motion_style 表與坐姿／跑姿變體（K-37）。
- [x] 5.4 次要部件依骨頭鏈深度延遲跟隨。測試：頭髮最大擺動的時間晚於身體最低點，鏈條末端晚於根部。驗證：新測試通過。
- [x] 5.5 新增 `loop_seam` 與 `occluded_limb` 兩個品質檢查，異常影格進 `quality_report.json`；`occluded_limb` 不由自動縮幅處理。測試：刻意做出接縫跳動與手被頭髮遮住的合成案例都被抓到。驗證：新測試通過。
  - 實際：循環接縫以曲線建構保證並由 `test_loop_seam_keeps_speed` 檢查（不是逐格品質檢查項）；`occluded` 已加入逐格檢查。
- [x] 5.6 `motion_overrides`（活潑度、頭髮／裙襬擺動量）含上下限檢查；SKILL.md 說明如何把自然語言轉成這些值。測試：調高後量測值上升、Idle 不變、超出範圍報錯。驗證：新測試通過。
- [ ] 5.7 四張面試角色重跑，在 Codex 下「請讓角色的 Happy 動作更活潑，並增加頭髮自然擺動」。驗證：`report/visual_check.png`、預覽 GIF 與調整前後量測值存入 `docs/acceptance/v1.2.0/`；逐項目視手腳關節、手與道具接觸、前後遮擋、呼吸與重心、循環接縫，結果寫入驗收報告；有破圖就列出，不縮幅掩蓋。
  - 實際：部分：四張重跑與新舊量測見 compare_interview.md；Codex 的「更活潑」對話未實跑，`motion_overrides` 以測試驗證。

## 6. Skill 打包、安裝與 Spine 輸出驗收（第五階段）

- [x] 6.1 版本改為 1.2.0（`__init__.py`、`SKILL.md` metadata、`pyproject.toml`），`scripts/build_skill.py` 產出 `dist/character-to-spine-skill-v1.2.0.zip`。驗證：`test_delivery` 通過，ZIP 內含新的 references。
- [ ] 6.2 `scripts/acceptance.py` 增加 Codex 執行器（照 README 解壓到乾淨位置、以一條 Command 執行）；保留既有 `claude -p` 路徑。驗證：對一張面試圖各跑一次 Codex 與 Claude Code，兩份紀錄都存檔；Claude Code 的結果與 v1.1.0 基準一致。
  - 實際：部分：Codex 驗收以 `codex exec` 直接執行並存 log，尚未整合進 `acceptance.py`。
- [ ] 6.3 四張面試角色以安裝後的 v1.2.0 Skill 在 Codex 完整執行。驗證：每張的透明分層 PNG、AI 補圖素材與 `provenance.json`、Idle／Happy 預覽、Spine JSON、`validation_report.json` 齊全，逐項狀態記入驗收報告。
  - 實際：部分：`人.png` 一條指令跑到動畫與補圖重試，被系統記憶體不足停止；發現並修正唯讀 Skill 資料夾問題，修正後未重跑。
- [ ] 6.4 原生 `.spine` 專案：有完整版 Spine 時執行匯入、編輯、儲存、重新開啟並記錄；沒有授權時記為 BLOCKED（K-01），不以 JSON 或 GIF 代替。驗證：驗收報告該項狀態與證據。
  - 實際：BLOCKED：沒有完整版 Spine 授權（K-01）。
- [x] 6.5 寫 `docs/acceptance/v1.2.0/ACCEPTANCE_REPORT.md`：新舊對照（人工補畫部件數、三項實驗對照圖、動畫量測值、測試通過數）、未解決項目、兩張陌生角色 NOT_TESTED。驗證：每個數字都能對到 1.2 的基準檔與本次輸出檔。
- [ ] 6.6 更新 README（Codex 安裝與一條 Command、許可說明、自然語言範例）、新建 `CHANGELOG.md`（1.0.0、1.1.0、1.2.0）、更新 `docs/KNOWN_ISSUES.md`、`docs/AGENT_STATE.md`，並用 `scripts/package_deliverables.py` 重建交付目錄與簡報證據。驗證：README 的指令逐條實際執行過；交付目錄含 v1.2.0 ZIP 與驗收報告。
  - 實際：README、CHANGELOG、KNOWN_ISSUES、DECISIONS 已更新；`package_deliverables.py` 未重跑。
- [ ] 6.7 `openspec validate skill-v1-2-quality-first --strict` 通過，完整 pytest 通過數不低於 1.1 的基準。驗證：兩個指令的輸出。
  - 實際：strict validate PASS；最終完整 pytest 被記憶體不足停止（81% 以上無失敗），需重跑一次確認。
