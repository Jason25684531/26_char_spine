# 官方 Skeleton Viewer 3.8.99

> 何時讀：要安裝、開啟、同步、回復 Viewer，或要解讀 Viewer 步驟的狀態時。

c2s 輸出 Spine 3.8.99 JSON（`spine/character.json`）與 Atlas（`spine/character.atlas`＋`character.png`）。Esoteric Software 的官方 Skeleton Viewer 3.8.99 不需要 Spine 授權就能載入它們並在檔案改變時自動重新載入。Viewer 畫面是官方 runtime 的實際播放；`preview/*.gif` 是 Python Simulation Preview，兩者分開稱呼。

## 安裝（你自己執行，不要請使用者做）

```
powershell -NoProfile -ExecutionPolicy Bypass -File "<SKILL_DIR>/install.ps1" -Viewer
```

- Viewer jar 從官方網址 `https://esotericsoftware.com/files/sv/skeletonViewer-3.8.99.jar` 下載，核對 SHA-256 `754b7d396ede3d7bba2daf898e601e31e9f6d4b89a8eec75410c0b07c4cddeea` 後放到 `%LOCALAPPDATA%\character-to-spine\viewer\`。
- 機器上已有可用的 Java（PATH、`Program Files\Eclipse Adoptium`、`Program Files\Java`）就沿用；沒有才下載 Temurin 17 JRE 到 `%LOCALAPPDATA%\character-to-spine\java\`。
- 已安裝且雜湊正確時不會重新下載；雜湊不符時刪除並重新下載。不改 PATH、不需要系統管理員。
- 使用者自己有 jar：`install.ps1 -Viewer -ViewerJar <路徑>`（一樣核對雜湊）。
- 改向：環境變數 `C2S_JAVA`（java.exe）、`C2S_SKELETON_VIEWER`（jar）。
- 移除：`install.ps1 -Uninstall` 一併移除 viewer 與 java 資料夾。
- 確認：`c2s doctor` 的「Java」「Skeleton Viewer」都是 PASS。

## 指令

| 指令 | 作用 |
|---|---|
| `c2s run <圖片> --resume --viewer` | 流程成功後開啟 Viewer；已開啟同一角色時改為同步，不會開第二個視窗 |
| `c2s viewer open` | 在使用者桌面開啟 Viewer 並載入目前工作目錄的角色。Viewer 行程在視窗出現前就結束，或 30 秒內等不到視窗時回 FAIL 並說明原因 |
| `c2s viewer sync` | 把目前輸出發佈給開著的 Viewer：先在暫存區驗證，通過才替換，失敗自動回到上一版 |
| `c2s viewer sync --restore` | 回到上一個發佈版本：只還原 `spine/` 的輸出，`parts.json` 的參數不變；先在暫存區準備，失敗維持原狀，還原前的檔案留在 `spine/history/` |
| `c2s viewer validate` | 檢查 JSON 是 3.8 格式且官方 runtime 可解析、Atlas region 與附件對應、貼圖頁存在且可解碼 |
| `c2s viewer close` | 只關閉本程式在使用者桌面開的這個角色的 Viewer。不是本程式啟動的 Viewer（例如使用者自己開的）不會被關，只清除紀錄 |

不帶 `-w` 時用上一次的工作目錄。結束碼：0 PASS、1 FAIL、2 BLOCKED（缺 Java 或 Viewer）、4 BLOCKED（專案正被 Assistant 或另一個 c2s 寫入，什麼都沒改；等它完成後重跑）。`c2s viewer validate` 是唯讀的，寫入中也能執行。

## 狀態解讀

- `PASS`：Viewer 已顯示（或已同步）最新輸出。
- `unchanged`：輸出和上次發佈的一樣，沒有東西要同步。
- `BLOCKED`（結束碼 2）：找不到 Java 或 Viewer jar。照「安裝」執行後重試；仍無法安裝時照實回報 BLOCKED，其餘輸出照常交付。
- `FAIL`：輸出沒通過驗證或 Viewer 沒有成功載入。Viewer 維持上一版；看結果的訊息與 `c2s viewer validate` 定位問題，修正後再 `c2s viewer sync`。

## 熱更新與重開

`c2s viewer sync` 的結果另有：
- `viewer`：`running`＝本程式在使用者桌面開的這個角色的 Viewer 開著、看得到視窗；其他情況都是 `not_running`。紀錄的 Viewer 是本程式啟動且還在執行時附 `pid` 與 `desktop`：`desktop` 為 null 是使用者桌面；有名稱（例如 `c2s_test`）是自動化開在隔離桌面的 Viewer，使用者看不到，所以回 `not_running`。
- 紀錄的行程已結束、PID 被別的程式重用，或不是本程式啟動的，下一次 `sync`、`open`、`close` 會清除這筆紀錄，不碰那個行程。
- `reload`：`hot`＝Viewer 開著且這次發佈成功，JSON 最後寫入、行程沒有重啟，由 Viewer 自己重新載入；`none`＝沒有發佈（`unchanged`、FAIL、BLOCKED）或 Viewer 沒開著。

- **熱更新**：Viewer 每 0.25 秒檢查 JSON 與 Atlas 的修改時間，改變就重新載入（畫面出現 `Reloaded.`），視窗不重啟。動畫幅度、速度、單一部件 PNG、Atlas 更新、還原都走這條路。`reload: "hot"` 只代表檔案已發佈給開著的 Viewer，程式不會偵測 Viewer 是否真的載入成功；要以畫面為準。
- **重開**：`viewer` 為 `not_running`，或畫面沒有更新、停在錯誤時，執行 `c2s viewer close` 再 `c2s viewer open`。程式不會自動改用重開，回報時不能稱為熱更新。
- 構圖：開啟時依骨架的高度與寬度設定 Zoom，讓整個角色落在 800×600 視窗內（原點在畫面正中央，左側控制面板可能蓋住角色左緣，可按面板右上的 `-` 收起）。
- 中文路徑：Viewer 以工作目錄的相對路徑開檔，避開 Java 命令列的字碼頁問題。

## 自動化與擷取：只用隔離桌面

- 測試、自我測試與驗收擷取一律把 Viewer 開在隔離桌面（`viewer_bridge.open_viewer(wd, desktop=<名稱>, job=<Job Object>)`），使用者桌面不會出現 Viewer 視窗，也不會被搶前景。沒有「在使用者桌面背景開啟」的模式；舊的 `C2S_VIEWER_BACKGROUND`、`C2S_VIEWER_DESKTOP` 環境變數已刪除。
- 擷取腳本 `viewer_evidence.py --desktop <名稱>`、`viewer_sync_test.py --desktop <名稱>`（都在 `scripts/release/`）預設 `c2s_test`（`assistant_evidence.py` 固定用 `c2s_test`），Java 改用 Mesa 軟體 OpenGL 的複本（隔離桌面上的顯示卡 OpenGL 畫不出畫面）。
- 腳本啟動的 Viewer 都放進一個 Job Object，裡面只有本腳本啟動的行程；腳本結束（含被強制結束）時它們跟著結束，使用者自己開的 Viewer 不受影響。
