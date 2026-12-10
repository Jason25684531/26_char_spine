# Proposal：v1.5.2_v2 資料安全修正

## Why

2026-12-05 的整個 repo 稽核（`docs/acceptance/v1.5.2/ponytail_audit_1205.md`）找到幾條會讓使用者的成果或人工修補圖在沒有提示下消失的路徑。它們各自只要改幾行，但都沒有測試。交付品質要先守住「不弄丟東西」。

## What Changes

- **High Quality 專案續跑不再重做**：做完的 High 專案用 `--resume` 時被當成中斷，圖層會被裁回露出圈再重建，而且沒有備份。改成 High 專案以自己的完成紀錄判斷。
- **APP 匯入同檔名的另一張圖不再蓋掉舊專案**：改用不重複的資料夾名稱。
- **人工補畫素材包清理只刪自己產生的檔**：美術放在素材包資料夾裡的 PSD 不再被一起刪掉。
- **重新分析保留 Mesh 設定與工作目錄裡的動畫參數**。
- **採用生成圖前先備份人工修補圖**；備份檔名帶時間，不再只留一層。
- **續跑的指紋看對人工修補資料夾**：部件清單放在別的資料夾時，人工修補圖不再被忽略。
- **在複製出來的工作目錄更新參數，不再寫回原專案的來源檔**。
- **APP 匯出取專案鎖**。
- **`--regenerate` 的備份包含圖片旁的人工修補資料夾**。
- **沒有輸入圖時 `prepare --begin` 不扣產圖次數**。
- **`c2s prepare --quality high` 不搭 `--replace` 時回報錯誤**，不再默默當成 Standard。

每一項都先寫一個會失敗的測試，再修。

不做：取消長工作（AI 重試、Java 下載）、偵測 AI 工具的逾時、帳號名稱超出字碼頁時的 Java 路徑。這三項改動較大，寫進已知問題。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `interruption-recovery`：新增 High Quality 專案的續跑判斷、續跑指紋涵蓋實際的人工修補資料夾、重新生成的備份範圍。
- `asset-persistence`：新增人工放入的檔案與設定不被自動流程刪除或覆蓋的要求。
- `project-lock`：新增 APP 匯出也受專案鎖保護。
- `generative-repair`：新增採用前備份人工修補圖、沒有輸入圖時不計次。

## Impact

- 程式：`pipeline.py`、`hq.py`、`manual_kit.py`、`analyzer.py`、`gen_repair.py`、`image_processor.py`、`incremental.py`、`cli.py`、`src/character_to_spine_assistant/service.py`。
- 測試：`tests/test_resume.py`、`test_manual_kit.py`、`test_mesh_rebuild.py`、`test_generative.py`、`test_incremental.py`、`test_assistant_service.py`、`test_cli.py` 各加一到兩條。
- 行為：`c2s prepare --quality high` 單獨使用時由靜默忽略改為結束碼 2 與說明。其餘是原本就該有的保護。
