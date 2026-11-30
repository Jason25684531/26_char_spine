# Agent 狀態（Checkpoint）

新的 session 先讀這份，再看 `git log`、`docs/SKILL_V1_REPORT.md`、`docs/KNOWN_ISSUES.md`。不要重新規劃整個專案。

## 最後更新：2026-11-30（Skill v1.4.1 候選版本）

**OpenSpec change `skill-v1-4-1-delivery-quality`**（40/41 工項，5.4 未完成）。先讀 `docs/acceptance/v1.4.1/ACCEPTANCE_REPORT.md`。

- 成品工作目錄：`output/v1.4.1/acceptance/<角色>`；輸入在 `output/v1.4.1/src/`（修正後的 parts.json 已寫回 `examples/real/`、`Ref_pic/`）；發佈資料夾 `output/v1.4.1/deliverable/Character-to-Spine-Deliverables-v1.4.1/`。
- 數值：七張目標圖 18 段動畫逐動作結論全部 PASS，完整回歸 495 passed。盲審：兩位都過 7／18，未全數通過；03_cyber_gambler 修了三輪仍不過。
- 三個部件用程式產生的覆寫圖（D-101）：人物 拷贝 arm_r、预中奖 body、03 hair_back。重跑 prepare 不會重做它們。
- Codex 生圖用 `codex exec -s workspace-write -c "sandbox_workspace_write.writable_roots=[...character-to-spine]"`；7 次都沒被採用（K-81）。
- 重產證據：`scripts/dev/{noise_survey,seam_survey,motion_compare,manual_compare,repair_sources,review_sheets,showcase,version_gallery}.py`；打包 `scripts/release/package_deliverables.py`。
- 背景作業會被系統以記憶體不足停止：長時間工作用 PowerShell `Start-Process` 分離執行，再以前景的 until 迴圈等完成檔。
- `.gitignore` 檔尾仍有 `openspec/*`、`docs/*`、`examples/*` 三行（與 D-96 的記載不一致，未處理，等使用者決定）。本次沒有 commit。
- 未做：5.4 的四次 Agent 實跑、原生 `.spine`、表情與關節（K-77）。

## 最後更新：2026-11-29（Skill v1.4.0 候選版本）

**OpenSpec change `skill-v1-4-0-exposure-driven-pipeline`**。先讀 `docs/acceptance/v1.4.0/ACCEPTANCE_REPORT.md`、`docs/reference/Character-to-Spine_Iteration_Report.md`、`docs/USAGE.md`、`docs/CONVENTIONS.md`。

- 做法：被擋住的區域只補交付動畫會露出的那一圈（`exposure.py`，流程階段 `expose`），其餘透明；驗收規則隨之修改（D-90，使用者同意）。露出不再靠縮小動作處理（D-92）。
- 成品工作目錄：`output/v1.4.0/acceptance/<角色>`；輸入在 `output/v1.4.0/src/`；審查用的檢視圖與並排影片在 `output/v1.4.0/review/`。舊素材全部在 `output/_archive/`（清單 `MANIFEST.md`，沒有刪除任何檔案）。
- 重跑：`python scripts/release/batch.py --config docs/acceptance/v1.4.0/batch.json --out output/v1.4.0/acceptance`，再跑 `scripts/dev/manual_compare.py`、`noise_survey.py`、`motion_compare.py`（指令見 `docs/USAGE.md` 第 7 節）。
- `scripts/` 已分成 `release/` 與 `dev/`；`python scripts/release/check_layout.py` 檢查目錄規範。測試用 `python scripts/release/run_tests.py --name <名稱> [--resume]`。
- 參考影片已由使用者改名：`walk.mp4`（原 bandicam）、`Happy.mp4`（原 錄製_2026_11_19）、`shark.mp4`（原 亡灵角色）、`04.mp4`（原 錄製_2026_11_24，不參考）。`docs/motion/track_boxes.json` 與 `reference_ranges.json` 已改用新檔名。
- 未實作：備援 B1 鏡射、B2 本機補圖模型（K-70）；網格變形、表情、肢體關節（K-77）；原生 `.spine`（需完整版）。
- `.gitignore` 不再忽略 `docs/`、`openspec/`、`examples/`（D-96）。本次沒有 commit。

## 最後更新：2026-11-29（Skill v1.3.1 候選版本）

**OpenSpec change `skill-v1-3-1-ownership-decomposition`**，分支 `feat/v1-3-1-ownership`，改動前的原始碼在 git tag `v1.3.1-pre-ownership`。先讀 `docs/acceptance/v1.3.1/ACCEPTANCE_REPORT.md` 與 `checklist.json`（`python scripts/release/checklist.py report --out ...` 重新產生）。

