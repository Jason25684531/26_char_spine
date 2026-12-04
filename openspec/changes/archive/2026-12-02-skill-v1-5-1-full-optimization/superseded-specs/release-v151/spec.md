## ADDED Requirements

### Requirement: v1.5.1 Skill 與 APP 同一版核心
發佈 SHALL 包含更新後的 Skill 包 `character-to-spine-v1.5.1.zip`，其核心程式與 Assistant 安裝包內的核心為同一個 commit；SKILL.md、references、scripts、CLI 說明與安裝檢查 MUST 涵蓋速度與幅度參數、批次更新、Viewer 操作、局部補圖與擴大選項、唯讀檢查、安全還原、專案鎖、Provider 支援與已知限制。

#### Scenario: 版本一致
- **WHEN** 比對 Skill 包與安裝包內核心程式的版本與 commit
- **THEN** 兩者相同且版本為 1.5.1

#### Scenario: 文件與指令一致
- **WHEN** 逐一執行 SKILL.md 與 CLI 說明中出現的指令與選項
- **THEN** 每一個都存在

### Requirement: 五個自然語言入口實測
生成新角色並顯示、同時調整多個動畫參數後同步、只修正指定部件、自主檢查美術問題並修正、還原或匯出角色成果，SHALL 各以獨立的 Claude Code 與 Codex 工作階段對安裝後的 Skill 實測；環境不可用時該項記為 BLOCKED 並說明原因。

#### Scenario: 只修正指定部件
- **WHEN** 在獨立工作階段以自然語言要求只修正一個部件
- **THEN** 其他部件的檔案雜湊不變

#### Scenario: Agent 不可用
- **WHEN** 某個 Agent 在本機無法執行
- **THEN** 該 Agent 的五項記為 BLOCKED，不記為通過

### Requirement: 所有驗收對同一個最終版本
完整回歸、一致性、算圖比對、Viewer 播放、熱更新、自然語言操作、UI 實測與 Clean Install MUST 針對同一個交付 commit 與由它建置的安裝包執行；不同 commit 的結果 MUST NOT 拼接成通過。交付前若再修改會影響執行的內容，MUST 重新打包並重跑受影響的驗收。長時間測試 SHALL 可續跑並記錄 commit、清單、已完成與剩餘項目。

#### Scenario: Gate 的 commit
- **WHEN** 檢視 `gates.json`
- **THEN** 每個必要 Gate 的證據所記錄的 commit 與交付 commit 相同，安裝包的雜湊與交付的檔案相同

#### Scenario: 完整回歸
- **WHEN** 檢視回歸結果
- **THEN** 全部測試檔在交付 commit 上執行過一輪，失敗數為 0

### Requirement: 安裝包與授權
發佈 SHALL 重新建置 `Character-to-Spine-Assistant-v1.5.1-Setup.exe` 與可攜版；安裝包 MUST 附上 Qt／PySide6、Python 與其他第三方元件的授權文件全文，MUST NOT 內含 Viewer、Java、模型權重、金鑰或帳戶資料。v1.5.0 與舊的 v1.5.1 RC 安裝包 MUST 保留。

#### Scenario: 授權文件
- **WHEN** 檢視安裝後的資料夾
- **THEN** 其中有 LGPLv3 全文與各第三方元件的授權檔

#### Scenario: Clean Install
- **WHEN** 以最終的 Setup.exe 在沒有原始碼的位置安裝，並以最終的 Skill 包在乾淨的位置安裝
- **THEN** 兩者都完成首次啟動與核心流程，解除安裝不刪使用者專案

### Requirement: 文件
發佈 SHALL 包含繁體中文的三份 PDF：`Character-to-Spine-v1.5.1-Architecture.pdf`（依最終程式撰寫，含效能前後圖表與快取流程圖）、`Character-to-Spine-v1.5.1-User-Guide.pdf`（實際 APP 截圖）、`Character-to-Spine-v1.5.1-Visual-Report.pdf`（七個角色的原圖、前後比較、局部放大、關鍵影格與結論）；以及 `PERFORMANCE_REPORT.md`、`PERFORMANCE_BASELINE.json`、`PERFORMANCE_FINAL.json`、`repair_history.json`。PDF MUST 實際輸出並檢查排版。

#### Scenario: PDF 排版檢查
- **WHEN** 逐頁檢視三份 PDF
- **THEN** 沒有缺字、方框字、被裁切的表格或圖片

### Requirement: 每個角色的完整成果資料夾
七個重點角色 SHALL 各有一個成果資料夾，內含原圖、修復後合成圖、分層 PNG、`parts.json`、`rig.json`、`animations.json`、Spine 3.8.99 的 `character.json`、`character.atlas`、全部貼圖頁、品質驗收報告、修復前後對照圖、官方 Viewer 播放證據、每段動畫的完整循環 GIF 或 MP4、關鍵影格與 Contact Sheet；圖片與影片 MUST 來自實際修復後的資料。04～06 保留完整回歸驗收結果。

#### Scenario: 資料夾內容
- **WHEN** 檢查任一重點角色的成果資料夾
- **THEN** 上列每一項都存在，動畫檔的數量等於該角色的動畫數

### Requirement: 最終交付包與 Release Gate
交付 SHALL 依約定的結構（APP、Skills、Documentation、Characters、Acceptance、Source、README、CHANGELOG、LICENSES、SHA256SUMS）組成 `Character-to-Spine-v1.5.1/` 並打包為 `Character-to-Spine-v1.5.1-Full-Release.zip`；並附 `gates.json`、`RELEASE_GATE.md`、`qa_matrix.json`、`ACCEPTANCE_REPORT.md`。必要 Gate 包含 OpenSpec 嚴格驗證與 verify、Ponytail Review、deslop、獨立程式與美術審查、完整回歸、一致性、Viewer 播放、Clean Install。任何必要 Gate 未通過時，版本 MUST 維持 Release Candidate 且檔名標示 RC；狀態只能是有真實證據的 PASS、FAIL、BLOCKED 或 NOT_TESTED。Spine Editor 原生 .spine 驗收在沒有授權時維持 BLOCKED。

#### Scenario: 全部必要 Gate 通過
- **WHEN** 每個必要 Gate 都是 PASS
- **THEN** 交付包以正式版名稱產生，`SHA256SUMS.txt` 涵蓋包內所有檔案

#### Scenario: 有必要 Gate 未通過
- **WHEN** 任何一個必要 Gate 不是 PASS
- **THEN** 交付包與報告都標示 RC，並列出未通過的項目與原因
