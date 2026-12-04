# Tasks

## 1. 起點與量尺

- [x] 1.1 修訂 `skill-v1-4-0-exposure-driven-pipeline`：把沒有實作的三項要求（逐動作驗收、本機備案、流暢度回報時間點）自該變更移除並註明由 v1.4.1 承接，更新其 tasks 狀態；驗證：`openspec validate skill-v1-4-0-exposure-driven-pipeline --strict` 通過，且獨立驗證者不再回報「規格要求沒有實作」
- [x] 1.2 版本號升到 1.4.1（套件、Skill、CHANGELOG 起頭）；驗證：`c2s --version` 顯示 1.4.1，完整回歸在改動前先跑一次並記錄數字於 `docs/acceptance/v1.4.1/baseline.md`
- [x] 1.3 露出計算改為逐格累積、解析度提高到最長邊 1024；測試：合成角色上 3 px 寬的細縫在 2000 px 畫布會被算進露出圈（改動前不會）；記憶體不隨影格數成長
- [x] 1.4 新增部件交界細縫的量測與驗收項目，回報部件、動畫、時間點；以 v1.4.0 審查者指出白縫的影格校準門檻並凍結；測試：合成的細長白縫被抓到、正常張開的大空隙不誤報；驗證：`docs/acceptance/v1.4.1/seam_calibration.md` 列出校準影格與結果
- [x] 1.5 部件內被後方部件佔據的封閉區域提出警告（不自動改歸屬）；測試：頭部內歸給後髮的區塊會出現在報告，鏤空蕾絲同樣只警告不修改
- [x] 1.6 驗收報告新增逐動作的結論；測試：某動作有未解決異常時只有該動作標為未通過，其餘動作的結論不變

## 2. 素材修正（7 張圖的部件描述）

- [x] 2.1 依 1.4、1.5 的報告與 v1.4.0 審查紀錄，修正面試四張的 `parts.json`（手臂與琴弦、裙子與腿、頭部與後髮、相鄰部件重疊）；驗證：`docs/acceptance/v1.4.1/parts_changes.md` 每一處有原因與前後對照圖，封閉區域警告清空或逐項說明為鏤空
- [x] 2.2 修正 01～03 的 `parts.json`（帽簷、肩與頭髮的重疊）；驗證：同上，且細縫驗收項目通過
- [x] 2.3 重跑 7 張圖，確認初始姿勢重組誤差仍在門檻內；驗證：`setup_pose` 全部 PASS

## 3. 補圖來源鏈

- [x] 3.1 把補圖來源做成登記表（名稱、是否可用、產生候選），expose 階段依序嘗試並記錄每個部件試過的來源與結果；測試：前一個來源通過就不啟動後面的；來源不可用時跳過並記錄（`exposure.RING_SOURCES`／`fill_ring`，紀錄在 `exposed.sources`；`tests/test_ring_sources.py` 的 `test_a_seethrough_candidate_wrong_deep_inside...`（通過即停、假模型沒被呼叫）與 `test_without_any_local_source_every_skip...`）
- [x] 3.2 See-through 圖層在圈內重新判定（含過去未通過的候選）；測試：深處有錯而圈內正確的候選被採用，圈內帶遮擋物顏色的被拒絕（`test_a_seethrough_candidate_wrong_deep_inside_but_right_in_the_ring_is_adopted`：同一候選以整個被遮區判定不通過、只看圈內通過；`..._with_the_occluder_in_the_ring_is_rejected`）
- [x] 3.3 成對部件鏡射；測試：對稱的合成角色可補並通過判定、姿勢差太多時不使用並記錄原因、非成對部件不使用（`test_a_symmetric_partner_fills_the_ring_by_mirroring`、`test_a_partner_drawn_differently_is_not_used...`；非成對：條紋後髮的 mirror 記「不是左右成對」）
- [x] 3.4 本機補圖模型：先確認授權與容量（讀官方授權檔），寫入 `docs/acceptance/v1.4.1/LICENSES.md` 與決策紀錄；不符時依設計 D5 換模型；驗證：授權文件有來源連結與查閱日期（LaMa 權重官方無授權聲明 → 依 D5 改用 MI-GAN；`docs/acceptance/v1.4.1/LICENSES.md`、DECISIONS D-99）
- [x] 3.5 本機補圖模型做成選用模組（獨立環境、子程序、安裝選項、環境檢查顯示狀態）；測試：未安裝時跳過、以假腳本驗證呼叫與結果匯入；驗證：實際安裝後對一個部件跑出結果並記錄耗時（`inpaint.py`、`install.ps1 -Inpaint`、`c2s doctor`；假腳本測試在 `tests/test_ring_sources.py`；實裝與 人物 拷贝 body、leg_l 實跑每次約 1.1 秒，見 `docs/acceptance/v1.4.1/inpaint_trial.md`）
- [x] 3.6 `c2s run` 走到需要雲端生圖時回報部件與輸入圖並可續跑；匯入只判露出圈且圈外透明；測試：以合成的生成圖覆蓋通過採用、三次未過列人工、工具不可用時不停住（`c2s run` 輸出 `needs_generation`、`repair_tasks.md` 列出；`test_a_generated_ring_is_adopted...`、`test_three_failed_generations_end_in_manual_painting`、`test_consent_lists_the_part..._unavailable_does_not_stall`）
- [x] 3.7 實際執行：7 張圖跑完本機來源鏈後，對仍未通過的部件以 Codex 生圖補圈（每部件最多 3 次不同做法）；驗證：`docs/acceptance/v1.4.1/repair_sources.md` 逐部件列出各來源的量測與結果、Codex 的提示與原始檔指紋；Codex 不可用時記錄原因
- [x] 3.8 更新 `USAGE.md` 與 Skill 參考資料中的補圖來源說明；驗證：文件中的指令實際執行過（`docs/USAGE.md` 第 5、7 節，`SKILL.md`、`references/generative-repair.md`、`seethrough.md`、`user-requests.md`；`install.ps1 -Inpaint`、`c2s doctor`、`c2s run`／`consent`／`prepare --begin`／`--unavailable`／`run --resume` 實際執行，記錄於 inpaint_trial.md）