- 成品工作目錄：`output/v131/new/<角色>`（3D、2D 全身，新路徑）、`output/v131/bust_legacy/<角色>`（半身類依批次規則用原有引擎）；`output/v131/rejected/01_magician_newpath` 是不交付的新路徑版本。補圖紀錄在 `output/v131/new_src/<圖名>.overrides/provenance.json`（兩位審查者：`claude-opus-5.5`、`second-reviewer-opus`）。
- 未完成：06_ 的 See-through 分解（GPU，兩次被系統記憶體保護終止，依規定等使用者指示再跑：`python scripts/release/batch.py --config docs/acceptance/v1.3.1/batch.json --out output/v131/new` 會從中斷處續跑）。
- 未實作：`--draft-from seethrough`、物品拆分、OpenCV／SAM 拆圖備援、完整部件重建、鏡射（K-67）。`C2S_OWNERSHIP=0` 回到 v1.3.0 的分界校正。

## 最後更新：2026-11-28（Skill v1.2.1 候選版本）

**OpenSpec change `skill-v1-2-1-quality-bridge`**（`openspec/` 被 .gitignore 排除；可交付快照在 `output/snapshots/v1.2.1-specs-and-acceptance.zip`）。發佈關卡 `python scripts/release/release_gate.py`：8 PASS、2 FAIL（補圖品質）、1 BLOCKED（Spine 授權）。

- 先讀 `docs/acceptance/v1.2.1/ACCEPTANCE_REPORT.md`。測試用 `python scripts/release/run_tests.py --name <名稱> [--resume]`，不要一次跑完整 pytest（這台機器可用記憶體常低於 1 GB）。
- Claude Code 的背景作業常因記憶體不足被系統停止，但 `codex exec` 子程序會繼續跑完：先查程序是否還在，不要重啟。
- 補圖狀態在 `examples/real/<圖名>.overrides/provenance.json`：E1 body、预中奖 arm_r 都已用盡（各重開過），再試需要使用者要求並附理由。
- 已安裝到使用者層級：`~/.agents/skills`、`~/.claude/skills`、`%LOCALAPPDATA%\character-to-spine\runtime`（`install.ps1 -Uninstall` 移除）。
- 下一步：K-50（遮擋物邊緣殘影）、K-52（生成工具重畫遮擋物）；Ref_pic 許可；完整版 Spine。

## 最後更新：2026-11-27（Skill v1.2.0，Codex-first）

**OpenSpec change `skill-v1-2-quality-first`**（`openspec/` 被使用者的 .gitignore 排除，只存在本機）。tasks.md 已標實際狀態；未勾的是 3.4、4.3、4.6、4.7、5.3、5.7、6.2～6.4、6.6、6.7。

- 生成式補圖：`c2s consent` → `gen_inputs/<部件>.png`（洋紅標記）→ Codex 內建 image_gen → `c2s prepare --generated`。融合與門檻在 `fusion.py`（D-60，門檻凍結）。實驗腳本 `scripts/repair_experiment.py`、重算 `scripts/rejudge.py`，結果 `output/experiments/`、報告 `docs/acceptance/v1.2.0/ACCEPTANCE_REPORT.md`。
- 四張面試圖已有使用者雲端許可（`examples/real/<圖名>.overrides/provenance.json`）。Ref_pic 六張沒有。
- 動畫：模板依 `docs/motion/reference_analysis.md`（D-61）；Spine-SKILL 對照 `docs/motion/spine_skill_mapping.md`（D-62、D-63）。
- 比較：`scripts/v12_compare.py`，v1.1 基準在 `output/v11_base/`、v1.2 在 `output/v12/`（c1 人、c2 人物 拷贝、c3 转场2、c4 预中奖）。
- 注意：`docs/*` 在 .gitignore 中，新文件需 `git add -f`。改 Skill 後重跑 `build_skill.py` 並更新 `.claude/skills/` 複本（`test_skill_copies_identical`）。
- 下一步：人工補 人.png body（或採用 `overrides/generated/*_fused.png` 候選）；取得 Ref_pic 許可後驗證 19→≤9；完整版 Spine（K-01）。

## 最後更新：2026-11-24（Skill v1.0）

**交付物**：`dist/character-to-spine-skill-v1.0.0.zip`（`scripts/release/build_skill.py`）與 `Character-to-Spine-Deliverables/`（`scripts/release/package_deliverables.py --chars output/generalization/{ren,zc2,rq,yz}/work`），兩者都不進版控、可重建。實測報告 `docs/SKILL_V1_REPORT.md`。

