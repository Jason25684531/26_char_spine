# Proposal：Character-to-Spine v1.5.0 — Spine 3.8.99 輸出、官方 Skeleton Viewer 即時預覽、自主驗收

## Why

v1.4.1 的正式輸出是 Spine 4.3 JSON，但實際使用環境是 Spine 3.8.99，而且只有試用版 Editor，成品至今無法在官方工具內播放驗收（`spine_native` 一直是 BLOCKED，預覽只有 Python 模擬 GIF）。官方 Skeleton Viewer 3.8.99 不需要授權就能載入 JSON＋Atlas 並即時重新載入，因此把輸出規格改為 3.8.99 並接上 Viewer，是讓「一張圖＋一句話 → 在官方工具裡看到會動的角色」成立的最短路徑。

本輪使用者只負責最後驗收成果；計畫、實作、測試、修正、目視驗收與打包全部由 Agent 自主完成，不逐步請使用者確認。

## 調查結果（提案依據，2026-11-30 實測）

| 項目 | 實際情況 |
|---|---|
| 基準 | 分支 `feat/v1-3-1-ownership`，commit `8e0f33e`（v1.4.1），工作區乾淨 |
| 角色與動畫 | `output/v1.4.1/acceptance/` 共 **10 個工作目錄、24 段動畫**。交付的 7 個目標角色是 **18 段**（人、人物 拷贝、转场2、预中奖 各 3 段；01～03 各 2 段）；04～06 另有 6 段。報告的「18」指 7 個目標角色；「17」的出處在基準工項中追查並寫入基準文件 |
| 現有 JSON 用到的功能 | 只有 bones、slots、region attachment、rotate／translate／scale 三種 timeline；曲線是 4.x 的「每個 channel 一條絕對座標 bezier」。沒有 slot timeline、draw order timeline、mesh、IK |
| 3.8 的關鍵差異 | (1) rotate 鍵名是 `angle` 不是 `value`；(2) 曲線是 `curve/c2/c3/c4` 四個 0～1 的正規化數字，**translate 與 scale 的 x、y 共用同一條曲線**；(3) runtime 以 10 段折線近似 bezier；(4) rotate 內插走最短路徑（差值折回 ±180°） |
| 不能只換鍵名的證據 | 每個角色有 12～118 個 translate／scale 區段的 x 與 y 曲線不同，3.8 的單一曲線無法表示。相鄰 rotate 關鍵格差值超過 180° 的區段：0 個。時間控制點都在 1/3、2/3 |
| 官方 Viewer | `C:\Software\spine\skeletonViewer-3.8.99\skeletonViewer-3.8.99.jar`（SHA-256 `754b7d39…cddeea`）。位元碼確認：接受命令列參數作為要開的檔案、每 0.25 秒檢查 **JSON 與 Atlas 兩者**的修改時間、重新載入後顯示 `Reloaded.`；jar 內含官方 3.8 runtime（`SkeletonJson` 等 668 個 class） |
| Java | `java` 不在 PATH；有 `C:\Program Files\Eclipse Adoptium\jdk-17.0.21…`（`run.bat` 用它） |
| 路徑風險 | 三個角色資料夾是簡體中文（`转场2` 等），本機 ANSI 字碼頁 cp950 無法表示這些字，Java 17 的命令列參數會變成 `?` |

## What Changes

### R1｜Spine 3.8.99 格式遷移

