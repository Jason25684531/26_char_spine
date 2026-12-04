# spine-bridge Specification

## Purpose

規範 Character-to-Spine 與 Spine Editor 之間的最小橋接：偵測安裝與授權、匯入成原生專案、開啟專案、安全更新圖片，並保護使用者手動編輯的專案。

## Requirements

### Requirement: 偵測 Spine 與授權
系統 SHALL 自動找出本機的 Spine 安裝位置、版本與是否為試用版，來源包含環境變數、PATH、系統的安裝登錄與常見路徑，並以結構化結果回報。試用版或找不到時，需要原生專案的動作 MUST 回報 BLOCKED 與原因。

#### Scenario: 裝在非預設位置
- **WHEN** Spine 安裝在自訂資料夾，且系統安裝登錄有紀錄
- **THEN** 偵測結果包含該路徑與版本

#### Scenario: 只有試用版
- **WHEN** 偵測到的是試用版
- **THEN** 匯入原生專案回報 BLOCKED，不產生任何冒充的專案檔

### Requirement: 匯入另存新版本
匯入 SHALL 把 Spine JSON 與圖片匯入成新的原生專案檔，檔名帶遞增版本；已存在的專案檔 MUST NOT 被覆蓋。匯入後 MUST 檢查結束碼與輸出檔，並把指令與輸出寫入紀錄。原生專案檔 MUST 只由 Spine 本身產生。

#### Scenario: 第二次匯入
- **WHEN** 已有第一版專案檔，骨架或動畫更新後再次匯入
- **THEN** 產生第二版專案檔，第一版內容不變

### Requirement: 開啟專案
系統 SHALL 能以本機的 Spine 開啟指定或最新的專案檔；沒有專案檔時 MUST 說明原因與下一步，不得開啟替代品冒充。

#### Scenario: 還沒有專案檔
- **WHEN** 要求開啟但尚未成功匯入
- **THEN** 回報 BLOCKED 與原因

### Requirement: 單一部件圖片安全更新
更新指定部件的圖片時，系統 SHALL 只替換該部件、保持檔名與尺寸，以不會讓讀取者讀到半個檔案的方式寫入，並保留上一版供還原。尺寸改變時 MUST 拒絕並說明需要重新匯入。

#### Scenario: 只更新右手
- **WHEN** 要求同步右手的圖片
- **THEN** 只有右手的圖片檔改變，上一版保存在歷史目錄

#### Scenario: 還原
- **WHEN** 要求還原右手的上一版
- **THEN** 圖片回到同步前的內容
