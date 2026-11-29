# Changelog

## 1.4.0（2026-11-29）— 只補動畫會露出的那一圈、圖層去雜訊、Walk／Shake（候選版本）

### 新增
- **露出範圍補圖**（`exposure.py`、`c2s expose`、流程新階段 `expose`）：逐格算出每個部件在交付動畫中實際露出的像素，圖層只留「原圖看得見的像素＋露出圈」，其餘透明。`masks/<部件>.exposed.png`、`expose/draft/`。
- **`exposure_scope` 驗收項目**：補圖之後動畫或圖層順序改過就判 FAIL，要求重算。
- **圖層去雜訊**（`cleanliness.py`、`layer_cleanliness` 驗收項目）：零碎小島歸給看得見的鄰居、部件範圍裡被前方部件蓋住的小洞補進範圍、緊貼前方部件的邊緣染色換回自己的顏色；四項量測有凍結門檻。
- **Walk、Shake 動作**；`--motion` 可用逗號指定多個（`--motion happy,walk`）。半身角色回報不適用。
- **生成工具用不了不計次數**：`c2s prepare --unavailable <部件> --reason`。匯入生成圖時只判露出圈；`gen_inputs/` 只標露出圈。
- 人工補畫素材包的範圍改為露出圈；`repair_tasks.md` 與 `manual/<部件>/README.md` 寫明補圖適用的動畫。
- 列人工時附上「把某根骨頭的幅度降到約 ×N 就不會露出」供參考（不套用）。
- 工具：`scripts/release/check_layout.py`（目錄與命名規範）、`scripts/dev/motion_compare.py`（成品動畫對參考影片）、`scripts/dev/noise_survey.py`、`scripts/dev/manual_compare.py`（新舊規則並列）、`scripts/dev/md_to_pdf.py`。
- 文件：`docs/USAGE.md`、`docs/CONVENTIONS.md`、`docs/reference/Character-to-Spine_Iteration_Report.md`（含 PDF）、`docs/motion/reference_ranges.json`。

### 變更
- **驗收規則（使用者同意，D-90）**：被遮面積超過 35% 不再直接列人工，改看露出圈補得好不好。人工部件數因此下降是換了規則，報告並列舊規則的數字。
- **露出的補圖不再靠縮小動作處理**（D-92）：動作幅度維持設計值；補不好就列人工。
- Happy 的頭髮關鍵影格整組延後 0.08 秒（原本比頭早，和參考影片相反）。
- `scripts/` 分為 `release/` 與 `dev/`；`v131_batch.py` 改名 `batch.py`（每張圖可指定動作）、`v131_compare.py` 改寫為 `manual_compare.py`。
- `.gitignore` 不再忽略 `docs/`、`openspec/`、`examples/`（D-96）。四份說明 PDF 移到 `docs/reference/`。
- `README.md` 依現行流程重寫。

### 移除
- 沒有引用的腳本：`ownership_sheet`、`part_status`、`refpic_motion`、`refpic_sheet`、`refpic_summary`、`seethrough_sheet`、`v130_package`、`v130_overview`、`v130_batch`（與其測試）、`v12_compare`、`rejudge`、`repair_experiment`、`zoom_part`、`qa_slides`、`review_sheet`。

### 未做
- 備援 B1（成對部件鏡射）、B2（本機補圖模型，授權未確認，D-95）。
- 網格變形、眨眼與表情、手肘手腕膝蓋關節。
- 原生 `.spine` 驗證（仍需完整版 Spine）。

### 驗收
- 見 `docs/acceptance/v1.4.0/ACCEPTANCE_REPORT.md`。

## 1.3.1（2026-11-29）— 拆補圖品質：像素歸屬（候選版本）

### 新增
- **像素歸屬（Ownership Map）**（`ownership.py`）：每個前景像素歸一個部件或 Unknown、帶可信度；Visible／Amodal／Repair 三張遮罩保留 alpha，寫在 `masks/`。多邊形只當提示，不影響完整輪廓。左右成對部件共用圖層、依位置分（K-59）。
- **材質檢查**（`material.py`）：改判像素與補圖候選都要符合部件材質；新策略 `seethrough-material`（只換抄自遮擋物的顏色）。
- **同角色參考圖對位**（`reference.py`、`--reference`）：相似變換，原貌／輪廓／材質三項驗收，不連網。
- **人工補畫素材包**（`manual_kit.py`、`manual/<部件>/`）。
- **快取診斷**（`scripts/dev/diagnose_candidates.py`）：顏色、結構、材質、輪廓四類證據。
- **資源檢查與單 seed 優先**：記憶體不足不啟動分解（`ResourceShort`）；`scripts/release/batch.py` 依試點結論啟動各類別、延後重試、三次 BLOCKED、可續跑。
- **工項清單**（`scripts/release/checklist.py`）與保護測試（`tests/test_guardrails.py`：凍結門檻、動畫幅度、角色專用規則）。
- `docs/ROADMAP.md`：拆補圖品質最優先；暫停 Web UI 與新動畫。

### 變更
- 沒採用圖層候選的部件，補圖範圍退回 v1.2.1 的定義（D-84）。
- v1.3.0 的 `reassign`／`owners`／`extend` 保留（取代證明只部分成立），`C2S_OWNERSHIP=0` 回到舊路徑。

### 驗收
- 面試四張人工補畫部件合計 ≤ 6：**FAIL**（見 `docs/acceptance/v1.3.1/ACCEPTANCE_REPORT.md`）。

## 1.2.1（2026-11-28）— Quality Fix + 自主修正 + Spine Bridge 預研

