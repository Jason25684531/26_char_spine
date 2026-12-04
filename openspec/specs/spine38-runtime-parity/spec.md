# spine38-runtime-parity Specification

## Purpose

改為輸出 Spine 3.8.99 時，先凍結 v1.4.1 基準，再以官方 3.8 runtime 逐格取樣每個角色每段動畫並與基準比對骨頭變換與算圖結果，把問題分成既有、新增、已修正、尚未解決四類，新增且未修正為 0 才算 Zero New Regression；既有素材不重做。

## Requirements

### Requirement: 不可變動的 v1.4.1 基準
在修改任何程式之前，系統 SHALL 建立基準紀錄：v1.4.1 的 Git commit、`output/v1.4.1/acceptance/` 內全部角色的圖片、`rig.json`、`animations.json`、遮罩、預覽與驗收結果的 SHA-256 清單、完整測試的結果、以及依實際輸出列出的角色×動畫矩陣。基準檔案 MUST NOT 被之後的任何步驟改寫。

#### Scenario: 建立基準
- **WHEN** 執行基準工具
- **THEN** `docs/acceptance/v1.5.0/baseline/` 內有 commit、SHA-256 清單、測試結果與矩陣；矩陣列出 10 個角色與 24 段動畫的名稱與長度，並說明舊報告中動畫段數統計（17／18）與實際清單的差異來源

#### Scenario: 結束時核對
- **WHEN** 全部工作完成後重新計算 `output/v1.4.1/` 的 SHA-256
- **THEN** 與基準清單完全相同；有任何不同時 Release Gate 為 FAIL

### Requirement: 以官方 3.8 runtime 驗證解析與取樣
系統 SHALL 以官方 Spine 3.8 runtime（Skeleton Viewer 3.8.99 jar 內的 runtime）讀取每個角色輸出的 JSON，並逐格取樣每段動畫每根骨頭的世界座標、旋轉與縮放。以本專案自己重寫的解讀器取樣的結果 MUST NOT 作為這項驗證的證據。

#### Scenario: 全部角色可解析
- **WHEN** 對 10 個角色的 `spine/character.json` 執行取樣器
- **THEN** 每個角色都成功解析，輸出的骨頭、插槽、動畫名稱與數量、動畫長度與 JSON 內容相符

#### Scenario: 沒有 Java 或 Viewer jar
- **WHEN** 取樣器無法執行
- **THEN** 這項驗證的狀態為 BLOCKED 並說明缺少什麼，不以其他取樣結果代替

### Requirement: 新舊逐格一致
系統 SHALL 把官方 3.8 runtime 的取樣結果與 v1.4.1 基準的取樣結果逐格比對（60 fps，包含全部原關鍵格時間、關鍵格之間的中間格與循環首尾格），並輸出每個角色每段動畫的最大差值。門檻在量測前凍結：骨頭與附件角點的世界座標差 ≤ 0.5 px、世界旋轉差 ≤ 0.1°、世界縮放差 ≤ 0.002；動畫名稱、數量、長度、骨頭階層與 setup 值、插槽順序與附件 MUST 完全相同。門檻 MUST NOT 為了通過而放寬。

#### Scenario: 全部通過
- **WHEN** 10 個角色 24 段動畫的比對都在門檻內
- **THEN** 比對報告逐段列出最大差值與發生的骨頭和時間，狀態為 PASS

#### Scenario: 超過門檻
- **WHEN** 任何一段動畫超過門檻
- **THEN** 狀態為 FAIL，並指出動畫、骨頭、時間與差值；修正必須發生在匯出器，不修改 `animations.json` 的動畫設計

#### Scenario: 循環接縫
- **WHEN** 比較每段動畫首格與尾格的姿勢
- **THEN** 新版本的首尾差不大於 v1.4.1 的首尾差

### Requirement: 算圖結果一致
系統 SHALL 以官方 3.8 runtime 取樣到的骨頭變換，用與 v1.4.1 相同的算圖方式輸出每段動畫的畫面，並與 v1.4.1 的對應畫面比對。

#### Scenario: 畫面比對
- **WHEN** 比對同一時間點的新舊畫面
- **THEN** 報告列出每段動畫的最大像素差與差異位置；出現新的破圖、白縫、錯位或跳動時狀態為 FAIL

### Requirement: 問題歸類與 Zero New Regression
驗收報告 SHALL 把每個發現的問題歸為四類之一：v1.4.1 既有、本次遷移新增、本次已修正、尚未解決。歸類 MUST 以 v1.4.1 基準的對應證據為依據。「本次遷移新增」且未修正的問題數量 MUST 為 0 才算通過。v1.4.1 既有的問題 MUST NOT 被記為新版本通過。

#### Scenario: 既有問題
- **WHEN** 某個問題在 v1.4.1 的對應畫面上同樣存在
- **THEN** 歸為「v1.4.1 既有」，列出兩個版本的證據，新版本的該項狀態維持 v1.4.1 的狀態

#### Scenario: 遷移造成的問題
- **WHEN** 某個問題只出現在新版本
- **THEN** 歸為「本次遷移新增」；修正並重新驗收後改為「本次已修正」並附修正前後的證據

### Requirement: 既有素材不重做
遷移 SHALL 沿用既有的原始角色圖、`parts.json`、分層 PNG、補圖成果、骨架與動畫設計，MUST NOT 重新執行 AI 生圖、拆圖或補圖。只有實測證明動畫露出區域改變時才可重新計算露出範圍，且 MUST 留下修改前後的證據與差異說明。

#### Scenario: 遷移既有角色
- **WHEN** 把 v1.4.1 的工作目錄遷移到 v1.5.0
- **THEN** 只重新執行匯出、Atlas 打包、驗證與預覽；分層 PNG、遮罩、`parts.json`、`rig.json`、`animations.json` 的 SHA-256 與基準相同
