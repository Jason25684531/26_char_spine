# Character-to-Spine Assistant 使用說明 v1.5.1

> 截圖由 `scripts/release/assistant_evidence.py` 在真實程式與官方 Skeleton Viewer 3.8.99 上擷取（Viewer 視窗以 PrintWindow 擷取）。沒有對應實際畫面的步驟以文字說明，不放示意圖。

## 1. 安裝與啟動

1. 執行 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`。不需要系統管理員權限，也不需要安裝 Python。
2. 安裝位置預設為 `%LOCALAPPDATA%\Programs\Character-to-Spine Assistant`，可按「Browse」改到其他資料夾（路徑可含中文與空白）。
3. 視需要勾選「建立桌面捷徑」，按「Install」完成安裝。
4. 從開始功能表點「Character-to-Spine Assistant」啟動。

（安裝精靈的畫面這次沒有擷取：安裝位置頁只有路徑欄與「Browse」「Install」按鈕。）

![啟動後的主視窗](screenshots/main_window.png)

不想安裝時，可解壓 `Character-to-Spine-Assistant-v1.5.1-Portable.zip`，直接執行資料夾內的 `Character-to-Spine-Assistant.exe`。

解除安裝：Windows「設定 → 應用程式」找到 Character-to-Spine Assistant 解除安裝。只會移除程式本身，你的角色專案、輸出資料夾與設定都會保留。

## 2. 首次設定 Agent 與 Viewer

第一次啟動時程式會檢查環境，在「環境設定」列出每個元件的狀態。

1. 按上方的「環境設定」。表格列出每一項的狀態（通過／BLOCKED／FAIL）與說明；必要的是 Python、套件、Java、Skeleton Viewer、輸出位置，GPU、Codex、Spine 等可選。沒通過的項目在說明欄寫「處理方式」，都是在這個視窗內就能做的操作。表格下方是本機 Agent（Claude Code／Codex）的偵測結果。
2. **Agent**：需要本機已安裝並登入 Claude Code 或 Codex。Assistant 不讀取也不保存你的 Token。沒有 Agent 時，仍可使用既有的 `parts.json`。
3. **Viewer 與 Java**：按「下載並安裝 Viewer／Java」，程式從官方網址下載並核對 SHA-256，放在 `%LOCALAPPDATA%\character-to-spine\`。已有的話按「指定既有 Viewer…」「指定既有 Java…」選檔案。
4. 按「重新檢查」，確認 Java 與 Skeleton Viewer 顯示「通過」。
5. 回到主視窗，按上方的「輸出位置…」選擇新專案要存放的資料夾（可含中文與空白；沒選時建在 `output\<圖檔名>`）。旁邊的「開啟資料夾」在檔案總管開啟目前專案。

![環境設定視窗](screenshots/environment.png)
下載時視窗下方顯示進度條與「下載中 x / y KB」，可按「取消下載」；SHA-256 不符時不會留下檔案。（這次驗收機器已有 Viewer，沒有下載進度的截圖。）

## 3. 匯入圖片並生成角色

1. 按「匯入角色圖片」，選一張 PNG 或 JPG 角色圖。
2. 在右上「動畫類型」按 Happy、Walk、Shake 選要的動畫（可複選；Idle 一律包含）。
3. 按右下的「一鍵生成角色」。視窗最下方「目前階段」每秒更新目前在跑的階段（分析圖片、拆圖與補圖、建立骨架、建立動畫、計算露出範圍、輸出 Spine 3.8、驗證）與已完成幾個階段。一鍵生成開始後無法中途取消（「取消」按鈕會停用），請等它完成。
4. 完成後 Skeleton Viewer 自動開啟並播放動畫。
5. 新圖片還沒有部件設定（parts.json）時：有 Claude Code／Codex 會先詢問是否交給它在本機分析；沒有時，狀態區以紅字顯示原因與下一步（安裝並登入 Agent，或把 `<圖檔名>.parts.json` 放在圖片旁再按一次）。

![匯入圖片後的專案畫面](screenshots/import_image.png)
（「生成中的進度」與「沒有 Agent 時的原因與下一步」這次沒有擷取到：驗收機器記憶體不足，分析階段先以「可用記憶體不足…請稍後重試，或先關閉其他程式」停下，畫面同樣在狀態區以紅字顯示原因與下一步。）
![按「開啟 Viewer」後官方 Skeleton Viewer 3.8.99 播放中的角色](screenshots/generate_done_viewer.png)

已經生成過的角色：按「開啟既有專案」選角色的工作目錄，或從「最近專案」下拉選。專案資料夾搬到別處（含中文、空白的路徑）後，從新位置開啟一樣可以調整、同步與還原。開啟後按「開啟 Viewer」在 Skeleton Viewer 播放。

## 4. 調整動畫與即時同步

1. 在「動畫參數」右上的「調整對象」選要調整的動畫（例如 Happy）。
2. 拖動滑桿：動作幅度、頭髮擺動、身體彈性（0～250%）、動畫速度（50～200%）。放開後約 0.4 秒自動重算並同步到 Viewer，Viewer 在原本的視窗內重新載入，不需要重開。最下方顯示「成功」、最後同步時間與「重新載入方式：熱更新」。
3. 想回到預設值時按滑桿右邊的「還原」（回到 100%）。
4. 某組參數做不出來時（例如部分角色的 Happy 速度 200%），狀態區顯示「失敗」與原因，Viewer 保留上一版；把滑桿調小一點或按「還原」即可。速度調高會讓動畫變短，品質檢查要求 Happy 至少 2 秒，速度 200% 的 2.4 秒動畫會變成 1.2 秒而被標為未通過。
5. 「即時同步」按鈕依目前參數重算一次並同步；Viewer 被關掉時按「開啟 Viewer」重新開啟。
6. 有 Claude Code／Codex 時，可在滑桿下方的需求欄輸入描述（例如「讓角色更活潑，頭髮自然擺動」）按「送出」，由 Agent 換成目前選取動畫的參數後自動同步。

![動畫參數滑桿](screenshots/params_sliders.png)
![調整後 Viewer 即時更新](screenshots/params_synced_viewer.png)

## 5. 局部補圖、還原、匯出與常見問題

### 局部補圖

1. 在左側「部件」清單選一個部件，按「局部補圖」，選一張同尺寸的 PNG。
2. 只有這個部件被替換；之後自動重算露出範圍、匯出並同步到 Viewer。

（局部補圖這次沒有成功的截圖：在 Happy 速度 200% 的參數下，重算露出範圍失敗，狀態區顯示原因與「把剛調整的滑桿調小一點，或按『還原』」；Viewer 保留上一版。）

### 版本還原

按「版本還原」，Viewer 回到上一個發佈版本，動畫參數一起回到該版。

![版本還原後的狀態](screenshots/restore.png)

### 品質檢查

按「品質檢查」，最下方顯示整體結果與未通過項目的原因；按右下「執行紀錄 ▸」展開，可看到每一項的 PASS／FAIL／BLOCKED 與原因。檢查不會修改任何檔案。

![品質檢查結果（左側預覽的洋紅色帽子是驗收時用來測試局部補圖的變色部件）](screenshots/quality_check.png)

### 匯出

按「匯出角色資產」，選目的資料夾（可含中文與空白）。會複製 `character.json`、`character.atlas`、貼圖頁、`images/`、`layers/` 與 `validation_report.json` 到 `<目的資料夾>/<角色名>/`，可直接交給 Spine 3.8 專案使用。

![匯出完成](screenshots/export.png)

### 常見問題

| 狀況 | 原因與處理 |
|---|---|
| 生成時要求提供部件定義 | 沒有可用的 Claude Code／Codex。到「環境設定」確認登入，或把既有的 `<圖名>.parts.json` 放在圖片旁 |
| Viewer 步驟顯示 BLOCKED | 缺 Java 或 Skeleton Viewer。按「下載並安裝 Viewer／Java」或指定既有路徑；其他輸出不受影響 |
| 顯示「這個專案正在執行另一個工作」 | 同一個專案同時只能跑一個工作（含命令列的 `c2s`）。等目前工作結束 |
| 同步後 Viewer 沒有變化 | 參數沒有實際改變時不會重新發佈；狀態區會顯示「沒有變更」 |
| 品質檢查有部件要人工補畫 | 見工作目錄的 `repair_tasks.md` 與 `manual/<部件>/`，畫好後用「局部補圖」匯入 |

## 截圖

`docs/screenshots/` 內的截圖都來自 `assistant_evidence.py` 的實際執行；`install_dir.png`、`viewer_download.png`、`generate_progress.png`、`replace_part.png` 這次沒有對應的實際畫面，以文字說明代替。`environment.png` 是實際下載並核對 Viewer 後重開環境設定的畫面。
