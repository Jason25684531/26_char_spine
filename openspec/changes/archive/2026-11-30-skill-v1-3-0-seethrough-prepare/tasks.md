# Tasks

重工作（See-through 推論、完整測試、批次重跑）一次只執行一個。測試一律用 `.venv\Scripts\python.exe scripts/run_tests.py --name <名稱> [--resume]`。安裝與測試都在虛擬環境內進行。每一組結束跑該組相關測試，完整回歸在第 9 組。

## 1. 現況保存與基準

- [x] 1.1 檢查 `git status`，把未提交修改與 v1.2.1 交付物打包成 `output/snapshots/v1.2.1-pre-v1.3.0.zip` 並寫 SHA-256，再建立分支 `feat/v1-3-0-seethrough`。驗證：ZIP 與雜湊檔存在，`git stash list` 為空且工作樹內容與打包前相同。
  - 實際：工作樹在開工時已無未提交修改（上一版已提交為 a46e97f）；快照 output/snapshots/v1.2.1-pre-v1.3.0-{source,ignored}.zip 與 .sha256，分支 feat/v1-3-0-seethrough。
- [x] 1.2 以 `scripts/run_tests.py` 跑一次完整測試當基準。驗證：`output/test_runs/v1.3.0-baseline.json` 為 241 passed、0 failed。
  - 實際：241 passed、0 failed、1 skipped（output/test_runs/v1.3.0-baseline.json）。
- [x] 1.3 以 `scripts/v12_compare.py` 的計數法重量四張面試圖在 v1.2.1 的人工部件數並存檔。驗證：`docs/acceptance/v1.3.0/baseline_manual_parts.md` 逐張列出部件名稱與總數，並說明與 18／19 的差異。
- [x] 1.4 把硬體偵測結果（GPU、VRAM、RAM、CUDA、Python、磁碟）存成 `docs/acceptance/v1.3.0/hardware.json`。驗證：檔案內容與 `nvidia-smi` 當下輸出一致。
  - 實際：docs/acceptance/v1.3.0/hardware.json（RTX 4060 Laptop 8188 MB、RAM 16088 MB、Python 3.12.10、See-through 佔用 13.4 GB）。

## 2. See-through 獨立實測（不碰專案程式）

