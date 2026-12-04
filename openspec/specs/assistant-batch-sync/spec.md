# assistant-batch-sync Specification

## Purpose

規範 Assistant 的手動批次套用與選用的自動同步，包括四種狀態、同步中編輯、取消與版本還原。

## Requirements

### Requirement: 預設手動批次套用
Assistant SHALL 預設為手動同步：調整滑桿只改變尚未套用的暫存值，不啟動任何後端運算；按下「套用參數並同步 Viewer」才把全部暫存值一次寫入並執行一次同步。

#### Scenario: 拖動滑桿
- **WHEN** 在手動模式下連續調整四個滑桿
- **THEN** 沒有任何背景工作啟動，`parts.json` 不變，介面顯示有尚未套用的修改

#### Scenario: 按下套用
- **WHEN** 有四項尚未套用的修改時按「套用參數並同步 Viewer」
- **THEN** 只執行一次同步，完成後 Viewer 顯示新結果

### Requirement: 四種狀態
介面 SHALL 清楚區分 Pending（尚未套用）、Processing（正在執行）、Applied（已套用）、Failed（更新失敗），每個有修改的參數都看得出它屬於哪一種。

#### Scenario: 套用失敗
- **WHEN** 同步失敗
- **THEN** 狀態顯示 Failed 與白話原因，暫存值保留可再試，專案與 Viewer 維持上一個完整版本

### Requirement: 選用的自動同步
Assistant SHALL 提供可開關的自動同步：停止調整至少 1.5 秒後才觸發一次；拖曳期間 MUST NOT 啟動後端運算；多項修改合併為一次；等待中的同步最多一個。

#### Scenario: 連續調整
- **WHEN** 自動模式下在 1.5 秒內連續調整多個滑桿
- **THEN** 最後一次調整後 1.5 秒才觸發一次同步，內容是全部修改

#### Scenario: 同步中又調整
- **WHEN** 同步進行中又調整多次
- **THEN** 目前的同步結束後只再執行一次，使用最後的數值

### Requirement: 同步中可編輯下一批
同步進行期間 SHALL 允許繼續調整暫存參數；MUST NOT 同時有兩個寫入工作。

#### Scenario: 同步中調整滑桿
- **WHEN** 同步進行中調整滑桿
- **THEN** 滑桿可操作，新數值顯示為 Pending，沒有第二個工作啟動

### Requirement: 取消修改、恢復預設、安全取消與版本還原
介面 SHALL 提供：放棄尚未套用的修改（回到已套用的值）、恢復預設值、取消進行中的工作（專案回到操作前）、版本還原。

#### Scenario: 放棄修改
- **WHEN** 有尚未套用的修改時按放棄
- **THEN** 滑桿回到已套用的值，沒有後端運算

#### Scenario: 取消進行中的同步
- **WHEN** 同步進行中按取消
- **THEN** 專案與已發佈版本回到操作前，狀態顯示已取消
