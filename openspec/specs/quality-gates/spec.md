# quality-gates Specification

## Purpose

規範四層驗收（程式數值、AI 目視、動畫壓力、交付）如何共同決定狀態，使數值達標但肉眼有問題的結果不會被標成通過。

## Requirements

### Requirement: 目視判定約束狀態
每個生成式補圖部件 SHALL 有一筆目視判定（通過、不通過或不確定）與判定者。整體驗證中，任何一個部件沒有判定時該項 MUST 為 NOT_TESTED，有不確定時 MUST 為 BLOCKED，有不通過時 MUST 為 FAIL；只有全部通過才是 PASS。

#### Scenario: 數值通過但還沒看圖
- **WHEN** 一個部件的生成圖通過數值門檻，尚未有目視判定
- **THEN** 目視檢查項為 NOT_TESTED，整體狀態不是 PASS

#### Scenario: 看不出來
- **WHEN** 判定者無法確定是否有瑕疵
- **THEN** 該項為 BLOCKED，回報列為待確認

### Requirement: 目視不通過會撤回補圖
目視判定為不通過時，系統 SHALL 撤回該部件的補圖（回到上一個成果或草稿）、把該次嘗試記為未通過並計入次數，原因採用判定者的說明。

#### Scenario: 圖層上看得到琴弦
- **WHEN** 判定者對身體補圖給出不通過，說明是殘留琴弦
- **THEN** 身體圖層回到補圖前的內容，該次嘗試為未通過，剩餘次數少一次

### Requirement: 目視檢查用圖
系統 SHALL 為每個生成式補圖部件輸出放大的檢查圖，包含原圖、補好的圖層（透明背景可辨識）與移開遮擋物後的樣子。

#### Scenario: 產生檢查圖
- **WHEN** 一個部件的生成圖被採用
- **THEN** 工作目錄內有該部件的檢查圖，三個畫面都在

### Requirement: 動畫壓力量測
驗證 SHALL 以正常動作幅度量測並報告：循環接縫的不連續量、腳低於地面的最大量、被縮小的動作幅度下限。任何一項超過門檻時動畫品質 MUST NOT 為 PASS。

#### Scenario: 腳沉進地面
- **WHEN** 動畫中腳低於初始位置超過門檻
- **THEN** 動畫品質不是 PASS，報告列出動畫與時間

### Requirement: 交付關卡彙整
專案 SHALL 提供一個可重跑的彙整，逐項列出交付關卡的狀態（PASS、FAIL、BLOCKED、NOT_TESTED）與證據位置；有任何必要關卡不是 PASS 時 MUST 標示為候選版本。

#### Scenario: 有關卡未執行
- **WHEN** 一條指令驗收尚未執行
- **THEN** 彙整顯示該項 NOT_TESTED，整體為候選版本
