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
| `c2s viewer open` | 開啟 Viewer 並載入目前工作目錄的角色 |
| `c2s viewer sync` | 把目前輸出發佈給開著的 Viewer：先在暫存區驗證，通過才替換，失敗自動回到上一版 |
| `c2s viewer sync --restore` | 回到上一個發佈版本 |
| `c2s viewer validate` | 檢查 JSON 是 3.8 格式且官方 runtime 可解析、Atlas region 與附件對應、貼圖頁存在且可解碼 |
| `c2s viewer close` | 關閉這個角色的 Viewer |

不帶 `-w` 時用上一次的工作目錄。結束碼：0 PASS、1 FAIL、2 BLOCKED。

## 狀態解讀

- `PASS`：Viewer 已顯示（或已同步）最新輸出。
- `unchanged`：輸出和上次發佈的一樣，沒有東西要同步。
- `BLOCKED`：找不到 Java 或 Viewer jar。照「安裝」執行後重試；仍無法安裝時照實回報 BLOCKED，其餘輸出照常交付。
- `FAIL`：輸出沒通過驗證或 Viewer 沒有成功載入。Viewer 維持上一版；看結果的訊息與 `c2s viewer validate` 定位問題，修正後再 `c2s viewer sync`。

## 熱更新與 fallback

- **熱更新**：Viewer 每 0.25 秒檢查 JSON 與 Atlas 的修改時間，改變就重新載入（畫面出現 `Reloaded.`），視窗不重啟。動畫幅度、速度、單一部件 PNG、Atlas 更新、還原都走這條路。
- **fallback**：必須關掉重開 Viewer 才生效的情況（例如 Viewer 行程已結束、載入失敗後）。結果會標明 fallback，回報時不能稱為熱更新。
- 中文路徑：Viewer 以工作目錄的相對路徑開檔，避開 Java 命令列的字碼頁問題。
