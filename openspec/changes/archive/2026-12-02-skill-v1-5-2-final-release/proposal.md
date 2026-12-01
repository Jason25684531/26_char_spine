# Proposal

## Why

v1.5.1 停在 Human Acceptance RC（受測 commit `2682822`）：七個重點角色沒有通過獨立美術驗收，Release Gate 9 項 FAIL，OpenSpec verify 17 項 CRITICAL，Skill 會把「調參數」做成整個重新生成。另外產品要對外發布還缺三件事：Spine Mesh、核心程式保護與軟體授權、安全與第三方授權審查。v1.5.2 是最後一輪，把這些收完，並把交付分成開發者版與一般使用者版。

## What Changes

本提案只記錄 v1.5.2 新增的要求。v1.5.1 兩個 change（FO、Final Consolidation，以下稱 FC）的未完成工項留在原處，由本提案的工項以編號指向，不重複計數。

- **Mesh**：部件可輸出 Spine 3.8.99 的 mesh attachment（頂點、UV、三角形、骨架權重）；全角色目標三角面數 100～10,000；自適應與均勻兩種；預設關閉，關閉時輸出與現在逐位元相同。
- **區域級混合重建**：High Quality 改成以區域為單位，從多個候選各取通過檢查的區域，保留已經正確的原圖像素；不再整個部件二選一。修 `hq.py:312` 當機。
- **Skill 操作路由**：既有角色的參數、Mesh、局部補圖、檢查、還原、匯出各有固定指令，Skill 不得用完整生成代替。**BREAKING**：Skill 不再內含核心原始碼，改為呼叫已安裝的 CLI，因此使用 Skill 前必須先安裝 APP（或可攜版）。
- **快取**：補圖快取保留多個參數版本（1.2→1.4→1.2 第三次直接命中）；解析快取命中時不再逐層解碼全部圖層。
- **核心程式保護**：專有核心以原生編譯模組發布；使用者發布包不含核心的 `.py`、可還原的 bytecode、含原始碼的 wheel、測試、`.git`、私鑰。
- **軟體授權**：離線簽章授權檔，APP 與 CLI 共用同一套驗證；私鑰不進產品與版控。**BREAKING**：沒有有效授權檔時，會產生新內容的功能停用（開啟、檢視、匯出自己既有的專案不受影響）。
- **安全審查**：威脅模型、本機靜態與依賴掃描、輸入邊界（路徑越界、連結、異常 JSON、超大圖片、外部 PNG、壓縮檔）的修正與回歸測試；Critical／High 未解決不得正式發布。
- **第三方授權**：SBOM、逐元件授權稽核（特別是 Spine Runtimes／Editor 授權對「自動產生骨架、動畫、Mesh」的限制）、EULA 與隱私說明草稿。
- **兩種交付**：Developer Master（含原始碼與全部證據，不對外）與 PoC 操作版（APP、CLI、Skill、使用者文件，不含原始碼、面試素材、內部報告），都不壓縮。
- **文件**：四份 PDF；v1.5.1 RC 文件審查報告逐項對照。

### 對原始需求所做的修改（需要確認）

1. **Mesh 10,000 面是全角色上限，不保證每個角色都到得了**。實際面數由輪廓與單一 attachment 的頂點上限決定；到不了時顯示實際值與原因，不用無效三角形湊數。
2. **Mesh 用自家演算法與既有相依（OpenCV 的 Delaunay）**，不新增三角化套件。
3. **授權簽章採 Ed25519，需要新增一個相依套件 `cryptography`**（Apache-2.0／BSD）。
4. **沒有授權檔時的行為**暫定為上面的 BREAKING 一項，並提供「內部測試」授權類型；正式商業條款由權利人決定，不寫進產品。
5. **核心保護先做原型再定方案**（Cython 編譯核心模組＋既有 PyInstaller 為首選，Nuitka 為備案），以「發布包內容稽核通過且整輪回歸通過」為準。編譯需要 C 編譯器，機器上沒有時需要安裝（免費的 MSVC Build Tools），這一步會先確認。
6. **Spine 授權是發布阻擋項**：我無法自行認定產品符合 Spine Runtimes／Editor 授權；本輪做事實稽核與問題清單，結論由權利人或 Esoteric Software 確認。確認前 PoC 操作版 標示為「待授權確認」，不標正式發布。
7. **美術通過不是工程能保證的**。上一輪證明本機候選補不出外露部件。本輪先在一個吉他角色上驗證區域級混合，設停損；仍不通過的部件走候選 PNG 匯入（人工或經授權的 ImageGen），並如實標示。
8. **PoC 操作版 的 `Samples/` 可能是空的**：面試四張不放；01～06 的素材授權確認前也不放。
9. **GitHub 上的原始碼曝露只記錄、不處理**：遠端分支已有核心原始碼，編譯不會讓它消失；不動遠端。
10. **使用者層級的舊 Skill 不自動更新**：提供有備份與還原的更新指令，由使用者執行或授權後執行。
11. **新角色通用性維持 BLOCKED**，直到提供未用過且有使用權的圖片。
12. **程式碼簽章**：沒有憑證，安裝包標示未簽章。
13. **順序**：先合併 main 與建分支 → 區域級混合與既有錯誤 → Mesh → 安全與授權 → 編譯核心 → 定版 → 驗收 → 文件與交付。效能正式量測排在其他高負載工作之外的時段。

不做：Spine 4.x、IK、表情、常駐模型服務、雲端授權伺服器、遙測、硬體綁定、任何干擾作業系統或安全軟體的保護手法、push 或修改遠端。