- [x] 2.1 在 `%LOCALAPPDATA%\character-to-spine\seethrough\` clone 官方 Repo 並記錄 commit，以 Python 3.12 建立獨立 venv，安裝 torch 2.8.0+cu128、`requirements.txt`、`requirements-inference-bnb.txt`。安裝前檢查磁碟空間。驗證：venv 內 `torch.cuda.is_available()` 為真，安裝後佔用空間寫入 `hardware.json`。
  - 實際：commit fc4440db；venv 8.0 GB；torch.cuda.is_available() 為真。只裝推論需要的套件（D-71）。
- [x] 2.2 閱讀 Repo 的 LICENSE、NOTICE 與三個模型頁，整理授權與使用限制。驗證：`docs/acceptance/v1.3.0/LICENSES.md` 列出每個元件的授權、來源連結與使用限制。
  - 實際：docs/acceptance/v1.3.0/LICENSES.md。
- [x] 2.3 以官方範例圖執行 `inference_psd_quantized.py`，確認環境可用。驗證：輸出資料夾有各標籤 PNG、`reconstruction.png` 與 `stats.json`，記錄 VRAM 峰值與耗時。
  - 實際：官方 NF4 預設（group offload）兩次失敗，根因主機記憶體；--no_group_offload 成功，740 秒、torch VRAM 峰值 5.34 GB（D-72）。
- [x] 2.4 三張試點以 NF4 1024 執行：`人.png`（3D Q 版全身）、`Ref_pic/05_.png`（2D 全身）、`Ref_pic/01_magician.png`（2D 半身）。實際檢視每個圖層、深度圖與重組圖，量測 VRAM、RAM、磁碟與耗時。驗證：`docs/acceptance/v1.3.0/pilots.md` 附每張的圖層總覽圖、逐圖層座標誤差、目視結論與資源數字。
  - 實際：docs/acceptance/v1.3.0/pilots.md；三張各約 630 秒、torch VRAM 峰值 5.35 GB；3D 頭髮與軀幹失敗。
- [x] 2.5 依 2.4 的實測決定是否提高到 1280：有餘裕時對一張試點跑 1280 比較品質與資源。驗證：pilots.md 記錄比較結果與最終預設解析度，design D2 改為實測值。
  - 實際：1280 每步慢三倍、VRAM 溢出、分頁檔擴大 7.2 GB，中止；預設維持 1024（D-72）。1280 畫質比較 NOT_TESTED。
- [ ] 2.6 在三張試點圖上分別實測肢體分法的三個候選（design D5 用途 B）。驗證：design.md 的 D5 補上各畫風的實測結果與選定方案。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
  - 實際：部分。候選 3（Agent 畫肢體）採用；候選 1（官方 tblr_split／heuristic_partseg）與候選 2 未實測。
- [x] 2.7 決策點：依 2.4～2.6 逐畫風判定用途 A（補圖）與用途 B（拆圖）是否可用，兩者分別記錄。驗證：`docs/DECISIONS.md` 新增一筆含依據的決定。某一畫風不可用時只影響該畫風；用途 A 在三張都不可用才停止第 4 組並記錄阻礙，其餘組繼續。
  - 實際：D-73～D-77。三張都沒有放棄：用途 A 逐部件判定，用途 B 改為以圖層校正可見像素歸屬（D-74）。

## 3. 執行器

- [x] 3.1 新增 `seethrough.py`：硬體偵測、`pick_config`、組指令、子程序執行、記憶體不足時取下一個配置。測試：以假的硬體資料驗證各 VRAM 等級的配置順序與 BLOCKED；以假執行檔驗證指令列與降階重試。驗證：`tests/test_seethrough.py` 通過，不需要 GPU。
  - 實際：tests/test_seethrough.py。
- [x] 3.2 快取鍵與完成判定，指紋併入 `pipeline` 的 prepare 階段。測試：相同輸入第二次不啟動子程序；圖片內容改變會重跑；缺檔的快取被視為未完成。驗證：新測試通過，`tests/test_resume.py` 不退步。
  - 實際：快取鍵含內容、commit、seed、配置階梯。
- [x] 3.3 執行紀錄：把 `stats.json` 與選用配置、GPU 型號、系統記憶體彙整到工作目錄。測試：紀錄含 VRAM 峰值、耗時與配置。驗證：新測試通過。
  - 實際：run.json 與 analysis.json 的 seethrough 欄位。
- [x] 3.4 `c2s doctor` 加入 GPU、VRAM、可用 RAM、磁碟與 See-through 環境檢查，缺少時給中文安裝提示。測試：覆蓋沒有 GPU 與沒有環境兩種輸出。驗證：新測試通過，本機 `c2s doctor` 輸出存檔。
  - 實際：tests/test_doctor.py 新增兩項。
- [x] 3.5 `install.ps1` 新增選用參數安裝 See-through 環境（固定 commit、檢查磁碟、可重複執行、可移除），README 說明。驗證：`tests/test_install.py` 新增的案例通過；本機重複執行兩次結果相同。
  - 實際：install.ps1 -SeeThrough／-SeeThroughRoot，戳記相同跳過；tests/test_install.py 新增一項。

## 4. 圖層轉換與補圖（用途 A）

- [x] 4.1 `unpad` 座標還原與輸入前的透明區 RGB 清零。測試：直式、橫式、正方形合成圖經補方再還原後與原圖一致；透明區帶色的輸入清零後才送出。驗證：新測試通過。
- [x] 4.2 兩層對位檢查：全圖重組誤差只記錄；逐圖層以自身可見像素與原圖比對，超過既有門檻的圖層不得當補圖候選。測試：刻意位移的單一圖層被排除，其他圖層仍可用；全圖不合格時正確的圖層仍可用。驗證：新測試通過。
  - 實際：全圖重組只記錄；逐部件由融合的可見區誤差把關（D-73）。
- [x] 4.2a 補圖範圍取「原多邊形 ∪ 來源圖層輪廓」與被遮區的交集。測試：多邊形在被遮區畫小時，補圖補出完整輪廓；所有部件的可見像素不變。驗證：新測試通過。
  - 實際：seethrough.extend；加上 D-74 的雙向分界校正。
- [x] 4.3 圖層對應表與候選圖疊合，接上既有 `import_generated`，新增策略 `seethrough` 與來源標記，不需雲端許可、不佔雲端次數。測試：合成角色的身體被道具遮住，補完後可見像素逐像素不變、被遮區來自圖層；對應圖層為透明時列 `needs_manual`。驗證：新測試通過，`tests/test_gen_repair.py`、`tests/test_generative.py` 不退步。
  - 實際：tests/test_seethrough_prepare.py。
- [x] 4.4 遮擋物邊緣 2px 併入被遮區（K-50），只在來源為 See-through 時啟用。測試：合成案例的亮線消失；既有 E3 固定案例雜湊不變。驗證：新測試通過。
  - 實際：不用固定 2px，改為 D-74 的外緣窄帶校正（依圖層判斷，兩種來源都適用但只在有 See-through 圖層時啟用）。
- [x] 4.5 metadata 記錄每個部件的來源引擎與補完像素比例，`visual_review/<部件>.png` 照既有格式輸出。驗證：測試檢查欄位與檔案存在。
  - 實際：metadata 的 engine、seethrough.parts；融合量測新增 visible_uncovered、visible_mae_covered（只供診斷）。
- [ ] 4.6 三輪修正策略清單（design D8）與每次嘗試的紀錄。測試：連續失敗時三個策略各出現一次後列人工，紀錄完整。驗證：新測試通過。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
  - 實際：未完成。auto 每次自動試兩種策略（全部相符圖層、最相符的一個圖層）；第三種（換 seed 或配置重新分解）只能手動以 seethrough.decompose(seed=…) 執行，尚未接進自動流程。

## 5. 引擎選擇、parts 草稿與道具（用途 B）

- [x] 5.1 `prepare --engine auto|legacy|seethrough`，`run` 傳遞此參數。測試：`legacy` 對合成角色與 `人.png` 的輸出與 v1.2.1 逐位元組相同；`auto` 在沒有 See-through 時等同 `legacy` 並註明；較差的 See-through 結果不被採用。驗證：新測試通過。
- [x] 5.2 單一部件重做：`--part <名稱> --engine seethrough`。測試：其他圖層雜湊不變；已有人工覆寫的部件不被取代。驗證：新測試通過。
- [ ] 5.3 `c2s analyze --draft-from seethrough`：乾淨對應的圖層輸出為 `mask` 型部件，z 由深度推得，肢體依 2.6 選定的方案處理，分不出來時回報。測試：以固定的小型假圖層資料夾驗證產生的 parts.json 通過 `check_parts`、z 順序正確、無法分左右時有回報。驗證：新測試通過。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
  - 實際：未完成。分析指出官方標籤沒有肢體與左右（SAM 身體解析輸出同一套標籤），改以 D-74 用圖層校正 Agent 多邊形；--draft-from 沒有實作。
- [ ] 5.4 `objects` 依連通區塊拆分，接觸手臂者設為 `prop` 並寫 `attach`，其餘為獨立部件，碎片歸 `fx`。測試：三張互不相連的牌成為三個部件且像素無遺失；握著的道具有 `attach`。驗證：新測試通過。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
  - 實際：未完成。道具與懸浮物（骰子、撲克牌、籌碼）由 Agent 在 parts.json 畫成獨立部件，散落特效沿用 fx 圖層；沒有依 objects 圖層自動拆分。
- [x] 5.5 更新 `SKILL.md` 與 `references/`：預設流程改用 See-through 草稿與補圖，診斷順序（分類、遮罩、座標、Alpha、前後處理），雲端生成改為使用者明確要求才用。同步 Skill 複本。驗證：`test_skill_copies_identical` 通過；文件中的指令逐條實際執行過。
  - 實際：SKILL.md「本機拆補圖」一節（含診斷順序）、generative-repair.md 標註預設不用。

## 6. 半身構圖

- [ ] 6.1 `analyze` 的構圖判定（全身、半身、截切式），結果與依據寫入 `analysis.json`。以十張圖加既有測試集校準比例門檻後凍結，寫入 `docs/DECISIONS.md`。測試：合成的全身與被切斷角色判定正確，改檔名結果相同。驗證：新測試通過。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
  - 實際：判定已實作並以三張試點驗證（D-77）；十張圖的校準待批次完成。
- [x] 6.2 preset `humanoid-bust`：無腿骨架、`hip` 固定。測試：Spine JSON 沒有腿的骨頭與插槽；全身角色的 rig 輸出與修改前相同。驗證：新測試通過，`tests/test_rig_builder.py` 不退步。
- [x] 6.3 半身 Idle／Happy 模板。測試：被切斷的下緣在所有影格都不高於原圖下緣；頭與手臂的位移高於既有的動作量下限；首尾影格相接。驗證：新測試通過，`tests/test_motion_rules.py` 不退步。
  - 實際：tests/test_half_body.py；拿掉半身 Happy 時 test_cut_edge_never_rises 失敗（已確認）。
- [x] 6.4 更新 `references/parts-format.md`：半身不再宣告 unsupported。驗證：文件與 `check_scope` 行為一致，相關測試通過。

## 7. 跨角色執行與自主修正

- [ ] 7.1 三張試點圖以整合後的程式分別跑 `--engine legacy` 與 `--engine auto`，產出 A/B 對照圖與量測表，實際檢視部件圖、重組圖、放大細節與動畫關鍵影格後以 `c2s review` 記錄。驗證：`docs/acceptance/v1.3.0/ab_pilot.md` 含三張圖的逐部件結論、VRAM 與耗時。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [x] 7.2 批次執行器讀取試點的目視判定（不是檢查檔案存在），三張都有判定才啟動，依各畫風試點結論決定是否用 See-through，逐張 `c2s run --resume`，完成清單存檔。測試：試點判定缺少或為不通過時不視為通過；3D 試點失敗不影響 2D 角色；中斷後只跑未完成的圖。驗證：新測試通過。
- [ ] 7.3 其餘三張面試圖逐張執行並目視判定，失敗項目依 design D8 修正，每次修正補回歸測試。驗證：每張有 `docs/acceptance/v1.3.0/<圖名>.md`，含逐部件狀態、修正紀錄與目視截圖。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 7.4 Ref_pic 其餘五張逐張執行並目視判定，同 7.3。驗證：同 7.3，半身角色使用半身模板且沒有下半身。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 7.5 從 `Ref_pic/ref_video/` 四支影片抽關鍵影格，與十張角色的 Idle／Happy 關鍵影格並排檢視，記錄動作自然度、循環、腳部下沉、道具與手的接觸。驗證：`docs/acceptance/v1.3.0/motion_review.md` 逐張列出結論與幅度係數。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 7.6 請獨立子代理對十張的拆補圖與動畫做第二次目視審查，不一致取較嚴。驗證：每張的報告有兩筆判定紀錄。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 7.7 以同一計數法量四張面試圖在 v1.3.0 的人工部件數。驗證：`compare_v121_v130.md` 並列前後數字與剩餘部件清單，未達 6 以下時標 FAIL 並寫原因。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**

## 8. 交付

- [x] 8.1 `scripts/v12_compare.py` 支援 v1.2.1 對 v1.3.0，`scripts/release_gate.py` 加入新關卡。測試：缺證據的項目顯示 NOT_TESTED。驗證：`tests/test_release_gate.py` 通過。
- [ ] 8.2 版本改為 1.3.0，更新 README、CHANGELOG、KNOWN_ISSUES、DECISIONS、AGENT_STATE。驗證：`test_delivery` 通過。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 8.3 建立 `dist/character-to-spine-skill-v1.3.0.zip` 與 `Character-to-Spine-Deliverables-v1.3.0/`（十張分層素材、GIF、Spine JSON、A/B 比較、資源與時間紀錄、驗收報告、修正紀錄、授權文件）。驗證：v1.2.1 的 ZIP 與交付目錄雜湊不變；新 ZIP 不含權重檔與開發機絕對路徑。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 8.4 產生十張角色的美術品質總覽圖（原圖、分層、重組、Idle 與 Happy 關鍵影格、狀態）。驗證：圖檔存在並實際檢視過，每張角色的狀態與報告一致。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 8.5 Spine 驗證：`c2s doctor` 與 `c2s spine import` 實測。驗證：有完整版時記錄匯入、編輯、播放、存檔結果；只有試用版時三項標 BLOCKED 並附 log。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**

## 9. 整合驗證

- [ ] 9.1 完整回歸。驗證：`output/test_runs/v1.3.0.json` 中既有 241 項全部通過、新增測試全部通過、0 failed。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 9.2 乾淨位置依 README 安裝 v1.3.0 ZIP，以一條指令處理一張全身圖與一張半身圖，中途中斷一次後 `--resume`。驗證：log 存入 `docs/acceptance/v1.3.0/one_command/`，續跑沒有重做已完成階段。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 9.3 原始碼掃描沒有測試圖片檔名與專用座標。驗證：`test_no_character_specific_code` 納入十張圖的檔名後通過，另由子代理人工審查一次。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
- [ ] 9.4 `openspec validate skill-v1-3-0-seethrough-prepare --strict` 與 `scripts/release_gate.py`。驗證：兩者輸出存檔；`ACCEPTANCE_REPORT.md` 以繁體中文逐項列出 PASS／FAIL／BLOCKED／NOT_TESTED，有非 PASS 項目時標為候選版本。 **（v1.3.0 以候選版本結案：本工項由 v1.3.1 `skill-v1-3-1-ownership-decomposition` 接手，見 docs/acceptance/v1.3.0/ACCEPTANCE_REPORT.md）**
