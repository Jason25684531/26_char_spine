# Spec Delta：segmentation-fallback

## Purpose

本機分解圖層不足以決定部件分界時，提供拆圖的備援方式。備援以模組形式存在，按需安裝與啟用，不安裝時其餘功能不受影響。

## ADDED Requirements

### Requirement: 拆圖失敗時依序啟用備援

系統 SHALL 以可量測的條件判定某個部件的拆圖失敗（例如沒有任何圖層能解釋該部件看得見的像素）。失敗時 SHALL 依序嘗試：內建的 OpenCV 分割、選用的 SAM 2.1 Tiny。每次嘗試 SHALL 記錄方法、量測值與是否採用。

#### Scenario: 圖層解釋不了部件

- **WHEN** 某部件看得見的像素沒有任何圖層相符（例如被模型截斷的帽子）
- **THEN** 系統改用備援方式決定該部件的範圍，並記錄採用的是哪一種

#### Scenario: 備援都失敗

- **WHEN** 所有可用的備援都無法給出合格的範圍
- **THEN** 該部件維持多邊形範圍，回報為拆圖未解決，並列入報告

### Requirement: SAM 2.1 Tiny 為選用模組

SAM 2.1 Tiny SHALL 由獨立的安裝選項取得，安裝在專案與 Skill 之外的本機資料夾。未安裝時系統 SHALL 正常運作，只是略過這一層備援並在紀錄中註明。系統 SHALL 不自動下載任何模型。

#### Scenario: 未安裝

- **WHEN** 未安裝 SAM 2.1 Tiny 而拆圖需要它
- **THEN** 該層備援標記為未安裝並略過，流程繼續，`c2s doctor` 顯示安裝方式

#### Scenario: 已安裝

- **WHEN** 已安裝且 OpenCV 備援不合格
- **THEN** 以部件提示（多邊形或圖層範圍）呼叫 SAM 2.1 Tiny 取得範圍，結果與其他方式用同一組量測判定

### Requirement: 備援不增加不必要的硬體負擔

備援 SHALL 能在沒有獨立顯示卡的環境執行。系統 SHALL 不同時載入分解模型與備援模型。

#### Scenario: 只有 CPU

- **WHEN** 機器沒有可用的 GPU
- **THEN** OpenCV 與 SAM 2.1 Tiny 備援仍可執行

#### Scenario: 不同時佔用記憶體

- **WHEN** 分解模型正在執行
- **THEN** 備援模型不會在同一時間被載入

### Requirement: 備援結果不得比原有結果差

採用備援結果前，系統 SHALL 以相同量測比較備援與原有範圍。備援 SHALL 只在量測較好時取代原有範圍。

#### Scenario: 備援較差

- **WHEN** 備援範圍的量測比原有範圍差
- **THEN** 保留原有範圍，紀錄備援未被採用與原因