### 新增
- **自主修正循環寫進程式**：`c2s prepare --begin`（生成前登記，中斷也算一次）、`--reopen <部件> --reason`（用盡後需附理由才能重開）、`--rollback`（回到上一個通過的成果）、`--strategy`；未通過時回傳下一個策略（`mask` → `mask-local` → `reference`），同一部件不重複建議。
- **目視判定是狀態的一部分**：`c2s review <部件> --verdict pass|fail|unsure --note --by`；`prepare` 為每個生成式補圖輸出 `visual_review/<部件>.png`；`validate` 新增 `visual_review`（未判定 NOT_TESTED、不確定 BLOCKED）；`fail` 會撤回補圖並計次。
- **來源指紋**：每次匯入記錄 SHA-256，並在 `$CODEX_HOME/generated_images` 找相同檔案；找不到標「來源未驗證」。同一檔案重複匯入只算一次。
- **退步保護**：新的通過結果比目前採用的差時不取代。
- **部件邊界貼齊**（`refine_mask.py`，D-65）與下層縫隙偵測（`underlay_gaps`，D-66）。
- **中斷續跑**：`c2s run --resume`（D-67）；`scripts/release/run_tests.py` 分批測試、檢查點、續跑、記憶體下限。
- **動畫壓力量測**（Layer 3）：`validate` 直接量交付的 Spine JSON 的腳下沉與循環接縫跳動，超過門檻為 FAIL。
- **Spine Bridge 原型**：`c2s doctor`、`c2s spine import|open|sync`（匯入另存新版本、單一部件 PNG 原子替換並保留上一版）。Spine 偵測加入 Windows 安裝登錄。
- **安裝**：`install.ps1`（檢查依賴、安裝 Skill 到 `~/.agents/skills`／`~/.claude/skills`、在 `%LOCALAPPDATA%\character-to-spine\runtime` 建共用執行環境、重複安裝、更新、`-Uninstall`）；啟動器優先使用共用執行環境。
- `scripts/release/release_gate.py`：11 項發佈關卡彙整，沒有證據不得為 PASS。

### 變更
- 融合對齊改為雙錨點：部件自己看得見的像素太少時，用被遮區周圍的整個畫面對齊與查核。
- 生成式補圖的紀錄與狀態搬到 `gen_repair.py`；`image_processor` 保留相容的匯入位置。

### 未採用
- 遮擋物殘留的數值指標：校準後沒有鑑別力（D-64），改由目視判定把關。

### 實測中發現並修正
- 邊界貼齊：累積面積變化上限、不得吃掉下層部件一半以上可見像素、鎖住與結構父部件的關節重疊。
- 目視判定保留全部紀錄：每位判定者取最新一筆、不同判定者取最嚴（D-70）。
- 安裝戳記與續跑指紋改用內容雜湊：同版本重新打包或程式改變時會更新、會重做。
- 圖層改變時刪除過期的驗證報告。

### 驗收
- 發佈關卡：候選版本（8 PASS、2 FAIL、1 BLOCKED），見 `docs/acceptance/v1.2.1/RELEASE_GATE.md`。

## 1.2.0（2026-11-27）— Codex-first / Quality First

### 新增
- **生成式補圖**：`c2s prepare --generated <部件>=<PNG> --prompt "..."`。Codex 內建 `image_gen` 生成，Python 對齊、只取被遮住的像素、原圖看得見的像素不變，並判定可見區誤差、接縫、遮擋者複製、覆蓋率；連續 3 次未通過 → needs_manual（D-60）。
- `c2s consent <圖片>`：記錄使用者對雲端處理的明確許可；沒有許可時拒絕匯入雲端生成圖。
- `prepare` 為需要補圖的部件輸出 `gen_inputs/<部件>.png`（被遮區塗洋紅色），直接交給 image_gen 編輯。
- 來源紀錄 `<圖名>.overrides/provenance.json`：原圖、部件、prompt、工具、每次量測與判定、許可；未通過的融合結果也保留供人工判斷。
- parts.json 選填 `motion_overrides`：自然語言「更活潑」「頭髮多擺」轉成倍率，接觸約束仍優先。
- 品質檢查 `occluded`：舉起的手被頭髮、帽子蓋住（K-39），不觸發縮幅。
- Skill：Codex 用法（`$character-to-spine`、專案 `.agents/skills/`）、生成式補圖流程、一句話修改、`references/generative-repair.md`。
- 工具：`scripts/dev/video_motion.py`（參考影片動作分析）、`scripts/repair_experiment.py`、`scripts/rejudge.py`、`scripts/v12_compare.py`。

### 變更
- Idle／Happy 模板依四支參考影片重寫（D-61）：Idle 1.3 秒、頭部起伏約 2.4%；Happy 蹲→起跳→落地緩衝→小彈跳，單手舉到水平以上 45° 左右交替。
- 曲線切線改單調插值，循環接縫與穿越點保留速度；預覽解真正的 bezier（D-63）。
- 蹲下、落地時腳不沉進地面（v1.1 下沉 4% 角色高度 → 0）。
- 非必要部件預設樞軸改在與父部件相接處。
- 自動縮幅下限 ×0.5 套用到所有異常（D-62，取代 D-53）。

### 未變
- OpenCV 補圖、`--replace` 人工匯回、Claude Code 用法與 v1.1 相同；沒有 image_gen 時流程與 v1.1 一致。

## 1.1.0（2026-11-27）
- 特效收進 `fx` 圖層、邊緣細節自動併入部件（D-51）；Happy 舉手依初始姿勢（D-52）；露出縮幅下限（D-53）；回報語言提醒。

## 1.0.0（2026-11-24）
- 第一個可安裝的 Character-to-Spine Skill：分析、拆圖、OpenCV 補圖、骨架、Idle／Happy、逐格品質檢查、Spine JSON、Python 模擬預覽。