- **BREAKING**：`c2s export` 預設且唯一的正式輸出改為 Spine 3.8.99 JSON。`--spine-version` 只接受 3.8.x，傳入 4.x 會以明確訊息拒絕。4.3 輸出不再維護，只以 v1.4.1 基準保留。
- 匯出器依 3.8 runtime 的讀取規則轉換：`skeleton.spine`、rotate 的 `angle`、正規化曲線。單一 channel 與 x／y 曲線成比例的區段做精確換算；無法用一條曲線表示的區段在匯出時細分（插入中間關鍵格、每段仍是 bezier），直到與原曲線的誤差低於凍結門檻。**不把曲線改成線性，不改 `rig.json`、`animations.json` 與任何圖片。**
- 內建預覽與動畫壓力量測改用 3.8 的取樣規則（10 段折線、最短路徑旋轉），與官方 runtime 交叉核對。
- 新增基準工具：記錄 v1.4.1 commit、全部素材的 SHA-256 清單、角色×動畫矩陣；結束時重新核對，確認基準沒被動過。
- 新增官方 runtime 取樣器：用 Viewer jar 內的官方 3.8 runtime 讀取輸出的 JSON，逐格輸出每根骨頭的世界座標、旋轉、縮放，與 v1.4.1 基準逐格比對（關鍵格與中間格）。

### R2｜官方 Skeleton Viewer 3.8.99 即時預覽

- 新增 Atlas 打包：沿用現有分層 PNG，產生 `spine/character.atlas` 與 `spine/character.png`（必要時多頁）。不旋轉、不裁邊、有外擴邊與間距；`spine/images/` 的原始 PNG 逐位元不變。
- 新增 Viewer Bridge：偵測 Java 與 Viewer、開啟 Viewer 並直接載入角色、同一角色不重複開視窗、staging → 驗證 → 發佈 → 失敗自動回復上一版、明確回報成功或失敗。
- 新增指令：`c2s viewer open|sync|validate|close`、`c2s run … --viewer`；`c2s doctor` 增加 Java 與 Viewer 檢查。原有指令與使用習慣不變。
- 安裝：`install.ps1 -Viewer` 從官方來源下載 Viewer jar 與可攜式 Java（Temurin JRE），核對 SHA-256，放在共用執行環境內；不改 PATH、不需要系統管理員。**Viewer jar 與 JRE 不放進發佈包**（安裝時下載）。
- 熱更新實測（獨立副本，Viewer 不重啟）：動畫幅度、動畫速度、單一部件 PNG、Atlas 更新、還原、連續 10 次以上同步。需要重開 Viewer 才生效的情況一律標記為 fallback，不稱為 Hot Reload。

### R3｜Claude Code／Codex 整合與自主驗收

- 更新 `SKILL.md`、`references/`、`scripts/`：四類自然語言操作（生成並顯示、改動畫幅度並同步、只修一個部件並同步、自行檢查並修正）對應到同一組 `c2s` 指令；Claude Code 與 Codex 共用同一個核心。
- 四層驗收（Technical／Animation／Visual／Integration），對全部 10 個角色、24 段動畫執行，狀態只用 PASS／FAIL／BLOCKED／NOT_TESTED，每個 PASS 都要有實際證據檔。
- 目視驗收由有視覺能力的獨立 Subagent 審查真實畫面（官方 Viewer 截圖序列＋3.8 runtime 逐格算圖），不是只讀報告。
- 新舊一致性：每個問題歸類為「v1.4.1 既有／本次遷移新增／本次已修正／尚未解決」。必要門檻是 **Zero New Regression**。

### Release

- 沿用現有 `build_skill.py`、`package_deliverables.py`、`release_gate.py`，產生 `Character-to-Spine-v1.5.0.zip`，附 `LICENSES.md` 與 `SHA256SUMS.txt`。
- 打包後在全新資料夾做 Clean Install Test（解壓、安裝、doctor、一個全新生成案例、一個既有資產遷移案例、Viewer 自動開啟、動畫與 PNG 更新、最終回歸、ZIP 內容與測試版本一致）。
- 必要門檻全部 PASS 才標為 v1.5.0 正式版，否則標為 v1.5.0 Release Candidate。

### 自主驗收（本輪由 Agent 完成，寫入本提案）

