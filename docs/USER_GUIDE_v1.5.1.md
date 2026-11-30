# Character-to-Spine Assistant 使用說明 v1.5.1

> 骨架版：步驟依目前程式的按鈕名稱撰寫，截圖位置先以占位標出，之後由驗收腳本以實際執行的程式擷取後替換。內容以最終驗收報告為準。

## 1. 安裝與啟動

1. 執行 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`。不需要系統管理員權限，也不需要安裝 Python。
2. 安裝位置預設為 `%LOCALAPPDATA%\Programs\Character-to-Spine Assistant`，可按「Browse」改到其他資料夾（路徑可含中文與空白）。
3. 視需要勾選「建立桌面捷徑」，按「Install」完成安裝。
4. 從開始功能表點「Character-to-Spine Assistant」啟動。

![安裝精靈的安裝位置頁](screenshots/install_dir.png)
![啟動後的主視窗](screenshots/main_window.png)

不想安裝時，可解壓 `Character-to-Spine-Assistant-v1.5.1-Portable.zip`，直接執行資料夾內的 `Character-to-Spine-Assistant.exe`。

解除安裝：Windows「設定 → 應用程式」找到 Character-to-Spine Assistant 解除安裝。只會移除程式本身，你的角色專案、輸出資料夾與設定都會保留。

## 2. 首次設定 Agent 與 Viewer

第一次啟動時程式會檢查環境，在「環境設定」列出每個元件的狀態。

1. 按「環境設定」查看清單：Claude Code／Codex（產生部件定義用）、Java、Skeleton Viewer、輸出位置。
2. **Agent**：需要本機已安裝並登入 Claude Code 或 Codex。Assistant 不讀取也不保存你的 Token。沒有 Agent 時，仍可使用既有的 `parts.json`。
3. **Viewer 與 Java**：按「下載並安裝 Viewer／Java」，程式從官方網址下載並核對 SHA-256，放在 `%LOCALAPPDATA%\character-to-spine\`。已有的話按「指定既有 Viewer…」「指定既有 Java…」選檔案。
4. 按「重新檢查」，確認各項顯示可用。
5. 按「輸出資料夾」選擇角色專案要存放的位置。

![環境設定視窗](screenshots/environment.png)
![下載 Viewer 與 Java 的進度](screenshots/viewer_download.png)

## 3. 匯入圖片並生成角色

1. 按「匯入角色圖片」，選一張 PNG 或 JPG 角色圖。
2. 在動作清單勾選要的動畫（Idle、Happy，可加 Walk、Shake），需要時在描述欄輸入對動作的期待，例如「活潑開心，頭髮自然擺動」。
3. 按「一鍵生成角色」。進度區依序顯示分析、拆圖、骨架、動畫、露出範圍、匯出、驗收各階段；可按「取消」，目前階段跑完就停。
4. 完成後 Viewer 自動開啟並播放第一段動畫。

![匯入圖片後的專案畫面](screenshots/import_image.png)
![生成中的進度](screenshots/generate_progress.png)
![生成完成並開啟 Viewer](screenshots/generate_done_viewer.png)

已經生成過的角色：按「開啟既有專案」選角色的工作目錄。

## 4. 調整動畫與即時同步

1. 拖動滑桿：動作幅度、頭髮擺動、身體彈性（0～2.5）、動畫速度（0.5～2.0）。放開後約 0.4 秒自動重算。
2. 開著「即時同步」時，Viewer 在原本的視窗內重新載入，不需要重開；狀態區顯示同步結果。
3. 想回到預設值時按「還原」（參數回到 1.0）。
4. Viewer 被關掉時按「開啟 Viewer」重新開啟。

![動畫參數滑桿](screenshots/params_sliders.png)
![調整後 Viewer 即時更新](screenshots/params_synced_viewer.png)

## 5. 局部補圖、還原、匯出與常見問題

### 局部補圖

1. 在圖層清單選一個部件，按「局部補圖」，選一張同尺寸的 PNG。
2. 只有這個部件被替換；之後自動重算露出範圍、匯出並同步到 Viewer。

![局部補圖選擇部件](screenshots/replace_part.png)

### 版本還原

按「版本還原」，Viewer 回到上一個發佈版本，動畫參數一起回到該版。

![版本還原後的狀態](screenshots/restore.png)

### 品質檢查

按「品質檢查」，列出每一項的 PASS／FAIL／BLOCKED 與原因。檢查不會修改任何檔案。

![品質檢查結果](screenshots/quality_check.png)

### 匯出

按「匯出角色資產」，選目的資料夾。會複製 `character.json`、`character.atlas`、貼圖頁、`images/`、`layers/` 與 `validation_report.json` 到 `<目的資料夾>/<角色名>/`，可直接交給 Spine 3.8 專案使用。

![匯出完成](screenshots/export.png)

### 常見問題

| 狀況 | 原因與處理 |
|---|---|
| 生成時要求提供部件定義 | 沒有可用的 Claude Code／Codex。到「環境設定」確認登入，或把既有的 `<圖名>.parts.json` 放在圖片旁 |
| Viewer 步驟顯示 BLOCKED | 缺 Java 或 Skeleton Viewer。按「下載並安裝 Viewer／Java」或指定既有路徑；其他輸出不受影響 |
| 顯示「這個專案正在執行另一個工作」 | 同一個專案同時只能跑一個工作（含命令列的 `c2s`）。等目前工作結束 |
| 同步後 Viewer 沒有變化 | 參數沒有實際改變時不會重新發佈；狀態區會顯示「沒有變更」 |
| 品質檢查有部件要人工補畫 | 見工作目錄的 `repair_tasks.md` 與 `manual/<部件>/`，畫好後用「局部補圖」匯入 |

## 需要的截圖檔名

`install_dir.png`、`main_window.png`、`environment.png`、`viewer_download.png`、`import_image.png`、`generate_progress.png`、`generate_done_viewer.png`、`params_sliders.png`、`params_synced_viewer.png`、`replace_part.png`、`restore.png`、`quality_check.png`、`export.png`（放在 `docs/screenshots/`）。
