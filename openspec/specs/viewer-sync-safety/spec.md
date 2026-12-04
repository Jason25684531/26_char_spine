# viewer-sync-safety Specification

## Purpose

補強 Viewer 同步與還原的安全性：被移除的貼圖頁先存入歷史、還原時連同 JSON 與 Atlas 一起放回，只管理自己產生的貼圖頁檔名，歷史保留最近 20 份並可逐版往回，匯出與同步都先寫貼圖與 Atlas、最後寫 JSON，且曲線轉換的邊界情況有測試保護。

## Requirements

### Requirement: 貼圖頁數改變後仍可還原
同步時被移除的舊貼圖頁 SHALL 先存入該次的歷史資料夾；還原 MUST 把該版本的 JSON、Atlas 與全部貼圖頁一起放回。

#### Scenario: 兩頁縮成一頁後還原
- **WHEN** 上一版 Atlas 有兩張貼圖頁、這一版只有一張，之後執行還原
- **THEN** 兩張貼圖頁都回到發佈位置，Atlas 內列出的每個貼圖頁檔案都存在

### Requirement: 只管理自己產生的檔案
同步 MUST 只把 `character.png` 與 `character<數字>.png` 視為貼圖頁；其他檔名 MUST NOT 被刪除或覆寫。

#### Scenario: 使用者自己放的檔案
- **WHEN** `spine/` 內有 `character_ref.png`，之後執行同步
- **THEN** `character_ref.png` 內容不變

### Requirement: 含空白的路徑可啟動 Viewer
Viewer 專用偏好檔的位置含空白字元時，系統 SHALL 仍能啟動 Viewer 並讀到該偏好檔。

#### Scenario: 使用者目錄含空白
- **WHEN** 偏好檔位置是 `C:\Users\John Smith\AppData\Local\character-to-spine\viewer_home`
- **THEN** 傳給 Java 的設定把整個路徑當成一個值，Java 回報的 `user.home` 等於該路徑

### Requirement: 歷史版本有上限
每次成功發佈後，歷史資料夾 SHALL 只保留最近 20 份，較舊的 MUST 被刪除。

#### Scenario: 反覆同步
- **WHEN** 連續成功同步 30 次
- **THEN** 歷史資料夾不超過 20 份，且最近一次的上一版仍可還原

### Requirement: 連續還原逐版往回
連續執行還原 SHALL 每次回到更早一個發佈版本，直到沒有更早的版本為止。

#### Scenario: 還原三次
- **WHEN** 依序發佈 v1、v2、v3、v4 後連續還原三次
- **THEN** 發佈位置的內容依序為 v3、v2、v1

### Requirement: 匯出與同步的寫檔順序一致
`c2s export` SHALL 先寫貼圖頁與 Atlas、最後寫 JSON。

#### Scenario: Viewer 開著時匯出
- **WHEN** Viewer 開著時執行 `c2s export`
- **THEN** JSON 的修改時間不早於 Atlas 與貼圖頁，Viewer 重新載入後 JSON、Atlas、貼圖頁屬於同一次匯出

### Requirement: 曲線轉換的邊界有測試保護
匯出器 SHALL 對下列情況輸出與原曲線在細分門檻內一致的結果：旋轉差恰為 180°、旋轉差超過 360°、起訖值相同但中間有起伏的曲線。

#### Scenario: 旋轉 0 到 540 度
- **WHEN** 匯出一段由 0° 轉到 540° 的線性旋轉
- **THEN** 以 3.8 規則取樣的角度在每個時間點與原設計的差不超過細分門檻（以 360° 為模）
