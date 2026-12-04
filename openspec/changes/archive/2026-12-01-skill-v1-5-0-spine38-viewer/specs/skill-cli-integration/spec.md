## ADDED Requirements

### Requirement: Viewer 指令
CLI SHALL 提供 `c2s viewer open`、`c2s viewer sync`、`c2s viewer validate`、`c2s viewer close`，以及 `c2s run` 的 `--viewer` 選項；每個指令 MUST 以 JSON 輸出結果，並沿用既有的工作目錄與結束碼規則。既有子指令與參數的行為 MUST 維持不變（輸出規格改為 3.8.99 除外）。

#### Scenario: 一次跑完並顯示
- **WHEN** 執行 `c2s run hero.png --resume --viewer`
- **THEN** 流程完成後官方 Viewer 顯示該角色，輸出的 JSON 含有 Viewer 步驟的狀態

#### Scenario: 驗證 Viewer 輸出
- **WHEN** 執行 `c2s viewer validate`
- **THEN** 回報 JSON 是否為 3.8 格式並可被官方 runtime 解析、Atlas 的 region 是否與附件對應、貼圖頁是否存在且可解碼，各項有 PASS／FAIL／BLOCKED 狀態

#### Scenario: 沒有 Viewer 時的 run
- **WHEN** 執行 `c2s run … --viewer` 但找不到 Java 或 Viewer
- **THEN** 其餘流程照常完成，Viewer 步驟為 BLOCKED 並附安裝方式

#### Scenario: 不指定工作目錄
- **WHEN** 在 `c2s run` 之後直接執行 `c2s viewer sync`
- **THEN** 使用上一次的工作目錄

### Requirement: doctor 檢查 Java 與 Skeleton Viewer
`c2s doctor` SHALL 增加 Java 與 Skeleton Viewer 3.8.99 兩項檢查，回報路徑、版本與 SHA-256 核對結果；缺少時狀態為 BLOCKED 並附中文的安裝指令。

#### Scenario: 已安裝
- **WHEN** 可攜式 Java 與 Viewer jar 都在共用執行環境內
- **THEN** 兩項為 PASS

#### Scenario: jar 被改過
- **WHEN** Viewer jar 的 SHA-256 與釘選值不同
- **THEN** 該項為 FAIL 並建議重新安裝