## 4. 活潑感

- [x] 4.1 Happy 加入頭與身體的擠壓伸展（頭以脖子為固定點）、Idle 加入頭部呼吸起伏，幅度以參考影片校準並加入保護表；測試：起跳與落地的高寬比方向正確、結束時回到原比例、首尾相接（`tests/test_motions.py` 的 head 系列；身體的縮放沿用既有，頭已繼承身體形變，只疊 2.5～3.5%、晚一格；保護表 `AMPLITUDE` 加 head scale）
- [x] 4.2 頭髮與配件延遲跟隨；`motion_overrides` 新增擠壓伸展倍率，0 為關閉；測試：倍率 0 時輸出與未加入前相同（`test_squash_override_scales_and_zero_restores_the_motion_without_it`；另以 git HEAD 的 animation_builder 對 4 張實際角色的 rig 比對，squash 0 輸出完全相同。頭髮的延遲沿用既有旋轉，縮放隨頭繼承）
- [x] 4.3 半身角色只加頭部，下緣不上移；測試：既有的「下緣不上露」測試通過（`test_half_body.py::test_cut_edge_never_rises` 通過；`test_bust_squash_moves_only_the_head`）
- [x] 4.4 動態定稿後重算露出範圍並重跑補圖鏈；重新產生動畫對參考影片的比對表與並排影片；驗證：`docs/acceptance/v1.4.1/motion_vs_reference.md` 前後兩版都保留

## 5. Skill 正規化

- [x] 5.1 改寫標頭（名稱、兩句描述：做什麼、何時用、第三人稱、自然觸發詞），主文件縮到 200 行內，生成式補圖、See-through 排錯、一句話修改移到 `references/` 並以條件式語句引導讀取；驗證：行數檢查通過
- [x] 5.2 新增 `scripts/summary.py`（各檢查項目、逐動作結論、人工清單）與 `references/qa-checklist.md`；主文件指示回報前以腳本彙整，並啟動只拿到清單與成品的獨立驗收者；測試：`summary.py` 對合成工作目錄的輸出與驗收報告一致
- [x] 5.3 `check_layout.py` 加上 Skill 的結構、標頭、行數檢查；測試：超過 200 行、缺少觸發詞欄位、名稱格式錯誤各一例會失敗
- [ ] 5.4 建置安裝包並裝到乾淨位置，以 Codex 與 Claude Code 各跑一張全身與一張半身；驗證：`docs/acceptance/v1.4.1/skill_runs.md` 有四次執行的回報與獨立驗收者的結果

## 6. 驗收