- 每個階段的通過條件見 `specs/` 與 `tasks.md` 的 Gate 工項；Agent 自行確認通過後直接進入下一階段，失敗就定位原因、修正、重跑。
- 目視驗收使用本機官方 Viewer（`C:\Software\spine\skeletonViewer-3.8.99\`，使用者提供；也可用 `run.bat` 手動啟動）。Agent 以程式啟動 Viewer、擷取真實視窗畫面作為證據。
- 門檻數值在量測前凍結（見 design.md D3），不得為了通過而放寬、刪測試或隱藏失敗。
- 只有授權、外部權限、不可逆操作、或無法自行排除的環境限制才會中斷找使用者。
- 開發在新分支 `feat/v1-5-0-spine38-viewer`（自 `8e0f33e` 分出）；只做本機 commit，**不 push、不合併主分支**。

### 不做

大型 GUI、EXE、Mesh、IK、新的動畫系統；重新生圖、拆圖、補圖（除非實測證明露出區域真的改變，且留下證據）；購買 Spine 授權；上傳角色素材到雲端；為了修 v1.4.1 既有美術問題而改動角色或動畫設計。

## Capabilities

### New Capabilities

- `spine38-runtime-parity`：不可變基準、官方 3.8 runtime 逐格取樣、新舊逐格比對與凍結門檻、問題歸類與 Zero New Regression。
- `viewer-atlas`：由分層 PNG 產生 Viewer 用的 Atlas 與貼圖頁。
- `skeleton-viewer-bridge`：Java／Viewer 偵測、開啟、行程管理、staging／驗證／發佈／回復、熱更新的如實回報。
- `layered-qa-acceptance`：四層驗收、四種狀態、全角色全動畫、獨立目視審查、正式版與候選版的判定。

### Modified Capabilities

- `spine-exporter`：輸出規格由 4.3 改為 3.8.99；新增曲線轉換與 3.8 取樣規則的要求。
- `skill-cli-integration`：新增 `viewer` 指令、`run --viewer`、doctor 的 Java／Viewer 檢查。
- `skill-installation`：新增 Viewer 與可攜式 Java 的安裝、核對、重新安裝。
- `codex-skill-experience`：四類自然語言操作含 Viewer 同步。
- `delivery-package`：v1.5.0 發佈包內容、第三方元件不重新散布、Clean Install Test。

## Impact

- **程式**：`spine_exporter.py`（3.8 轉換）、`preview.py` 與 `validator.py`（3.8 取樣、鍵名檢查、Viewer 相關檢查）、`cli.py`、`doctor.py`、`pipeline.py`（`--viewer`）、`report.py`；新增 `atlas.py`、`viewer_bridge.py`；`skills/character-to-spine/`（SKILL.md、references、install.ps1）；`scripts/release/`（基準、比對、Viewer 證據、打包、gate）。新增一個小型 Java 取樣器原始碼（編譯後的 class 隨 Skill 發佈，內容全是本專案程式）。
- **測試**：依賴 4.x 鍵名與曲線格式的既有測試（例如 `test_curve_values_are_absolute_bezier`、`test_export_validate.py`、`test_spine_bridge.py`）改為驗證 3.8 行為；不刪除任何測試所保護的行為。
- **相依**：不新增 Python 套件（Atlas 用 Pillow，視窗擷取用 ctypes＋Pillow）。執行期新增選用元件：Java 8 以上、Skeleton Viewer 3.8.99。
- **資產**：`output/v1.4.1/` 全部唯讀；新輸出寫到 `output/v1.5.0/`。分層 PNG、遮罩、`rig.json`、`animations.json`、`parts.json` 逐位元沿用。
- **文件**：README、CHANGELOG、`docs/DECISIONS.md`（新決策）、`docs/KNOWN_ISSUES.md`、`docs/acceptance/v1.5.0/`。
- **授權**：Viewer jar 與 Spine Runtimes 屬 Esoteric Software，不重新散布；取樣器只在本機呼叫使用者自己取得的 jar。Spine Editor 的 `.spine` 匯入、儲存、編輯驗收維持 BLOCKED（沒有完整版授權），不列為正式版必要門檻。
