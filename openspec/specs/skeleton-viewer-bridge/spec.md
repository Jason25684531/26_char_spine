# skeleton-viewer-bridge Specification

## Purpose

自動找到 Java 與經版本及 SHA-256 核對的官方 Skeleton Viewer 3.8.99 並直接開啟角色；同步時先在暫存位置產生並驗證 JSON、Atlas 與貼圖頁，再以原子替換發佈（JSON 最後）、失敗自動回復上一版，只有 Viewer 行程未重啟且畫面確實改變才記為熱更新成功。

## Requirements

### Requirement: 偵測 Java 與 Skeleton Viewer
系統 SHALL 自動找出可用的 Java 與 Skeleton Viewer 3.8.99，不要求使用者設定環境變數。Viewer jar MUST 通過版本與 SHA-256 核對才會被使用。

#### Scenario: 都找到
- **WHEN** 共用執行環境內有可攜式 Java 與通過核對的 Viewer jar
- **THEN** 偵測結果回報兩者的路徑與版本

#### Scenario: 缺少元件
- **WHEN** 找不到 Java 或 Viewer
- **THEN** Viewer 相關指令回報 BLOCKED，以中文說明缺少什麼與安裝指令，其餘流程不受影響

### Requirement: 自動開啟並載入角色
系統 SHALL 以等效於 `java -jar skeletonViewer-3.8.99.jar character.json` 的方式啟動官方 Viewer 並直接顯示指定角色。使用者 MUST NOT 需要自己開啟 Viewer、選擇 JSON、尋找 Atlas、匯入 PNG 或設定 Java。

#### Scenario: 生成後自動顯示
- **WHEN** 執行 `c2s run <圖片> --viewer` 且流程成功
- **THEN** 官方 Viewer 視窗開啟並播放該角色的動畫，貼圖正確顯示，沒有白色方塊

#### Scenario: 同一角色不重複開啟
- **WHEN** 該角色的 Viewer 已經開著時再次執行 open
- **THEN** 不開新視窗，改為同步目前內容，回報沿用的行程

#### Scenario: 關閉
- **WHEN** 執行 `c2s viewer close`
- **THEN** 該角色的 Viewer 行程結束，狀態紀錄清除

### Requirement: 同步以 staging、驗證、發佈、回復進行
同步 SHALL 先在暫存位置產生新的 JSON、Atlas 與貼圖頁並完成驗證，再以原子替換發佈；JSON MUST 最後發佈。發佈前 MUST 保存上一個可用版本。任何一步失敗時 MUST 自動回復上一個可用版本，並回報失敗與原因。Viewer MUST NOT 讀到尚未寫完的檔案。

#### Scenario: 更新動畫
- **WHEN** `animations.json` 改變後執行 `c2s viewer sync`
- **THEN** 新的 JSON 發佈，回報 `PASS` 與變更的項目，Viewer 在不重啟的情況下顯示新動畫

#### Scenario: 更新一個部件的 PNG
- **WHEN** 只有一個部件的分層 PNG 改變後執行 sync
- **THEN** Atlas 與貼圖頁重新打包並發佈，JSON 的修改時間更新以觸發重新載入，其他部件的圖片內容不變

#### Scenario: 沒有變更
- **WHEN** 素材與動畫都沒有改變時執行 sync
- **THEN** 回報 `unchanged`，不改寫任何檔案

#### Scenario: 驗證失敗
- **WHEN** 暫存的輸出沒有通過驗證（JSON 無法被 3.8 runtime 解析、Atlas 缺 region、貼圖頁無法解碼）
- **THEN** 不發佈任何檔案，回報 `FAIL` 與原因，Viewer 仍顯示上一個可用版本

#### Scenario: 發佈中途失敗
- **WHEN** 發佈過程中某個檔案替換失敗
- **THEN** 已替換的檔案還原成上一版，回報 `FAIL`，已發佈的三類檔案彼此一致

#### Scenario: 還原
- **WHEN** 執行 `c2s viewer sync --restore`
- **THEN** 上一個發佈版本回到發佈位置，Viewer 顯示恢復

### Requirement: 熱更新如實回報
系統 SHALL 只在 Viewer 行程沒有重啟、且真實視窗畫面出現預期變化時，把一次同步記為熱更新成功。需要重新開啟 Viewer 才生效的情況 MUST 記為 fallback，MUST NOT 稱為熱更新成功。

#### Scenario: 不重啟生效
- **WHEN** 同步前後 Viewer 的行程編號相同且畫面改變
- **THEN** 紀錄 `hot_reload: PASS`

#### Scenario: 需要重啟
- **WHEN** 同步後畫面沒有變化，重新開啟 Viewer 才看到變更
- **THEN** 紀錄 `fallback: restart`，熱更新項目的狀態為 FAIL

### Requirement: 熱更新實測
系統 SHALL 在獨立副本上（不改動正式角色資產）以開著的官方 Viewer 實測下列項目，並留下行程編號、同步紀錄與真實視窗畫面作為證據。

#### Scenario: 動畫幅度
- **WHEN** Viewer 開著時放大一段動畫的幅度並同步
- **THEN** 連續畫面中角色的運動範圍變大

#### Scenario: 動畫速度
- **WHEN** Viewer 開著時改變一段動畫的速度並同步
- **THEN** 連續畫面量到的循環週期隨之改變

#### Scenario: 部件 PNG 與 Atlas
- **WHEN** Viewer 開著時把一個部件的 PNG 換成有明顯標記的版本並同步
- **THEN** 畫面上該部件出現標記，其他部件不變

#### Scenario: 還原
- **WHEN** 還原上述修改並同步
- **THEN** 畫面回到修改前的樣子

#### Scenario: 連續同步
- **WHEN** 連續執行至少 10 次同步（交替修改動畫與圖片）
- **THEN** Viewer 行程全程是同一個且沒有崩潰，每次同步後畫面都正確，發佈位置的檔案沒有遺失或彼此不一致

#### Scenario: 正式資產未被改動
- **WHEN** 實測結束
- **THEN** 正式角色工作目錄的 SHA-256 與實測前相同
