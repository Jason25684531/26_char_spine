# Spec Delta

## ADDED Requirements

### Requirement: 採用生成圖前備份人工修補圖
生成圖通過判定、要取代某部件現有的人工修補圖時，系統 SHALL 先備份那張人工修補圖。同一部件多次被取代時，每一次的備份 MUST 都保留，不互相覆蓋。

#### Scenario: 生成圖取代人工修補圖
- **WHEN** 某部件目前是人工修補圖，之後匯入一張通過判定的生成圖
- **THEN** 原本的人工修補圖有一份備份可以取回

#### Scenario: 連續取代三次
- **WHEN** 同一部件依序被三張圖取代
- **THEN** 前兩張都有各自的備份

### Requirement: 沒有輸入圖時不計嘗試次數
登記生成嘗試時，若該部件沒有可交給生成工具的輸入圖，系統 MUST 回報原因且 MUST NOT 計入嘗試次數。

#### Scenario: 部件沒有被遮住
- **WHEN** 對一個沒有輸入圖的部件連續登記三次嘗試
- **THEN** 三次都回報沒有輸入圖，該部件的嘗試次數仍是 0，不被標成需要人工

### Requirement: 單獨指定高品質拆圖時回報錯誤
`c2s prepare` 帶品質模式但沒有指定要替換的部件時，系統 SHALL 以結束碼 2 回報這個組合沒有作用並說明該用的指令，MUST NOT 靜默地以 Standard 執行。

#### Scenario: 只帶品質模式
- **WHEN** 執行 `c2s prepare -w <工作目錄> --quality high`，沒有 `--replace`
- **THEN** 結束碼為 2，訊息說明要用 `c2s run --quality high`，工作目錄沒有被改寫
