# Design

## Context

動機見 proposal.md。以下是規劃時實際查到的事實，標示來源。

**本機硬體（2026-11-28 實測）**

| 項目 | 數值 |
|---|---|
| GPU | NVIDIA GeForce RTX 4060 Laptop，8188 MiB，閒置時可用 7956 MiB |
| CPU／RAM | i7-13620H，15.7 GB。可用記憶體常低於 1 GB（K-49） |
| 磁碟 | C 槽可用約 25 GB |
| Python | 3.12.10（另有 3.11、3.9）。專案 `.venv` 已存在 |
| Spine | 只有試用版（K-01） |

**See-through（讀自官方 README、`inference_psd_quantized.py`、`scrap_model.py`、HuggingFace 模型頁）**

- 三個模型：LayerDiff 3D（SDXL 架構，產生透明圖層）、Marigold（深度）、SAM 身體解析。
- 環境：Python 3.12、`torch==2.8.0+cu128`。必須從 Repo 根目錄執行。
- 8 GB 配置：`inference_psd_quantized.py`，NF4 4-bit 量化，預設開 group offload、深度解析度 768，官方稱 1280 解析度峰值約 8 GB，可用 `--resolution 1024` 再降。另有 `inference_psd_blockswap.py`（bf16 加 block swap，約 8 GB）。NF4 權重在 `24yearsold/seethroughv0.0.2_layerdiff3d_nf4` 與 `24yearsold/seethroughv0.0.1_marigold_nf4`，首次執行自動下載。
- 輸入：轉成 RGBA，置中補成正方形再縮到 `resolution`。頭部另外裁切、補方、再跑一次，結果貼回身體畫布。
- 輸出在 `<save_dir>/<圖名>/`：`src_img.png`、`src_head.png`、每個標籤一張 `{tag}.png`（RGBA，檔名含空格）、`{tag}_depth.png`、`reconstruction.png`、`info.json`、`stats.json`（含 `peak_vram_gb` 與各階段秒數）。PSD 為選用。
- 標籤（V3，23 個）：身體階段 `front hair`、`back hair`、`head`、`neck`、`neckwear`、`topwear`、`handwear`、`bottomwear`、`legwear`、`footwear`、`tail`、`wings`、`objects`。頭部階段 `headwear`、`face`、`irides`、`eyebrow`、`eyewhite`、`eyelash`、`eyewear`、`ears`、`earwear`、`nose`、`mouth`。
- **標籤沒有左右之分，也沒有「手臂」「腿」這種肢體標籤。** 手臂屬於 `topwear`（袖子）或 `handwear`，腿屬於 `legwear`／`bottomwear`。官方另有 `heuristic_partseg.py` 的 `seg_wdepth`（依深度分）與 `seg_wlr`（分左右），以及 `--tblr_split`。
- 訓練資料是動漫插畫。面試四張是 3D 算圖風 Q 版，屬於分佈外。
- 授權：程式 Apache-2.0。權重為 Apache-2.0 加上游 CreativeML Open RAIL++-M／RAIL-M 的使用限制，模型頁寫明允許商用，散佈權重或提供服務時要把使用限制一併告知使用者。

**現有 Prepare（讀自原始碼）**

- `image_processor.prepare(workdir, only, replace, generated, reference, strategy)` 是唯一入口。部件由 `parts.json` 的 `polygon` 或 `mask` 定義，`mask` 已是支援的格式。
- 生成圖走 `gen_repair.import_generated` 與 `fusion.py`：對齊、只取被遮住的像素、接縫與可見像素判定、`provenance.json`、`c2s review`、`--rollback`。門檻已凍結（D-60）。
- 補圖來源有一個登錄表 `providers.REPAIR_PROVIDERS = {"opencv": ...}`。
- `c2s run --resume` 以階段指紋與 `run_state.json` 續跑。
- 測試必須用 `scripts/run_tests.py` 分批執行，不能一次跑完整 pytest。

## Goals / Non-Goals

**Goals:**

- See-through 以子程序在獨立環境執行，主套件維持只依賴 numpy、Pillow、opencv。
- 沿用既有的融合、判定、來源紀錄與目視關卡，不為 See-through 另寫一套。
- 第 0 階段的獨立實測結果決定後續對應方式，實測數字寫回本文件。

**Non-Goals:**

- 不修改 See-through 的模型或重新訓練。
- 不做 PSD 讀寫，只讀它輸出的 PNG。
- 不追求 See-through 圖層與本專案部件一對一。
- 不解決 K-01（完整版 Spine）。

## Decisions

