# third-party-compliance Specification

## Purpose

確認產品用到的每個第三方元件、模型與素材的授權允許目前的使用與散布方式，不明確時阻擋發布，並保留可稽核的元件清單。

## Requirements

### Requirement: 元件清單與 SBOM
發布 SHALL 附一份由實際建置環境產生的第三方元件清單，含名稱、版本、來源與授權；清單 MUST 與發布包內容一致。

#### Scenario: 清單與內容一致
- **WHEN** 比對 SBOM 與安裝後資料夾中的第三方元件
- **THEN** 兩者一致，沒有未列出的元件

### Requirement: 逐元件授權稽核
每個元件、模型權重與素材 SHALL 分別記錄：程式碼授權、權重授權、素材授權、是否允許商業使用、修改、重新散布、署名要求、原始碼公開或重新連結義務，以及本產品如何符合。現況（v1.5.2 PoC）：沒有做：SBOM 只有名稱、版本、授權三欄，逐元件的權利與義務稽核表尚未建立。

#### Scenario: 稽核表完整
- **WHEN** 檢視授權稽核表
- **THEN** SBOM 中每個元件都有一列，沒有空白的結論

### Requirement: 不散布受限或未確認的元件
PoC 操作版 MUST NOT 含 Spine Editor、Skeleton Viewer、Spine Runtimes 的程式，也 MUST NOT 含授權未確認可散布的模型權重。文件 MUST 寫明本交付是內部概念驗證、沒有取得商業散布授權，以及 Viewer 由使用者自行取得。現況（v1.5.2 PoC）：模型權重的散布權沒有確認；PoC 操作版不含 Viewer、Runtime 與面試素材。

#### Scenario: 不打包受限元件
- **WHEN** 檢查 PoC 操作版
- **THEN** 不含 Spine Editor、Skeleton Viewer 或 Spine Runtimes 的程式

#### Scenario: 定位說明
- **WHEN** 開啟 PoC 操作版的說明文件
- **THEN** 寫明這是內部概念驗證，不宣稱已取得商業散布授權

### Requirement: 素材只在有使用權時散布
面試與其他未確認使用權的角色圖片 MUST NOT 放進 PoC 操作版；有署名或相同方式分享要求的素材 MUST 依其要求標示。現況（v1.5.2 PoC）：素材的散布權沒有確認；PoC 操作版沒有放入面試與其他未確認的角色圖片。

#### Scenario: 示範資產
- **WHEN** 檢查 PoC 操作版 的示範資產
- **THEN** 每一項都有記錄在案的使用權，否則該資料夾是空的並說明原因
