# seethrough-decomposition Specification

## Purpose

規範如何在使用者自己的電腦上執行 See-through 圖層分解：環境隔離、依硬體選擇配置、可快取與續跑，並保證角色素材不離開本機。

## Requirements

### Requirement: 獨立環境且不影響主套件
See-through 及其依賴 SHALL 安裝在與主套件分開的虛擬環境。沒有安裝 See-through 時，主套件的所有既有指令與測試 MUST 照常運作，選用 See-through 的指令 MUST 以明確訊息說明缺少什麼與如何安裝。

#### Scenario: 沒有安裝 See-through
- **WHEN** 使用者在沒有 See-through 環境的電腦執行 `c2s run` 且未指定引擎
- **THEN** 流程以原有引擎完成，報告註明 See-through 未安裝

#### Scenario: 指定了 See-through 但環境不存在
- **WHEN** 使用者指定 `--engine seethrough` 而環境不存在
- **THEN** 指令以非零結束碼停止，訊息包含安裝指令，不產生半成品圖層

### Requirement: 依硬體自動選擇執行配置
執行前 SHALL 偵測 GPU、VRAM、RAM、CUDA 與可用磁碟空間，並從 See-through 官方支援的配置中選擇一個可在該硬體執行的配置。資源不足以執行任何官方配置時 MUST 回報 BLOCKED 與不足的項目，MUST NOT 嘗試執行。

#### Scenario: 8 GB VRAM
- **WHEN** 偵測到 8 GB VRAM 的 NVIDIA GPU
- **THEN** 先採用官方的 4-bit 量化配置、解析度 1024，選定的配置與理由寫入執行紀錄

#### Scenario: 提高解析度
- **WHEN** 1024 的實測 VRAM、RAM 與磁碟消耗都留有餘裕
- **THEN** 才可改用 1280，依據的實測數字寫入執行紀錄

#### Scenario: 沒有可用的 GPU
- **WHEN** 偵測不到支援 CUDA 的 GPU
- **THEN** 狀態為 BLOCKED，訊息指出原因，流程改用原有引擎繼續

#### Scenario: 磁碟空間不足
- **WHEN** 可用磁碟空間低於安裝或執行所需
- **THEN** 在下載前停止並回報需要與現有的空間

### Requirement: 記憶體不足時降級重試
執行因顯示記憶體不足失敗時 SHALL 以更省資源的官方配置重試，每種配置最多一次。全部失敗時 MUST 回報失敗原因與試過的配置。

#### Scenario: 預設解析度記憶體不足
- **WHEN** 第一次執行因顯示記憶體不足中止
- **THEN** 以較低解析度重試一次，執行紀錄列出兩次的配置與結果

### Requirement: 依輸入快取並可續跑
分解結果 SHALL 依原圖內容與執行配置的指紋快取。輸入與配置相同時 MUST 直接使用快取而不重新推論。執行中斷後重跑 MUST NOT 需要重新下載已完成的模型檔。

#### Scenario: 重跑同一張圖
- **WHEN** 同一張圖以相同配置第二次執行
- **THEN** 不啟動模型推論，結果與第一次逐位元組相同

#### Scenario: 換了圖片內容
- **WHEN** 圖片內容改變但檔名相同
- **THEN** 重新推論，不沿用舊結果

### Requirement: 一次只處理一張並釋放資源
批次處理 SHALL 逐張執行，每張結束後釋放模型佔用的顯示記憶體，並把已完成的清單存檔，使中斷後只需處理未完成的圖片。

#### Scenario: 批次中斷後續跑
- **WHEN** 六張圖的批次在第三張中斷後重新啟動
- **THEN** 前兩張不重做，從第三張開始

### Requirement: 記錄資源與時間
每次執行 SHALL 記錄 GPU 型號、VRAM 峰值、系統記憶體、選用的配置、各階段耗時與結果狀態，並可彙整成一份跨圖片的紀錄。

#### Scenario: 執行成功
- **WHEN** 一張圖分解完成
- **THEN** 工作目錄內有包含 VRAM 峰值與總耗時的紀錄檔

### Requirement: 素材只在本機處理
分解過程 MUST NOT 把角色圖片或其衍生圖層傳送到任何網路服務。唯一允許的網路存取是下載程式與模型權重。

#### Scenario: 離線重跑
- **WHEN** 模型已在本機快取，電腦沒有網路
- **THEN** 分解照常完成

### Requirement: 授權資訊隨交付揭露
交付內容 SHALL 包含 See-through 程式與模型權重的授權名稱、來源與使用限制說明。模型權重 MUST NOT 被打包進 Skill 安裝檔。

#### Scenario: 檢查安裝檔
- **WHEN** 解開 v1.3.0 的 Skill ZIP
- **THEN** 內含授權說明文件，不含任何模型權重檔