- [x] 6.1 批次重跑 10 張到 `output/v1.4.1/acceptance/`（7 張目標、3 張回歸），產生人工部件比較表、雜訊量測、細縫量測；驗證：表格由腳本從實際輸出產生
- [x] 6.2 兩位獨立審查者盲審 7 張的全部動畫與圖層（不告知哪些部件被補過、不提供量測）；未通過的項目回到對應工項修正，最多三輪；驗證：`docs/acceptance/v1.4.1/visual_review.md` 保留每一輪的紀錄
- [x] 6.3 完整回歸、兩個變更的嚴格驗證、發佈關卡；驗證：0 failed，關卡結果寫入 `docs/acceptance/v1.4.1/RELEASE_GATE.md`
- [x] 6.4 規格驗證與程式審查各由一位未參與實作的審查者執行，必須修正的項目修完並重跑受影響的測試；驗證：兩份審查結果與處理方式寫入驗收報告
- [x] 6.5 撰寫 `docs/acceptance/v1.4.1/ACCEPTANCE_REPORT.md`：逐項 PASS／FAIL／BLOCKED／NOT_TESTED 與證據，數值、盲審、使用者在 Spine 的驗收三者分開列；未通過的不宣稱通過

## 7. 報告、README 與發佈包

- [x] 7.1 `md_to_pdf.py` 加上圖片寬度、並排圖與長條圖的最小支援；測試：含圖與表的範例文件可轉成 PDF 且圖片存在（`tests/test_md_to_pdf.py`；範例 PDF 內嵌 2 張圖、pdftotext 讀得到表格與長條圖文字）
- [x] 7.2 寫腳本從 `output/_archive/`、`output/v1.4.0/`、`output/v1.4.1/` 產生各版本同一角色的算圖對照圖；驗證：每張圖下有版本與來源路徑，缺圖的版本標明沒有留存（`scripts/dev/version_gallery.py` → `docs/reference/img/`；v1.4.1 成品出來後重跑即補上）
- [x] 7.3 迭代報告（Markdown 與 PDF）：各版做法、修了什麼、優化了什麼、版本間的數字長條圖、各版算圖對照；驗證：每個數字指向驗收資料夾內的來源檔，PDF 版面逐頁檢視
- [x] 7.4 面試交付報告（Markdown 與 PDF）：製作邏輯、流程架構圖、執行方式、成品清單與狀態、限制；驗證：文中的指令實際執行過
- [x] 7.5 重寫 `README.md`：流程圖、成品圖與動畫預覽、安裝與一條指令、輸出說明；驗證：圖片路徑存在、`check_layout.py` 通過
- [x] 7.6 改寫 `package_deliverables.py` 產生 `Character-to-Spine-Deliverables-v1.4.1/`（設計 D11 的結構、清單含來源與雜湊、不含權重與絕對路徑）；測試：重複執行雜湊不變、沒有原生專案檔時不放替代檔
- [x] 7.7 產生發佈資料夾並逐一打開檢查；驗證：根目錄說明文件的第一條指令在乾淨位置可執行

## 8. 清理

- [x] 8.1 執行 ponytail 的 gain、debt、audit，結果寫入 `docs/acceptance/v1.4.1/audit.md`；驗證：每個發現有處理方式（已修、不修的理由）
- [x] 8.2 依 audit 與 `vulture` 清除沒有引用的死碼與檔案；三支寫入舊路徑的腳本改預設輸出位置；驗證：`check_layout.py` 與完整回歸通過，刪除清單寫入 `audit.md`
- [x] 8.3 再掃一次整體架構（目錄、腳本引用、文件路徑、`output/` 結構），更新 `CHANGELOG`、`ROADMAP`、`KNOWN_ISSUES`、`AGENT_STATE`、`DECISIONS`；驗證：`check_layout.py` 通過
- [x] 8.4 以安裝包更新使用者層級的 Skill 與執行環境到 1.4.1；驗證：`c2s doctor` 的結果寫入驗收報告

## Workflow follow-up

- 兩個變更在驗證通過後歸檔。
- 最終回報列出：做了什麼、每個補圖來源的實測結果、盲審結果、沒有通過或沒有做的項目。

## 執行備註（2026-11-30）

- 5.4 未勾：安裝包已裝到乾淨位置並以啟動器跑完半身、全身各一張，Codex 以 Skill 的生成式補圖流程實跑兩次；但「Codex 與 Claude Code 各以一句話從頭跑完」的四次執行沒有做（`docs/acceptance/v1.4.1/skill_runs.md`）。
- 6.2 已執行三輪，結果是未全數通過（兩位都過 7／18）；紀錄在 `visual_review.md`，驗收報告不宣稱通過。
- 2.x 之外另有三個部件改用程式產生的覆寫圖（DECISIONS D-101），超出原設計 D9「只改 parts.json」的範圍，已在驗收報告與修改紀錄標示。

