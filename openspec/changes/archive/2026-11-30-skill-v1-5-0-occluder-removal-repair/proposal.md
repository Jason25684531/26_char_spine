# Proposal：Character-to-Spine v1.4.0 補圖改為「去除遮擋物」，先比測再開發

## Why

v1.3.1 面試四張人工補畫部件 16，目標 ≤ 6（FAIL）。紀錄顯示卡關點不是拆圖，而是補圖這一步的「問法」與「算力」：

- **問法**：目前試過的兩類方法都是「把洞填起來」。See-through 是動漫分層模型，在 3D 角色的被遮區畫出遮擋物或憑空花紋（K-65，材質抄遮擋物 20～63%）；Codex image_gen 沒有像素級遮罩，22 次中 12 次整張重畫對不準、7 次把遮擋物畫回去、3 次貼回有邊（`docs/handoff/IMAGEGEN_HANDOFF.md` 第 3 節）。「把擋在前面的東西從整張圖去掉」這個問法從未試過，而它有專門訓練的開源模型。
- **算力**：開發說明書的 Plan B（較高資源環境，用來區分「量化／解析度限制」與「模型本身能力」）從未執行；1280 與全精度的畫質比較是 NOT_TESTED（K-56）。也就是「繼續優化現有方法是否有用」至今沒有證據，只有推論。
- **免費資源已存在**：Kaggle 免費額度是 2×T4（各 16 GB 顯存）、29 GB RAM、每週約 30 小時，足以跑 8 GB 筆電跑不動的模型。

結論：兩條路都不該憑感覺選。先花 1 天、不改 `src/`，用同一批部件、同一組凍結門檻做一次比測；有證據才投入開發，沒有就以人工補畫結案。

## What Changes

**階段 0｜比測（1 天上限，不改 `src/`）**

- 在免費線上 GPU（Kaggle）跑四個候選，對同一批試點部件出圖，結果以檔案帶回本機，用既有 `c2s prepare --generated` 匯入、既有凍結門檻判定、兩位審查者目視：
  - 對照組 C0：See-through 全精度 1280（回答「優化現有方法有沒有用」）。
  - C1：Qwen-Image-Edit-2511（Apache-2.0），以遮罩限定範圍去除遮擋物。
  - C2：FLUX.2 klein 4B（Apache-2.0），只畫部件本身／去除遮擋物。
  - 對照組 C3：ObjectClear（僅限非商業授權）：專門去除物件的模型，只用來判斷「專用模型是否更好」，不進產品。
- 新增「人造遮擋測試」：把遮擋物貼到角色原本看得見的地方，請候選還原，與原圖比對。這是唯一有標準答案的量測。
- 產出一份比測報告與 Go／No-Go 結論。No-Go 時本變更在此結束，面試四張走人工補畫素材包。

**階段 1｜開發（僅在 Go 之後）**

- 新補圖策略「去除遮擋物」：依 z 順序由前往後，把前面的部件從原圖去除，露出後面的部件，再以既有遮罩切出部件；原圖看得見的像素不變。
- 外部運算交接：`c2s` 匯出一包輸入（原圖裁切、遮罩、指令、清單），在外部機器或線上 notebook 執行後帶回，匯入時核對雜湊。沒有上傳許可時拒絕匯出。
- 16 個部件全部重跑，重算面試四張人工部件數。

**階段 2｜部署鋪墊（依《Skill 安裝與部署說明》）**

- 新引擎是選用模組：不進 Skill ZIP、不進主 `.venv`；`c2s doctor` 回報是否可用；授權寫入 `LICENSES.md`。
- 文件說明三種執行位置：本機（顯存足夠時）、線上 notebook、不使用（Lite）。

**不做**：不調整凍結門檻與動畫幅度；不重寫 Python Core；不做 Web UI；不再追加 See-through 歸屬規則與 Codex image_gen 策略（除非 C0 在比測中勝出）；非商業授權的模型不進產品。

## Capabilities

### New Capabilities

- `repair-engine-evaluation`：新補圖引擎採用前的比測規則（同一批部件、凍結門檻、人造遮擋測試、兩位審查者、Go／No-Go 紀錄）。
- `occluder-removal-repair`：以「去除遮擋物」重建被遮住部件的行為契約（順序、原像素保護、判定、失敗後的去向）。
- `external-compute-handoff`：把補圖運算交給外部機器或線上 notebook 的行為契約（許可、匯出內容、匯入核對、不自動上傳）。

### Modified Capabilities

（無。`openspec/specs/repair-risk` 的量測與門檻不變；v1.2.1～v1.3.1 的補圖規格尚未歸檔，本變更不修改其要求。）

## Impact

- **階段 0**：只新增 `scripts/` 下的比測腳本、一份 Kaggle notebook 與 `docs/acceptance/v1.4.0/` 報告。`src/` 不動。
- **階段 1（Go 之後）**：`gen_repair.py`（新增策略名稱與來源紀錄）、`cli.py`（匯出／匯入參數）、`doctor.py`；`fusion.py` 的門檻與 `tests/test_guardrails.py` 不動。
- **資料外傳**：素材會上傳到 Kaggle（私人 notebook）。沿用 `c2s consent`；這是使用者在本提案中同意的例外（「線上也無妨」），需寫入 `DECISIONS.md`。
- **授權**：Qwen-Image-Edit-2511、FLUX.2 klein 4B 為 Apache-2.0；ObjectClear（NTU S-Lab License 1.0）與 anime-part-split（CC-BY-NC-4.0）僅限非商業，只能當對照組。
- **未驗證**：上述模型在這批 3D 角色素材上的效果、在 T4 上的實際顯存與耗時，都沒有實測；階段 0 就是為了回答這些。
