# Proposal

## Why

v1.2.1 的主要品質瓶頸在 Prepare 拆補圖。自動補圖只有 OpenCV 邊緣延伸（K-04），大面積遮擋一律列人工。生成式補圖實測 31 次生成、15 次數值通過、0 次目視通過（K-52），生成工具會把遮擋物重畫一遍。部件邊界仍靠 Agent 目測多邊形（K-08），被遮住的輪廓是猜的。半身構圖直接判 unsupported（K-40），Ref_pic 因沒有雲端許可完全沒測（K-46）。

See-through（SIGGRAPH 2026，`shitagaki-lab/see-through`）在本機把單張角色圖分解成最多 23 個已補完的語意圖層並附深度順序，正好對應「被遮擋部件的輪廓與材質重建」這個缺口，而且不需要把素材上傳到雲端。v1.3.0 把它接進 Prepare，作為拆圖提示與補圖來源，原有引擎保留為對照與備援。

## What Changes

- **See-through 本機執行器**：獨立虛擬環境、依偵測到的 GPU／VRAM／RAM／磁碟自動選擇官方支援的配置（本機為 8 GB VRAM，採 NF4 4-bit 量化加 group offload）、單張執行、依輸入雜湊快取、中斷續跑、每次執行記錄 VRAM 峰值與耗時。素材只在本機處理。
- **圖層轉換**：把 See-through 的標籤圖層（方形補邊後的座標）還原到原圖座標，轉成現有的 `parts.json`、透明 PNG 與 metadata。原圖看得見的像素原樣保留，只有被遮住與必要接縫區取自 See-through 圖層。透明區 RGB 清零。`objects` 圖層依連通區塊拆成可獨立控制的道具或特效部件。
- **引擎選擇與 A/B**：`prepare` 新增 `--engine seethrough|legacy|auto`。`auto` 逐部件比較兩個引擎的結果，新結果不優於舊結果時自動保留舊結果。單一部件可重新拆圖、補圖與人工覆寫，其他圖層雜湊不變。
- **暫停 Codex ImageGen 自動反覆生成**：Skill 流程不再自動呼叫，既有 `--generated`、`--begin` 等指令保留為手動路徑，既有測試不動。
- **半身與截切式構圖**：新增半身 preset（不建腿、不跳躍），取代目前的 unsupported。不生成原圖沒有的下半身。
- **跨角色驗收**：四張面試圖加 Ref_pic 六張，先以一張 3D Q 版與一張全身動漫角色做 A/B 試點，確認資源與品質後再批次。逐張產出分層、Spine JSON、Idle／Happy、品質報告與目視判定，不以平均分數判定。
- **v1.3.0 獨立交付**：新的交付目錄與 Skill ZIP，不覆蓋 v1.2.1。發佈關卡沿用 `scripts/release_gate.py` 並加入新項目。

不做：SAM 3、Qwen 或其他大型模型。雲端服務。重寫骨架、動畫或 Spine Bridge。放寬任何既有門檻。完整版 Spine 驗收在只有試用版時維持 BLOCKED（K-01）。

## Capabilities

### New Capabilities

- `seethrough-decomposition`：在本機獨立環境執行 See-through，含硬體偵測、低顯存配置、快取、續跑、資源紀錄與素材不離機。
- `layer-conversion`：See-through 輸出轉成本專案的部件、圖層與 metadata，含座標還原、可見像素保留、Alpha 處理、道具拆分。
- `prepare-engine-selection`：Prepare 的引擎選擇、逐部件 A/B、退回較佳結果、單一部件重做，以及雲端生成改為手動。
- `half-body-template`：半身與截切式構圖的骨架與動畫模板。
- `cross-character-acceptance`：十張角色的逐張驗收、目視判定、資源紀錄與 v1.3.0 交付內容。

### Modified Capabilities

無。半身構圖目前只在 Skill 文件中規定為 unsupported，`scope-handling` 的需求文字沒有提到，因此以新能力 `half-body-template` 表示。

## Impact

- 程式：`image_processor.py`（引擎分流）、`gen_repair.py`／`fusion.py`（See-through 候選沿用既有融合與判定）、`analyzer.py`（由圖層產生 parts 草稿）、`rig_builder.py`／`animation_builder.py`（半身 preset）、`pipeline.py`、`cli.py`、`doctor.py`（GPU 與 See-through 環境檢查）。新增 `seethrough.py`。
- Skill：`SKILL.md`、`references/`、`install.ps1`（可選安裝 See-through 環境）。
- 工具：`scripts/run_tests.py`、`scripts/release_gate.py`、`scripts/v12_compare.py`（延伸為 v1.2.1 對 v1.3.0）。
- 依賴：主套件不新增依賴。See-through 環境獨立於 `.venv`，含 torch 2.8.0+cu128、diffusers、bitsandbytes。模型權重由 HuggingFace 下載到本機快取。
- 磁碟：C 槽目前只剩約 25 GB，See-through 環境加權重估計 12～18 GB，需在安裝前實測確認。
- 授權：程式碼 Apache-2.0。權重為 Apache-2.0 加上游 CreativeML Open RAIL++-M 的使用限制，允許商用，交付時需附上使用限制說明。權重不放進 Skill ZIP。
