# release-channels Specification

## Purpose

把交付分成只給開發者的完整版與給一般使用者的發布版，並保證兩者來自同一個 release commit，並如實標示發布狀態與文件內容。

## Requirements

### Requirement: 兩個分開的交付資料夾
系統 SHALL 產生 `Character-to-Spine-v1.5.2-Developer-Master/` 與 `Character-to-Spine-v1.5.2-PoC/` 兩個不壓縮的資料夾，MUST NOT 覆蓋既有交付，MUST NOT 產生額外的壓縮包。

#### Scenario: 結構
- **WHEN** 對兩個資料夾執行結構檢查
- **THEN** 規定的項目都存在，缺的項目列在交付清單中，沒有替代檔

### Requirement: PoC 操作版 的內容限制
PoC 操作版 SHALL 含安裝檔、可攜版、CLI、Skill、使用者文件、授權文件、SBOM 與雜湊清單；MUST NOT 含專有原始碼、私鑰、未確認使用權的素材、內部審查與驗收紀錄。

#### Scenario: 內容稽核
- **WHEN** 對 PoC 操作版 執行內容稽核
- **THEN** 禁止項目的命中數為 0

### Requirement: Developer Master 的內容
Developer Master SHALL 含 release commit 的完整原始碼、規格、可重現的建置說明與紀錄、測試結果、安全與授權報告、驗收證據、角色資產、與文件；MUST NOT 含私鑰與憑證。

#### Scenario: 可重現建置
- **WHEN** 依 Developer Master 的建置說明在乾淨環境建置
- **THEN** 產出的版本與 commit 與 PoC 操作版 的建置紀錄相同

### Requirement: 同一個 release commit
APP、可攜版、CLI、Skill 與所有驗收證據 MUST 對應同一個 release commit；兩個資料夾各有涵蓋全部檔案的雜湊清單與建置紀錄。

#### Scenario: 版本一致
- **WHEN** 比對各元件回報的版本與建置紀錄中的 commit
- **THEN** 全部相同

### Requirement: 發布狀態如實
交付 SHALL 標示為 PoC，不標示為商業正式發布。必要的美術、資料安全與程式功能 Gate 全部通過時標示 PoC Completed，否則標示 PoC RC 並列出原因。核心保護未通過時 MUST NOT 輸出 PoC 操作版的安裝檔，只在開發者版提供內部建置並標示限制。安裝包沒有程式碼簽章時 MUST 標示未簽章。現況（v1.5.2 PoC）：目前發布狀態為 PoC RC（尚有 Gate 未通過）；交付資料夾與 Interview-Final 已用 release commit 4c63ecb 重新產生。

#### Scenario: 有阻擋項
- **WHEN** 任一必要 Gate 不是通過
- **THEN** 兩個資料夾的說明文件都標示 PoC RC 並列出該 Gate

### Requirement: 對外文件適合使用者閱讀
PoC 操作版 的文件與 PDF MUST NOT 含開發機路徑、帳號、私鑰或完整的專有演算法；每份 PDF MUST 逐頁檢查過。現況（v1.5.2 PoC）：逐頁檢查為文字層自動檢查與製作者轉圖檢查，沒有人逐頁目視。

#### Scenario: 文件掃描
- **WHEN** 掃描 PoC 操作版 中所有文字檔與 PDF 的文字層
- **THEN** 沒有開發機路徑與使用者名稱

### Requirement: 面試簡報與面試成果資料夾
系統 SHALL 另外交付一份面試簡報（可編輯的 PPTX 與內容一致的 PDF）與 `Interview-Final/` 資料夾（面試四張角色的原圖、分層、修復前後、骨架與 Mesh、動畫預覽、Spine 資產）。簡報 MUST NOT 把未完成的功能寫成已完成、把模擬預覽稱為官方 Viewer、或列出沒有量測依據的數字。面試素材 MUST NOT 放進 PoC 操作版。

#### Scenario: 簡報兩種格式一致
- **WHEN** 比對 PPTX 與 PDF
- **THEN** 頁數與每頁標題相同

#### Scenario: 動畫檔是真的動畫
- **WHEN** 檢查 Interview-Final 的動畫預覽
- **THEN** 每個檔可解碼、多影格、影格之間有變化