### 2026-12-01 17:50 修訂：定位改為 PoC 最終交付版

本輪不是商業上市版本，下列以這一節為準：

- **Mesh 上限改為全角色 100～10,000 三角面**，快速預設 100、500、2,000、5,000、10,000。
- **軟體授權系統 DEFERRED**：不做 Ed25519 授權、簽發工具、功能鎖定、EULA。PoC 的 APP 與 Skill 不需要授權檔就能使用。`software-license` 能力從本提案移除。
- **Spine 授權談判 DEFERRED**：不重新散布 Viewer 與 Runtime，Viewer 由使用者自行取得；文件寫明這是內部概念驗證，沒有取得商業散布授權。原生 `.spine` 維持 BLOCKED，不列為必要 Gate。
- **資安只做基本檢查**：秘密與路徑外洩、相依漏洞、路徑越界與異常輸入、資料損毀、未授權上傳、打包內容、安裝與解除安裝；產出一份簡潔的 `SECURITY_CHECK.md`。
- **核心保護做基本版**：Cython＋既有 PyInstaller；在合理預算內做不到時，只提供開發者內部建置並標示限制。
- **交付**：`Character-to-Spine-v1.5.2-Developer-Master/` 與 `Character-to-Spine-v1.5.2-PoC/`；只做三份 PDF（Architecture、User-Guide、Visual-Report），資安與第三方授權用 Markdown。
- **發布狀態**：PoC Completed 或 PoC RC。
- **美術 Gate 分兩個**：No Regression（不比重建前差）與 Layer Quality（獨立部件通過目視）。前者通過不代表後者通過。
- **已取得的授權**：安裝 Cython、免費 MSVC Build Tools、本機安全掃描工具；備份後更新使用者層級的舊版 Skill。

### 2026-12-01 21:10 修訂：最終修補、重新定版與面試交付

第一次交付（release commit 0822c3c，PoC RC）之後，使用者要求在同一個 change 內做最後一輪：

- **美術**：修正像素歸屬（被頭部包住的五官不得判給後髮）、把「预中奖」為繞過早期錯判而多拆的 `face_features` 併回頭部、人工修補過的部件在重建時不得被原圖蓋回（修復保護）、人工修補的狀態與來源紀錄不得遺失。面試四張圖優先。
- **Skill 與輸出**：Skill 只從可信的位置找 `c2s.exe`；防誤重生不只看骨架檔；盤點工作目錄每個產出的讀寫依賴，日常操作不重寫沒變的檔、不預設產出除錯圖。不搬動既有資料夾。
- **重新定版**：上述修正納入新的 release commit，重新建置、整輪回歸、角色重做與重審。不再使用 0822c3c 的安裝檔。
- **交付**：新增面試簡報（PPTX 與 PDF，內容一致）與 `Interview-Final/` 面試成果資料夾；三份 PDF 依最終成果更新；README 更新。面試四張的原始圖片只放 Developer Master 與 Interview-Final，不放 PoC 操作版。
- **收尾**：verify、程式審查、清理死碼與不用的測試資料後，三個 change 先同步主規格再封存，`v1.5.2` 合併回本機 `main`（使用者本輪明確要求；仍不 push）。
- 視覺審查範圍經使用者同意擴大到 `Ref_pic/面試作業`、`output/v1.5.2`、`output/work` 底下七個角色的圖片（紀錄在 consent_visual_review.md）。

## Capabilities

### New Capabilities
- `mesh-attachment`: 部件的網格產生、面數控制、骨架權重、Spine 3.8.99 mesh 匯出與驗收。
- `regional-reconstruction`: 以區域為單位混合多個候選的部件重建與原圖像素保護。
- `skill-operation-routing`: 既有角色各種操作對應的固定指令與「不得未經同意完整重生」。
- `cache-reuse`: 補圖多版本快取與解析快取的按需載入。
- `core-protection`: 專有核心的編譯發布與發布包內容限制。
- `security-audit`: 威脅模型、輸入邊界防護、掃描與缺陷追蹤。
- `third-party-compliance`: SBOM、第三方授權稽核與發布阻擋規則。
- `release-channels`: Developer Master 與 PoC 操作版的內容、一致性與標示。

### Modified Capabilities
- `desktop-assistant`: 新增「進階網格設定」的要求。

## Impact

- 核心：新增 `mesh.py`、`license.py`；修改 `hq.py`、`spine_exporter.py`、`rig_builder.py`、`exposure.py`、`quality.py`、`validator.py`、`incremental.py`、`seethrough.py`、`cli.py`、`pipeline.py`、`gen_repair.py`。
- Assistant：`app.py`、`service.py`。Skill：`skills/character-to-spine/**`（移除 `core/` wheel，改呼叫安裝後的 CLI）。
- 建置：`scripts/release/build_assistant.py`、`build_skill.py`、`packaging/`，新增編譯步驟、發布包稽核腳本、兩種交付的組裝。
- 相依：新增 `cryptography`（執行期）、`Cython`（建置期）；需要 C 編譯器（建置期）。
- 格式：`rig.json` 的 attachment 新增選用的 mesh 欄位；`parts.json` 新增選用的 `mesh` 設定。沒有這些欄位的舊專案行為不變。
- Git：先把 `feat/v1-5-1-final-consolidation` fast-forward 到本機 `main`（已獲授權，已確認可 fast-forward），再開 `v1.5.2` 分支。不 push、不 amend、不 rebase、不再合併 main。
- 風險：Spine 授權結論不在我們手上；編譯核心可能影響 PyInstaller 收集與動態匯入；美術仍可能不通過。三者都有對應的停損與標示規則（design.md）。
