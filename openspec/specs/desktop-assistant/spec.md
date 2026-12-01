# desktop-assistant Specification

## Purpose

提供 Windows 桌面視窗 Character-to-Spine Assistant，讓不用命令列的使用者匯入角色圖、一鍵生成、調整動畫參數後批次套用並同步官方 Viewer、局部補圖、還原與匯出；所有處理都呼叫與 CLI 相同的共用核心，耗時工作在背景執行且可取消，並保護專案與歷史輸出。

## Requirements

### Requirement: 桌面主介面
Assistant SHALL 是 Windows 桌面視窗，版面依參考圖：頂部專案管理（匯入圖片、開啟既有專案、最近專案、輸出資料夾、環境設定）；左側角色預覽（原圖、分層預覽、部件選擇、原圖與結果切換）；右側自動化階段與動畫類型（Idle、Happy、Walk、Shake）；下方動畫參數與操作按鈕；狀態區顯示目前階段、進度、Viewer 狀態、最後同步時間、重新載入方式、錯誤原因與可展開的紀錄。介面文字為繁體中文，在 1920×1080 與 125%、150% 縮放下不裁切，長檔名以省略顯示。

#### Scenario: 開啟既有角色
- **WHEN** 選擇一個既有的角色工作目錄
- **THEN** 左側顯示原圖與分層預覽，右側階段依已有的產物標示完成，動畫類型顯示該角色已有的動畫

#### Scenario: 拖入圖片
- **WHEN** 把一張 PNG 或 JPG 拖進視窗
- **THEN** 建立以圖片檔名命名的專案並顯示原圖

### Requirement: UI 只呼叫共用核心
Assistant MUST 透過與 CLI 相同的核心函式與工作目錄完成所有運算，MUST NOT 複製拆圖、補圖、骨架、動畫、匯出或同步的邏輯。

#### Scenario: 與 CLI 互通
- **WHEN** 用 Assistant 產生一個角色後，在同一工作目錄執行 `c2s validate`
- **THEN** 指令正常完成；反之由 CLI 產生的工作目錄也能被 Assistant 開啟

### Requirement: 階段依賴
各自動化階段 SHALL 檢查前置階段是否完成；未完成時該階段不可單獨執行，並說明缺少什麼。

#### Scenario: 尚未拆圖就要建立動畫
- **WHEN** 專案沒有分層結果時要求建立動畫
- **THEN** 操作不執行，狀態區說明需要先完成拆圖與骨架

### Requirement: 每個控制項都有實際功能
每個按鈕與滑桿 MUST 對應核心已支援的功能。動作幅度對應 `motion_overrides.<動畫>.energy`，頭髮擺動對應 `hair` 倍率，身體彈性對應 `body` 倍率，動畫速度對應 `motion_overrides.<動畫>.speed`。沒有後端的參數 MUST NOT 顯示為可操作。每個滑桿顯示數值並可還原預設值。

#### Scenario: 調整幅度
- **WHEN** 把 Happy 的動作幅度由 100% 調到 120%
- **THEN** `parts.json` 的 `motion_overrides.happy.energy` 為 1.2，重新產生的 Happy 旋轉峰值變大；原圖看得見的像素不變，只有重算露出範圍後的補圖圈可能改變

#### Scenario: 調整速度
- **WHEN** 把某段動畫的速度設為 2.0
- **THEN** 該動畫的長度為原本的一半，關鍵格的數值不變

#### Scenario: 還原預設
- **WHEN** 按下滑桿的還原
- **THEN** 對應的覆寫值被移除，數值回到 100%

### Requirement: 只重跑必要階段並即時同步
參數改變 SHALL 只重跑動畫、露出範圍、匯出與 Viewer 同步；局部補圖 SHALL 只改指定部件；一鍵生成才跑完整流程。調整滑桿 MUST NOT 立即啟動後端運算：預設由使用者按「套用參數並同步 Viewer」集中套用一次；選用的自動同步在停手至少 1.5 秒後才套用，拖曳期間不觸發。幅度或速度改變 MUST 重新檢查露出範圍。

#### Scenario: 滑桿連續拖動
- **WHEN** 一秒內拖動滑桿經過多個數值
- **THEN** 拖動期間不啟動任何工作；按下「套用參數並同步 Viewer」後才以最後的數值執行一次重新產生

#### Scenario: 局部補圖
- **WHEN** 以一張修好的 PNG 取代一個部件
- **THEN** 只有該部件的圖片雜湊改變，Viewer 在同一個行程內顯示更新

#### Scenario: Viewer 同步結果
- **WHEN** 同步完成
- **THEN** 狀態區顯示 Viewer 是否執行中、行程是否不變、重新載入方式與時間

### Requirement: 耗時工作不阻塞介面且可取消
拆圖、補圖、生成、匯出等工作 SHALL 在背景執行並回報階段與進度；使用者可取消，取消或失敗後 MUST 保留上一個完整可用的發佈版本，並顯示原因與下一步。同一專案同時只允許一個工作。

#### Scenario: 工作失敗
- **WHEN** 生成中途某個階段出錯
- **THEN** 介面保持可操作，狀態區顯示錯誤原因與建議，Viewer 仍顯示上一版

#### Scenario: 重複觸發
- **WHEN** 工作進行中再按一鍵生成
- **THEN** 不會啟動第二個工作

### Requirement: 專案保護
Assistant SHALL 記住最近使用的專案、支援版本還原與匯出角色資產；設定與最近專案清單存在使用者設定目錄，專案搬移後以新位置開啟仍可同步與還原。MUST NOT 寫入 v1.4.1、v1.5.0 的驗收輸出。

#### Scenario: 還原
- **WHEN** 調整參數並同步後按版本還原
- **THEN** 發佈內容與參數都回到上一版，Viewer 顯示恢復

#### Scenario: 匯出
- **WHEN** 按匯出並選擇資料夾
- **THEN** 該資料夾得到 Spine 3.8.99 的 JSON、Atlas、貼圖頁、原始分層 PNG 與驗證報告

#### Scenario: 專案搬移
- **WHEN** 把專案資料夾移到含中文與空白的另一個路徑後開啟
- **THEN** 預覽、同步與還原都正常

### Requirement: 環境檢查與引導
首次啟動與環境設定頁 SHALL 檢查核心套件、Java、Skeleton Viewer、補圖模型、Claude Code／Codex 與輸出位置的寫入權限；缺少時以中文說明並提供自動安裝或指定既有路徑，MUST NOT 要求使用者操作命令列或修改環境變數。

#### Scenario: 缺少 Viewer
- **WHEN** 找不到 Skeleton Viewer
- **THEN** 介面提供下載並核對雜湊的按鈕與指定既有檔案的選項，完成後檢查項目變為通過