- Skill 正本 `skills/character-to-spine/`：`SKILL.md`、`references/parts-format.md`、啟動器 `scripts/c2s.py`。改完要重跑 `build_skill.py`，再把 `dist/character-to-spine/` 複製到 `.claude/skills/`、`.codex/skills/`（`test_skill_copies_identical`）。
- 新使用者驗收：`python scripts/release/acceptance.py <圖片> [--slash]`（真正的 `claude -p`，照 README 解壓 zip）。
- 泛化：`scripts/release/generalization.py`，快照 `v1_before`（HEAD 基準）、`v1_final`（N1–N4 第一次執行）、`v1_final2`（影子修正後）。N1–N4 已用過，下一輪要新的保留集。
- 測試：153 passed。
- 唯一外部阻礙仍是完整版 Spine（K-01）。其餘未解見 KNOWN_ISSUES K-31～K-38。
- **不要在 Skill session 執行期間重建 `dist/`**：沙盒會複製到半成品（yz 第一次失敗的原因）。

## 前一階段：2026-11-24（泛化測試）

**OpenSpec change `character-generalization`**：泛化測試集、Skill 實測、`unsupported`／`absent`、`role: ground`。結果與待辦見 `docs/GENERALIZATION_TEST_REPORT.md`；下一步依該報告第 10 節，先修 K-24（破洞誤判）與 K-28（持物骨架顛倒），再用**新的**保留集驗證（H1–H4 已用過）。

- 泛化執行器：`scripts/release/generalization.py`（skill／run／snapshot／report）；manifest、目視紀錄在 `examples/generalization/`；證據匯出 `scripts/dev/export_generalization_docs.py`。
- 測試：148 passed。
- 審查時發現先前報告沒提到的實況：preset 只有一個、pivot 預設是外框比例、motion_metrics 只量 attach 接觸點、`examples/real/` 四張圖是同一個角色。

## 前一階段：2026-11-23

**分支**：`feat/character-to-spine-mvp`（尚未合併到 `main`）

**環境**：
- 一律使用專案虛擬環境：`.venv\Scripts\python.exe -m pytest -q`、`.venv\Scripts\c2s.exe`（使用者要求：安裝與測試前先建立並使用虛擬環境）。
- `.venv` 用 `uv venv` 建立，`ensurepip` 補上 pip，`pip install -e ".[dev]"` 安裝。

**OpenSpec change**：
- `character-to-spine-mvp`：55/56，只剩 7.7（BLOCKED，需完整版 Spine）。
- `quality-hardening`：資料管理、補圖風險、動畫品質、接觸約束、自我修正。見其 `tasks.md`。
- `animation-liveliness`：樂器帶動手與撥弦節奏、需人工草稿納入自我修正、修補優先順序報告、Spine 匯入說明。爬坡實驗的每一步記在 `.audit/final-animation-quality.tsv`（不進版控）。

**素材與產物**：
- 永久素材在 `examples/real/`：圖片、`<圖名>.parts.json`，以及有人工修補時的 `<圖名>.overrides/`。
- `output/` 全部可刪，`c2s run examples\real\人.png --workdir output\ren` 會重建出相同結果。
- 交付目錄由 `scripts/release/package_deliverables.py --chars output\ren output\zc2` 產生，不進版控。

**測試**：114 passed（約 4 分鐘）。

**待使用者決定**：DECISIONS D-36。目前預設：需人工部件的草稿在補畫前不露出，代價是转场2 捧花的手動作變小。要改回優先活潑度，回退 `quality._context` 的 `exposure_parts` 中 `needs_manual` 那個條件。

**未達成**：撥弦手最大位移 ≥13px（目前 5.1px）。限制依序是吉他草稿，其次是 9px 的接觸容許值（KNOWN_ISSUES K-18）。補好吉他後重跑即可提升；全部補好後再試 H1。

**品質流程**：`c2s run` 依序執行 analyze → prepare → rig → animate → refine → validate → preview。
- refine 負責逐格品質檢查、自我修正，結束時 export。
- 門檻與校準依據見 `DECISIONS.md` D-31、D-32。

**唯一外部阻礙**：完整版 Spine（K-01）。到位後：
1. 設定 `SPINE_EXE` 指向 `Spine.com`，執行 `c2s run <圖片> --workdir <目錄> --spine-version <實際 Editor 版本>`。refine 結束時會 export 並匯入。
2. 若往返驗證 FAIL，先看 K-10（`-e json` 寫法）。
3. 人工在 Editor 開啟、修改關鍵影格，結果記入 `TEST_RESULTS.md`。
4. 重跑打包腳本，勾選 7.7，再 `openspec archive`。

**待使用者決定**：
- 是否親自執行 `/pstack:interrogate`、`/pstack:show-me-your-work`（Agent 無法呼叫）。
- 是否補畫 `repair_tasks.md` 列出的部件。

**版控**：`.claude/`、`.codex/` 被使用者排除；修改 Skill 時改 `skills/character-to-spine/SKILL.md`，再複製到兩處。

**pstack**：`tdd`、`poteto-mode`、`architect`、`interrogate`、`show-me-your-work` 都只能由使用者親自輸入；工程審查改由獨立子代理進行。
