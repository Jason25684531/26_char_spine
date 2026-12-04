# Tasks

## 1. 比測準備（不改 src/）

- [ ] 1.1 在 `docs/DECISIONS.md` 記錄：使用者同意以 Kaggle 私人 notebook 處理面試四張、範圍、刪除方式；驗證：新增一筆決策且日期為當日
- [ ] 1.2 把四張圖的 v1.3.1 工作目錄與補圖紀錄複製到 `output/v140/bakeoff/<候選>/<角色>`，對四張圖各執行 `c2s consent`；驗證：複本的 `provenance.json` 有許可紀錄，原本的 v1.3.1 紀錄雜湊不變
- [ ] 1.3 寫 `docs/acceptance/v1.4.0/bakeoff_plan.md`：6 個試點部件、Go 條件、時間與 Kaggle 用量上限、四個候選；驗證：檔案在跑任何候選之前已提交（git 時間早於第一個結果檔）
- [ ] 1.4 寫 `scripts/v140_bakeoff_bundle.py`：由複本工作目錄的 `gen_inputs/`、`masks/` 產生每個試點部件的輸入（裁切圖、去除遮罩＝前面全部部件的聯集並外擴、清單含雜湊）；附一個測試：遮罩不含部件看得見的像素、清單雜湊與檔案相符
- [ ] 1.5 寫 `scripts/v140_synthetic_occlusion.py`：依設定檔把遮擋物貼到看得見的區域，輸出測試圖、遮罩與原圖答案，並計算 OpenCV 基準誤差；附一個測試：遮罩外的像素與原圖相同

## 2. 線上執行

- [ ] 2.1 建立 Kaggle 私人 notebook 與私人 dataset，各候選先跑一個部件，記錄峰值顯存與耗時；驗證：`docs/acceptance/v1.4.0/resources.md` 有四個候選各一列（跑不動的標 BLOCKED 與錯誤訊息）
- [ ] 2.2 C0：以 See-through 全精度 1280 重跑四張，輸出原始圖層；驗證：輸出檔下載到 `output/v140/bakeoff/c0/` 並有雜湊清單
- [ ] 2.3 C1、C2、C3：對 6 個試點部件與 8 個人造遮擋測試點出圖，每個部件最多 3 個實質不同的設定，設定寫入清單；驗證：每個候選的輸出目錄有原始輸出檔與設定清單
- [ ] 2.4 把 notebook 檔存進 `scripts/kaggle/`（不含素材與權重）；驗證：notebook 內沒有本機絕對路徑與帳號資訊

## 3. 本機判定

- [ ] 3.1 各候選各部件：`c2s prepare --reopen`（寫明方法）→ `--begin` → `--generated ... --strategy mask-local` 匯入原始輸出；驗證：複本 `provenance.json` 每次嘗試都有四項量測與 pass／reject
- [ ] 3.2 計算人造遮擋測試誤差並與 OpenCV 基準比較；驗證：`docs/acceptance/v1.4.0/synthetic.md` 有 8 個測試點 × 候選的表格
- [ ] 3.3 數值通過的補圖由兩位獨立審查者（不同的子代理，不告知候選名稱）以 `visual_review/` 的圖判定，並以 `c2s review` 記錄；驗證：每張圖有兩筆判定與看到的內容
- [ ] 3.4 寫 `docs/acceptance/v1.4.0/BAKEOFF_REPORT.md`：逐候選逐部件結果、人造遮擋結果、資源、Go／No-Go 結論與證據路徑；驗證：結論可由表格中的數字依 1.3 的 Go 條件重算得出
- [ ] 3.5 No-Go 時：在 `docs/KNOWN_ISSUES.md` 記錄各候選失敗原因，在 `docs/ROADMAP.md` 把面試四張改為人工補畫結案，本變更到此結束（第 4～6 組標為不執行並寫明原因）；驗證：兩份文件有對應條目

## 4. 去除遮擋物策略（Go 之後）

- [ ] 4.1 `gen_repair` 新增策略 `occluder-removal`、新的來源與狀態對應，來源紀錄含模型、版本、授權、執行位置；測試：匯入一張合成的去除結果後，紀錄有這些欄位且 prepare 不報錯
- [ ] 4.2 新策略的匯入不得放寬判定：測試以一張被遮區留有遮擋物顏色的合成圖驗證會被拒絕；`tests/test_guardrails.py` 不修改且通過
- [ ] 4.3 依遮擋順序處理：測試以三層合成圖驗證後方部件的補圖不含前方兩層的顏色；前方部件未通過時後方部件不採用並在訊息中指名
- [ ] 4.4 用盡三次仍未通過時列入人工補畫，素材包的最佳候選是量測最好的一次；測試覆蓋
- [ ] 4.5 更新 `skills/character-to-spine/references/generative-repair.md` 與 `SKILL.md` 的補圖一節；驗證：文件中的指令照抄可執行

## 5. 外部運算交接（Go 之後）

- [ ] 5.1 `c2s prepare` 新增匯出輸入包的參數（把 1.4 的腳本移入套件）：沒有許可時拒絕且不產生檔案；測試覆蓋有許可與沒有許可兩種情況
- [ ] 5.2 輸入包內容檢查：測試驗證沒有其他角色的素材、沒有絕對路徑、清單每個檔案有雜湊
- [ ] 5.3 `c2s prepare` 新增匯入結果目錄的參數（仿參考圖匯入的流程）：清單對不上的檔案被拒絕且不改動任何部件；測試覆蓋
- [ ] 5.4 `pipeline` 的 prepare 指紋納入結果目錄；測試：放入新結果後 `c2s run --resume` 會重做 prepare，沒有結果時流程照常完成且部件維持原狀態
- [ ] 5.5 `c2s doctor` 新增外部補圖一列，`docs/acceptance/v1.4.0/LICENSES.md` 列出採用模型的授權；驗證：`c2s doctor` 輸出包含該列

## 6. 驗收

- [ ] 6.1 以勝出的候選對面試四張 16 個部件完整執行（匯出 → Kaggle → 匯入 → 兩位審查者）；驗證：`python scripts/v131_compare.py --out docs/acceptance/v1.4.0/compare.md` 產出人工部件數
- [ ] 6.2 Ref_pic 六張（含 06_）重跑，確認沒有任何一張比 v1.3.1 多人工部件；驗證：`compare.md` 逐張列出前後數字
- [ ] 6.3 完整回歸 `.venv\Scripts\python.exe scripts/run_tests.py --name v140 --resume` 與 `openspec validate skill-v1-5-0-occluder-removal-repair --strict`；驗證：0 failed、valid
- [ ] 6.4 寫 `docs/acceptance/v1.4.0/ACCEPTANCE_REPORT.md`：每個關卡 PASS／FAIL／BLOCKED／NOT_TESTED 與證據；面試四張 > 6 時標 FAIL 並列出剩餘部件，不宣稱完成
- [ ] 6.5 刪除 Kaggle 上的 dataset 與 notebook 輸出；驗證：報告中記錄刪除時間

## Workflow follow-up

- 階段 0 結束後，把 `BAKEOFF_REPORT.md` 交給使用者確認 Go／No-Go，再開始第 4 組。
- 驗收後執行 `/openspec-verify-change` 與 `/ponytail:ponytail-review`，通過後才歸檔。