### D1：子程序加獨立虛擬環境

See-through 放在 `%LOCALAPPDATA%\character-to-spine\seethrough\`（`repo/` 為固定 commit 的 clone，`venv/` 為 Python 3.12 環境），與 v1.2.1 的共用執行環境同一層。主套件新增 `seethrough.py`，只負責偵測硬體、組指令、以 `subprocess` 呼叫、讀輸出資料夾。

- 理由：torch cu128、diffusers、bitsandbytes 約數 GB，裝進 `.venv` 會讓乾淨安裝與 241 項測試都變重，版本也可能和 opencv 衝突。子程序結束時作業系統回收全部 VRAM 與 RAM，等於「單張執行、記憶體釋放」不用自己寫。
- 放棄的方案：(a) 把 See-through 當 Python 套件匯入，它要求從 Repo 根目錄執行且沒有打包。(b) ComfyUI 節點，多一層大型依賴。(c) HuggingFace Space 線上版，等於上傳素材，違反許可條件。
- Repo 固定在實測通過的 commit，雜湊寫入安裝紀錄。

### D2：配置階梯由硬體決定

`seethrough.pick_config(hw)` 回傳一個有序的配置清單，執行失敗（顯示記憶體不足）時取下一個，每個只試一次：

| VRAM | 順序 |
|---|---|
| ≥ 16 GB | bf16 1280 |
| 12～16 GB | bf16 加 group offload 1280 |
| 8～12 GB | NF4 1024 → NF4 896 → block swap 1024。1024 實測 VRAM 峰值低於可用量 85%、RAM 與磁碟有餘裕時，才把 NF4 1280 放到最前（使用者要求，2026-11-28） |
| < 8 GB 或無 CUDA | BLOCKED，改用原有引擎 |

本機走第三列。硬體偵測用 `nvidia-smi` 與標準函式庫，不在主套件匯入 torch。門檻數字取自官方 README，本機實測後若不同以實測為準並記錄。

### D3：快取鍵與續跑

快取目錄 `<workdir>/seethrough/<鍵>/`，鍵為「原圖 SHA-256、See-through commit、配置、seed」的雜湊。seed 固定為官方預設 42。資料夾內有 `stats.json` 且列出的圖層檔都存在才算完成，否則整個重跑。這個指紋加入 `pipeline` 既有的 prepare 階段指紋，`--resume` 不需另外處理。批次由既有的 `scripts/` 逐張呼叫 `c2s run --resume`，不新增排程器。

### D4：座標還原由一個純函式負責

`unpad(layer, src_size, resolution)` 是 `center_square_pad_resize` 的反函式：把正方形圖層縮放回補邊後的尺寸再裁掉補邊。頭部圖層官方已貼回身體畫布，所以只需要這一個函式。

驗證分兩層（使用者要求：全圖不合格時個別部件仍可採用）：

- 全圖：還原後依深度重組，與原圖的 `masked_mae` 記錄在報告。不合格不否決整張。
- 逐圖層：每個圖層與原圖在「該圖層不透明且原圖不透明」的區域比對，只用該圖層自己能被看見的像素（不被深度較前的圖層蓋住）。誤差在既有重組門檻內才算座標正確，才能當補圖候選。這一關抓到對位錯誤，也抓到模型把某一層畫走樣的情況。

**補圖範圍**（使用者要求：不受錯誤多邊形限制）：部件在被遮區的範圍改為「原多邊形 ∪ 來源圖層的不透明區」再交集「被 z 較高部件遮住的區域」。可見區邊界完全不變，所以不會偷走別的部件的可見像素，只會把被遮住的完整輪廓補出來。

送進模型前，把原圖 alpha 低於 `ALPHA_MIN` 的像素 RGB 清零（既有常數）。不透明背景的圖先用既有的去背結果加上 alpha。

### D5：See-through 的角色是「補圖來源」加「遮罩提示」，部件定義仍是 parts.json

這是本設計最重要的取捨。See-through 的標籤是服裝語意，沒有 `arm_l`、`leg_r`。骨架需要的是可動肢體。因此分兩個用途，各自可以獨立成敗：

**用途 A：補被遮住的像素（必做，直接對應人工部件數的目標）。**
對每個部件，把該部件範圍內「被 z 較高的部件遮住」的區域，從對應的 See-through 圖層取像素。對應表是資料，不是條件分支：

| 部件 role／名稱 | 取用的圖層（依序疊合） |
|---|---|
| `hair` 且在頭後 | `back hair` |
| `hair` 其他 | `front hair` |
| `head` | `face`、`ears`、`nose`、`mouth`、眼睛四層、`head` |
| `body` | `topwear`、`neck`、`neckwear`、`bottomwear` |
| `arm` | `handwear`、`topwear` |
| `leg` | `legwear`、`footwear`、`bottomwear` |
| `skirt` | `bottomwear` |
| `prop` | `objects` |
| `accessory` | `headwear`、`earwear`、`eyewear`、`neckwear`、`tail`、`wings` 中重疊最多者 |

疊合後的圖當成一張「生成圖」，走既有的 `import_generated`：只取被遮住的像素、可見像素不變、接縫與退步判定、`provenance.json`、`visual_review/<部件>.png`、`c2s review`、`--rollback`。新增的只有 `STRATEGIES` 裡一個 `seethrough` 項目與來源標記 `st_repaired`。本機來源不需要雲端許可，也不佔雲端生成的 3 次額度。

- 理由：v1.2.1 花在融合與判定上的工作可以整套沿用，See-through 的結果與 Codex 生成圖用同一把尺量，A/B 才有意義。
- K-50（遮擋物邊緣亮線）在這裡一併處理：融合前把遮擋物邊緣 2px 併入被遮區。這是既有融合的修正，兩種來源都受益，需要回歸測試確認 E3 固定案例的雜湊變化是預期的。

**用途 B：由圖層產生 parts.json 草稿（盡力而為，由第 0 階段決定範圍）。**
`c2s analyze --draft-from seethrough` 把乾淨對應的圖層輸出成 `mask` 型部件：前髮、後髮、頭、頭飾、尾巴、翅膀、`objects` 的各個連通區塊。z 取各圖層深度圖的中位數排序。Skill 的 Agent 拿到草稿後只需要確認與補上肢體，不必從零畫多邊形。

肢體（左右手、左右腿、身體）的分法在第 0 階段實測三種候選後選定：
1. 官方 `--tblr_split` 與 `heuristic_partseg.py seg_wlr`／`seg_wdepth` 的輸出。
2. `handwear`、`legwear` 圖層的連通區塊依畫面左右分。
3. 維持 Agent 畫多邊形，See-through 只做用途 A。

選定規則：依畫風與構圖分別判定。候選 1 或 2 在該類試點圖上能分出四肢且逐圖層座標正確才採用，否則該類用候選 3。用途 A 與用途 B 的結論分別記錄，一個失敗不影響另一個，某一畫風失敗也不影響其他畫風。規格的要求不變（分不出來就回報，不猜）。

- 放棄的方案：把 23 個圖層原樣當成部件。骨架、動畫模板與品質檢查都建立在 `head`／`body`／`arm`／`leg` 上，等於重寫整套系統，違反「優先改善 Prepare」。

### D6：道具與特效拆分

`objects` 圖層以 alpha 連通區塊分開。與任何手臂部件接觸（3px 內，沿用既有的接觸判定）的區塊成為 `role: prop` 並寫入該手臂的 `attach`。不接觸的區塊各自成為 `role: accessory`、`parent: body` 的部件，面積小於門檻的碎片歸入既有的 `fx` 圖層。面積門檻沿用 `_unassigned_regions` 的 `min_area`。

- 取捨：K-41（fx 是單一圖層）只對碎片仍成立。大的懸浮道具變成獨立部件後動畫沿用 `accessory` 的次要動作。

### D7：引擎選擇

`prepare(..., engine="auto")`：

1. 先以原有引擎完成，得到與 v1.2.1 相同的結果與 `needs_manual` 清單。
2. 有 See-through 快取或可執行時，只對 `needs_manual` 與補圖不可靠的部件套用用途 A。
3. 每個部件以既有的 `_score` 比較，通過且不劣於現有結果才採用，否則維持步驟 1 的結果。

`engine="legacy"` 只做步驟 1，輸出必須與 v1.2.1 逐位元組相同，這是回歸測試的基準。`engine="seethrough"` 強制對所有有遮擋的部件套用，供 A/B 使用。

- 理由：自動模式永遠以舊結果為底，「不採用較差的結果」由結構保證，不靠事後比較。未被遮擋的部件完全不碰。

### D8：三輪修正策略是固定清單

部件未通過時依序嘗試，每個只試一次，全部記錄：

1. 換圖層組合（例如 `body` 改為只取 `topwear`）。
2. 放寬對位（以全圖錨點重新對齊，既有功能）。
3. 降一階配置或換 seed 重新分解該圖。

三個都失敗就列 `needs_manual`。診斷順序寫進 Skill：先看圖層分類、遮罩、座標、Alpha，再看前後處理，最後才判定模型不適用。

### D9：半身 preset

新增 preset `humanoid-bust`：必要部件 `head`、`body`、`arm_l`、`arm_r`，沒有腿，`hip` 固定。動畫模板是現有 Idle／Happy 去掉跳躍與腿部軌道，Happy 的位移改由身體傾斜與手臂完成。

構圖判定在 `analyze`：角色 alpha 的外框碰到畫面下緣，且碰觸的寬度超過角色寬度的一個比例，判為被切斷。再依切斷處相對於頭高的位置分半身與截切式（大腿以下被切）。截切式視為半身處理。比例門檻以十張圖加既有測試集校準一次後凍結，寫入 `DECISIONS.md`。parts.json 明確寫了 `preset` 時以它為準。

- 放棄的方案：讓 Agent 自己宣告。已有 K-23 的教訓，自行宣告不受檢查。

### D10：驗收與交付沿用既有工具

- `scripts/v12_compare.py` 加一個版本參數，輸出 v1.2.1 對 v1.3.0。人工部件數用它的既有計數法，先在 v1.2.1 重量一次當基準。使用者提供的基準是 18，文件裡出現過 19，以重量的數字為準並在報告說明差異。
- `scripts/release_gate.py` 加入：See-through 環境、試點 A/B、十張逐張結果、資源紀錄、授權文件。
- 交付目錄 `Character-to-Spine-Deliverables-v1.3.0/`，ZIP 為 `dist/character-to-spine-skill-v1.3.0.zip`。
- 參考影片 `Ref_pic/ref_video/` 四支：用 opencv（已安裝）抽關鍵影格，與本專案預覽並排做目視比較，只作為動畫品質的參考，不作為像素比對的基準。
- 目視判定由執行 Agent 實際讀圖後以 `c2s review` 記錄，第二審查用獨立子代理。

## Risks / Trade-offs

- [3D 算圖風 Q 版在訓練分佈外，See-through 可能把角色畫走樣] → 用途 A 只取被遮住的像素，可見像素不受影響。D4 的重組檢查會擋掉整張走樣的結果。試點第一張就選面試圖，最早知道答案。
- [8 GB VRAM 是官方配置的下限，筆電 GPU 還要分給桌面] → 配置階梯降到 1024。執行前檢查可用 VRAM，不足時提示關閉佔用 GPU 的程式。實測峰值寫入紀錄。
- [RAM 15.7 GB 且常被其他程式佔滿，group offload 會把權重放到 RAM] → 執行前檢查可用 RAM，低於下限就不啟動並回報。一次只跑一個重工作（既有規則）。
- [磁碟只剩約 25 GB] → 安裝前估算並檢查。權重只下載 NF4 版本。若不足，回報 BLOCKED 並請使用者指定其他磁碟的快取位置（`HF_HOME`）。
- [標籤沒有肢體與左右，用途 B 可能做不到自動分四肢] → 用途 A 與 B 獨立。B 失敗時退回 Agent 畫多邊形，人工補畫數的目標仍可由 A 達成。
- [See-through 補出的被遮區與可見像素有色差或花紋對不上（同 K-43）] → 沿用凍結的接縫門檻與目視關卡，不通過就退回。這種情況列為 FAIL 並如實回報，不調門檻。
- [「人工部件 ≤ 6」可能達不到] → 這是開發目標。報告逐部件列出剩餘項目與原因。
- [NF4 量化使品質低於官方展示（官方稱 PSNR 約 30 dB）] → 試點時若 block swap bf16 在本機跑得動，兩者各跑一次比較後選定。
- [修 K-50 會改變既有融合結果的雜湊] → 只在來源為 See-through 時啟用邊緣併入，Codex 路徑維持原樣，E3 固定案例不變。
- [首次下載權重需要網路且耗時] → 屬於安裝步驟，與素材無關。下載完成後離線可用。

## Migration Plan

1. 開工先保存：把目前未提交的修改與 v1.2.1 交付物打成 `output/snapshots/v1.2.1-pre-v1.3.0.zip`（含 SHA-256），再開分支 `feat/v1-3-0-seethrough`。`main` 上的未提交修改不丟棄。
2. 每個任務組結束都能獨立回退：See-through 環境在專案外，刪除資料夾即移除。`--engine legacy` 隨時等同 v1.2.1。
3. 版本號到最後一組才改為 1.3.0。

## Open Questions

- 完整版 Spine 授權何時到位。未到位時相關項目維持 BLOCKED，不影響其他工作。
