# Spec Delta

## ADDED Requirements

### Requirement: 輸入沒變時不重建網格
Mesh 開啟時，若網格設定、圖層、骨架與動畫都與上次建立網格時相同，匯出 SHALL 沿用既有網格，MUST NOT 重新三角化，也 MUST NOT 重寫內容相同的檔案。任何一項輸入改變時 MUST 重建。

#### Scenario: 同樣的輸入再匯出一次
- **WHEN** Mesh 開啟的專案在輸入不變下連續匯出兩次
- **THEN** 第二次沒有重新建立網格，骨架檔沒有被重寫

#### Scenario: 圖層改變
- **WHEN** 某個使用網格的部件圖層內容改變後匯出
- **THEN** 網格重新建立
