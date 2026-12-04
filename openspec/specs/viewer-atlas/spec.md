# viewer-atlas Specification

## Purpose

由 `spine/images/` 的分層 PNG 產生 Spine 3.8 可讀的 `character.atlas` 與貼圖頁，每個附件對應同名 region；打包時不旋轉、裁切、位移或改色並在部件間加間距與外擴防滲色，讓官方 Skeleton Viewer 在含中文與空白的 Windows 路徑下也能直接載入角色。

## Requirements

### Requirement: 由分層 PNG 產生 Atlas
匯出 SHALL 沿用 `spine/images/` 的 PNG 產生 `spine/character.atlas` 與一張以上的貼圖頁（第一頁為 `spine/character.png`），格式為 Spine 3.8 可讀的 Atlas。每個附件 MUST 有一個同名的 region；Atlas 內記錄的貼圖頁檔名 MUST 與實際檔案一致。

#### Scenario: 角色輸出內容
- **WHEN** 對一個角色執行 export
- **THEN** `spine/` 內有 `character.json`、`character.atlas`、`character.png` 與 `images/`

#### Scenario: region 與附件對應
- **WHEN** 檢查 Atlas
- **THEN** default skin 的每個附件名稱都有對應的 region，region 的尺寸等於附件的寬高，沒有多餘或缺少的 region

#### Scenario: 多頁
- **WHEN** 全部部件放不進單頁尺寸上限
- **THEN** 產生多張貼圖頁，Atlas 列出每一頁與其 region，官方 Viewer 仍能載入

### Requirement: 打包不改變圖片
Atlas 打包 MUST NOT 旋轉、裁切或位移任何部件，MUST NOT 改變顏色；相鄰部件之間 MUST 有間距與邊緣外擴，避免取樣時滲色。透明度的處理（是否預乘 alpha）MUST 與官方 Viewer 載入時的設定一致。`spine/images/` 的原始 PNG MUST 保持不變。

#### Scenario: 還原比對
- **WHEN** 把每個 region 從貼圖頁取出並還原成非預乘
- **THEN** 尺寸與來源 PNG 完全相同，alpha 值相同，顏色差乘上 alpha 後不超過 1/255，不透明像素完全相同

#### Scenario: 邊緣品質
- **WHEN** 在官方 Viewer 內局部放大部件邊緣
- **THEN** 沒有因為 alpha 設定錯誤產生的黑邊、白邊，也沒有相鄰部件的顏色滲入

### Requirement: 路徑相容
Atlas 與 Viewer 輸出 SHALL 在含有中文（含簡體字）、空白的 Windows 路徑下正常產生與載入。

#### Scenario: 中文與空白路徑
- **WHEN** 工作目錄是 `人物 拷贝`、`转场2` 或 `预中奖`
- **THEN** export 成功，官方 Viewer 能載入該角色且貼圖正確顯示
