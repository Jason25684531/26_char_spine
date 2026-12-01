# Spec Delta

## Purpose

提供 Standard 與 High Quality 兩種拆補圖模式，並規定高品質模式的候選來源、候選匯入方式與推測性補圖的紀錄。

## ADDED Requirements

### Requirement: 兩種品質模式
系統 SHALL 提供 Standard 與 High Quality 兩種拆補圖模式，CLI、Skill 與 Assistant 都能選擇，預設為 Standard。Standard 模式的輸出 MUST 與加入本功能前相同。

#### Scenario: Standard 不變
- **WHEN** 以 Standard 模式對同一張圖、同樣設定重新產生
- **THEN** 分層圖與 Spine 輸出的雜湊與加入本功能前相同

#### Scenario: 選擇高品質
- **WHEN** 以 High Quality 模式產生
- **THEN** 結果紀錄標示模式為 High Quality，並列出每個部件實際採用的候選來源

### Requirement: 高品質模式強制部件純度
High Quality 模式 SHALL 在發布前對每個部件執行純度檢查與邊緣檢查；不通過的部件 MUST 進入重建流程或標為未通過，MUST NOT 以通過狀態發布。原圖的可見像素 MUST 保留，原圖本來就有的空隙 MUST 保留。

#### Scenario: 原圖像素保留
- **WHEN** 比較高品質圖層合成後的結果與原圖
- **THEN** 原圖可見區域的像素差異在既有門檻內

#### Scenario: 原圖空隙保留
- **WHEN** 原圖中手臂與身體之間本來透出背景
- **THEN** 高品質結果在初始姿勢下該處仍然透出背景

### Requirement: 遮擋區域的候選階梯
被遮住的區域 SHALL 依序嘗試本機候選（See-through 候選、MI-GAN、本機生成式補圖），每個候選通過純度與邊緣檢查才採用；全部不通過時該部件標為需要人工或進階候選，並保留各候選供比較。

#### Scenario: 第一個候選不通過
- **WHEN** 第一個候選有跨部件污染
- **THEN** 系統嘗試下一個候選，紀錄中留下第一個候選被拒絕的原因

#### Scenario: 全部不通過
- **WHEN** 所有本機候選都不通過
- **THEN** 該部件狀態為未通過並列入人工補畫清單，不以通過發布

### Requirement: 候選 PNG 匯入與自動對位
系統 SHALL 接受外部產生的候選 PNG（任何來源），自動對位、配色、套遮罩後與部件合併，並套用與其他候選相同的檢查。這個功能 MUST 標示為人工提供候選，MUST NOT 描述為自動生成。

#### Scenario: 匯入外部候選
- **WHEN** 使用者為一個部件提供一張外部候選 PNG
- **THEN** 系統完成對位與合併，結果通過檢查才發布，來源紀錄為人工提供

#### Scenario: 尺寸或位置不符
- **WHEN** 候選 PNG 的尺寸或位置與部件不同
- **THEN** 系統自動對位；無法對位時回報原因且不改動已發布的圖層

### Requirement: 上傳圖片需要明確授權
任何會把角色圖片送到本機以外的候選來源 SHALL 只在該專案已有明確同意紀錄時使用；沒有同意紀錄時該來源記為 BLOCKED 並說明原因，流程以本機候選繼續。

#### Scenario: 沒有同意紀錄
- **WHEN** 高品質模式執行時該專案沒有上傳同意紀錄
- **THEN** 不呼叫任何雲端影像生成，結果紀錄該來源為 BLOCKED

### Requirement: 推測性補圖留紀錄
對原圖看不到的區域所補的內容 SHALL 逐部件記錄範圍、來源與採用的候選，並輸出補圖範圍圖。

#### Scenario: 檢視補圖紀錄
- **WHEN** 檢視一個角色的補圖紀錄
- **THEN** 每個有補圖的部件都有範圍、來源與候選編號，並有一張標出補圖範圍的圖

### Requirement: 通用性驗證
高品質流程 SHALL 以至少一個沒有參與開發與校準的角色驗證；核心程式 MUST NOT 含角色專屬的條件。

#### Scenario: 新角色
- **WHEN** 以高品質模式處理一個先前沒用過的角色
- **THEN** 流程完成，每個部件有純度檢查結果，未通過的如實列出
