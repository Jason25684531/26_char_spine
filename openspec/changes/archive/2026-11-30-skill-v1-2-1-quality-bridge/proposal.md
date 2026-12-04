# Proposal

## Why

v1.2.0 留下四個缺口。完整測試與 Codex 一條指令驗收被記憶體不足中斷，而且無法續跑。部件邊界仍是目測多邊形。生成式補圖「數值通過但肉眼有瑕疵」（E2 手心花瓣）仍會被標成通過，E1 身體補不起來。產出的 Spine JSON 沒有自動匯入、開啟與安全更新的路徑，安裝也要手動解壓。v1.2.1 把「觀察、診斷、修正、驗證、回退」寫進程式與 Skill，並補上最小可行的 Spine Bridge 與安裝檢查。

## What Changes

- **中斷續跑**：`c2s run --resume` 依階段紀錄跳過已完成且輸入未變的階段；生成式補圖在生成前登記嘗試次數，中斷不重置；分批測試執行器有檢查點、可續跑，記憶體不足時先存進度再停。
- **部件邊界貼齊**：多邊形部件在看得見的邊界窄帶內用 GrabCut 貼齊影像邊緣；逐部件驗證，沒有改善就自動還原成原多邊形。
- **生成式補圖**：新增遮擋物殘留檢查、原始生成檔 SHA-256 與來源比對、退步時保留舊成果、`--reopen`（留下理由才可重開已用盡的部件）、`--rollback`；拒絕時回傳下一次該換的策略；Prompt 明確禁止遮擋物。
- **四層品質關卡**：數值（Layer 1）、AI 目視判定 `c2s review`（Layer 2）、動畫壓力量測（Layer 3）、交付檢查（Layer 4）。目視判定為不通過會撤回該補圖並計一次失敗；未判定或不確定時不得為 PASS。
- **Spine Bridge 原型**：`c2s doctor`（環境、Codex、image_gen、Spine 版本與授權）、`c2s spine import`（另存新版本，不覆蓋既有專案）、`c2s spine open`、`c2s spine sync`（單一部件 PNG 原子替換並保留上一版）。沒有完整版授權時真實匯入為 BLOCKED。
- **安裝**：`install.ps1` 檢查依賴、安裝 Skill 到 Codex／Claude 的搜尋位置、在 Skill 資料夾外建立共用執行環境，支援重複安裝、更新與移除；啟動器優先使用這個執行環境。
- **交付**：`scripts/release_gate.py` 彙整 11 項關卡為 PASS／FAIL／BLOCKED／NOT_TESTED；未全部通過只能稱候選版本。

不做：桌面 GUI、Web、Spine 原生 Plugin、多模型分流、付費 API、新的大型依賴。雲端許可範圍不變（只有四張面試圖）。

## Capabilities

### New Capabilities

- `mask-refinement`：部件遮罩邊界貼齊與逐部件驗證、還原。
- `quality-gates`：四層驗收與目視判定對狀態的約束。
- `interruption-recovery`：階段續跑、分批測試檢查點、資源不足時的行為。
- `spine-bridge`：環境檢查、匯入版本化、開啟專案、圖片安全更新。
- `skill-installation`：一鍵安裝、更新、移除與執行環境位置。

### Modified Capabilities

- `generative-repair`：新增生成前登記、遮擋物殘留、來源指紋、退步保護、重開與還原。這個能力由尚未封存的 `skill-v1-2-quality-first` 引入，此處以新增需求表示。

## Impact

- 程式：`image_processor.py`、`fusion.py`、`pipeline.py`、`quality.py`、`validator.py`、`cli.py`、`spine_exporter.py`；新增 `refine_mask.py`、`spine_bridge.py`、`doctor.py`。
- Skill：`SKILL.md`、`references/generative-repair.md`、啟動器 `scripts/c2s.py`；新增 `install.ps1`。
- 工具：`scripts/run_tests.py`、`scripts/release_gate.py`。
- 資料：`provenance.json` 新增欄位（`sha256`、`raw_source`、`pending`、`reopened`、`review`），舊檔相容；工作目錄新增 `run_state.json`、`visual_review/`。
- 依賴：不新增 Python 套件。
