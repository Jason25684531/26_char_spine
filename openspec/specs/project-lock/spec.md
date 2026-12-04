# project-lock Specification

## Purpose

用跨行程的專案寫入鎖避免多個行程同時寫入同一個專案，行程異常結束時不留下鎖，失敗還原只動自己會寫的檔案，多頁貼圖的發佈與還原也保持安全。

## Requirements

### Requirement: 跨行程專案寫入鎖
核心 SHALL 提供每個專案工作目錄一把寫入鎖；CLI 的寫入指令、Assistant 與經由 CLI 操作的 Agent MUST 使用同一把鎖。同一專案同時只允許一個寫入者；不同專案互不影響。唯讀操作不需要鎖。

#### Scenario: Assistant 寫入中，CLI 被擋
- **WHEN** Assistant 正在對某專案套用參數，另一個行程對同一專案執行 CLI 的寫入指令
- **THEN** CLI 不寫任何檔案，回報 BLOCKED 與目前是誰在使用，結束碼不是 0

#### Scenario: CLI 寫入中，Assistant 被擋
- **WHEN** CLI 正在對某專案執行流程，Assistant 對同一專案按下套用
- **THEN** Assistant 顯示專案正被其他工作使用，專案檔案不變

#### Scenario: 不同專案
- **WHEN** 兩個行程分別操作兩個不同的專案
- **THEN** 兩邊都正常完成

#### Scenario: 唯讀操作
- **WHEN** 專案被鎖住時執行唯讀的驗證或品質檢查
- **THEN** 檢查照常完成

### Requirement: 行程異常結束不留下鎖
持有鎖的行程被強制結束後，下一個操作 MUST 能立即取得鎖，不需要使用者手動刪檔。

#### Scenario: 強制結束後再操作
- **WHEN** 持有鎖的行程被強制終止，之後另一個行程對同一專案寫入
- **THEN** 寫入正常進行

### Requirement: 失敗還原只動自己會寫的檔案
交易失敗時的還原 SHALL 只還原該交易範圍內的檔案（階段輸出、`parts.json`、圖層、露出範圍資料、發佈的 Spine 檔），MUST NOT 刪除或改寫範圍外的檔案；個別檔案無法還原時 MUST 繼續處理其他檔案並列出沒有還原成功的路徑。

#### Scenario: 範圍外的檔案
- **WHEN** 交易開始後使用者在工作目錄放了一個自己的檔案，接著交易失敗
- **THEN** 該檔案仍然存在且內容不變

#### Scenario: 某個檔案被其他程式開著
- **WHEN** 還原時有一個圖層檔無法寫入
- **THEN** 其他檔案仍然還原，訊息列出那個沒有還原的檔案

### Requirement: 發佈與還原在多頁貼圖下仍然安全
Viewer 同步與版本還原 SHALL 在貼圖頁數改變時保持一致：發佈中斷或程式關閉後，再次開啟專案 MUST 看到一個完整的版本（上一版或新版），不得是新舊混合。

#### Scenario: 兩頁變一頁再還原
- **WHEN** 貼圖由兩頁變成一頁後按版本還原
- **THEN** 兩頁都回來，`character.atlas` 與貼圖頁對得上

#### Scenario: 發佈中途中斷
- **WHEN** 發佈在寫完部分檔案時行程被終止，之後重新開啟專案
- **THEN** 已發佈的內容通過 Viewer 驗證，且是上一版或新版其中之一
