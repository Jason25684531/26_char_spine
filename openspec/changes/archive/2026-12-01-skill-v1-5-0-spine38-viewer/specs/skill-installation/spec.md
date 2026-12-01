## ADDED Requirements

### Requirement: 安裝 Skeleton Viewer 與可攜式 Java
安裝腳本 SHALL 提供選項，從官方來源下載 Skeleton Viewer 3.8.99 與可攜式 Java，核對 SHA-256 後放進共用執行環境。安裝 MUST NOT 修改 PATH 或系統環境變數、MUST NOT 需要系統管理員權限、MUST NOT 購買或取得任何授權。Viewer jar 與 Java MUST NOT 包含在發佈包內。

#### Scenario: 全新安裝
- **WHEN** 執行 `install.ps1 -Viewer`
- **THEN** Viewer jar 與可攜式 Java 下載並通過核對，`c2s doctor` 的 Java 與 Skeleton Viewer 兩項為 PASS

#### Scenario: 已有可用的 Java
- **WHEN** 機器上已有可用的 Java
- **THEN** 沿用它，不重複下載

#### Scenario: 使用自己的 jar
- **WHEN** 執行 `install.ps1 -Viewer -ViewerJar <路徑>`
- **THEN** 核對該檔案後複製到共用執行環境，不下載

#### Scenario: 下載失敗或雜湊不符
- **WHEN** 下載失敗或檔案的 SHA-256 不符
- **THEN** 刪除不完整的檔案，以中文說明原因與重試方式，Skill 的其他部分仍安裝完成

#### Scenario: 重新安裝
- **WHEN** 元件已安裝且雜湊正確時再次執行
- **THEN** 不重新下載；雜湊不正確時重新下載

#### Scenario: 記錄第三方元件
- **WHEN** 安裝完成
- **THEN** 授權文件列出 Skeleton Viewer 與 Java 的版本、來源與授權
