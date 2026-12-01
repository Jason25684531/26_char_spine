# Tasks

證據放在 `docs/acceptance/v1.5.1_final/`。「→ FO x.y」表示完成時一併關閉 `skill-v1-5-1-full-optimization` 的該工項。工作線代號與檔案負責人見 design.md D2。工項有執行不代表品質 Gate 通過：部件品質、動畫品質、產品功能與人工美術驗收分開記錄，FAIL／BLOCKED／NOT_TESTED 照實保留。

## 1. 起點與基準（主執行緒）

- [x] 1.1 確認 `git status` 乾淨、HEAD 為 `63d2362`、`0f890a5` 是其祖先；從它開整合分支 `feat/v1-5-1-final-consolidation`（`git merge-base --is-ancestor 0f890a5 HEAD` 回 0；`main` 的雜湊不變；`viewer_evidence.py` 沒有未提交修改，已在 `18cdfe0`）
- [x] 1.2 備份 `openspec/` 到 `<專案上層>\restore_backup\openspec_20261201\` 並產生雜湊清單（以清單比對備份與原始內容，全部相同）
- [x] 1.3 在 `63d2362` 的獨立 worktree 跑整輪回歸作為基準，`PYTHONPATH` 指向該 worktree 的 `src`（結果檔名含 commit；失敗項逐一列出）→ FO 10.3 的「對 63d2362 跑整輪回歸」

## 2. 規格進版控與核對（S 線）

- [x] 2.1 `.gitignore` 的 `openspec/*` 改為只排除圖片、影片與壓縮檔；以 `git add --dry-run openspec` 檢查清單後加入並 commit（追蹤的檔案只有 `.md` 與 `.yaml`；以金鑰樣式掃描無命中）
- [x] 2.2 依實際程式補齊 29 份主規格的用途段落（`openspec validate --all --strict` 沒有用途佔位警告）
- [x] 2.3 處理 strict 驗證剩下的非用途問題，或逐項記錄不處理的原因（`openspec validate --all --strict` 結果附在 `openspec_reconcile.md`）
- [x] 2.4 核對 FO 第 9 節 19 個承接項與目前 34 個未完成項：每項標明由本提案哪個工項處理、仍在 FO、或延後；兩個封存的 change 維持封存與原有警告（`openspec_reconcile.md` 的列數等於 34，沒有一項同時出現在兩處計數）
- [x] 2.5 確認兩處規格一致：3.8.99 是唯一輸出格式；手動批次套用為預設、自動同步才有 1.5 秒。只檢查主規格與現行操作文件（SKILL.md、references、README、`--help`），封存的歷史紀錄保留原文（現行文件中搜尋 `--spine-version`、`--format` 無命中；與 `test_sliders_only_change_pending_until_apply_runs_one_job` 相符）
- [x] 2.6 FO 的 design.md 依實測改寫 Open Questions 與「依實測」段落 → FO 1.4（`openspec validate skill-v1-5-1-full-optimization --strict` 通過）

## 3. Viewer 前景與工作階段（V 線；審查第 2、4 項）

- [x] 3.1 寫出會失敗的測試：背景啟動走使用者桌面或呼叫改變前景的系統功能、隔離桌面的 Viewer 被回報為已開啟、擷取中斷後行程還在（三個測試在修正前失敗，輸出留存）
- [x] 3.2 刪除 `_send_to_back` 與其等待；背景模式與自動化一律由參數指定隔離桌面；不在使用者桌面做重複啟動的原型（`src` 中搜尋 `SetForegroundWindow`、`AttachThreadInput` 無命中；背景啟動耗時不含固定等待）
- [x] 3.3 工作階段加 `managed`；沿用與狀態以「本程式啟動、在使用者桌面、看得到視窗」判斷；找不到視窗或行程已結束時回非通過狀態（3.1 的第二個測試通過；新增行程 ID 被重用與找不到視窗兩個測試）
- [x] 3.4 擷取腳本以 Job Object 啟動 Viewer，群組只含本程式啟動的行程；關閉只對 `managed` 且身分相符的行程（3.1 的第三個測試通過；新增「使用者自己開的 Viewer 不被關」測試）
- [x] 3.5 `viewer_evidence.py` 改用新介面；Viewer 文件的修改需求交給 R 線（腳本在隔離桌面跑完一個角色）→ FO 6.5 的擷取腳本部分

## 4. 純度 Gate 與發布阻擋（G 線；審查第 3、1 項）

- [x] 4.1 以測試自己定義的 Ground Truth 合成案例寫測試（修正前失敗）：歸屬圖把琴弦錯判給手臂、與手臂相連的琴弦、重新配色的污染、吉他殘留手指、後髮殘留臉、裙子殘留腿、補圖侵入別的部件；不得誤判：正常遮擋重疊、合法後方補圖、乾淨圖層（十個測試，前七個修正前失敗）
- [x] 4.2 `quality.check` 依 design D5 以多來源判定，新增 `foreign`、`overfill`、`review` 三種缺陷，含 `from`、判定依據與位置外框；`overfill` 依品質模式的目標輪廓（4.1 全過；`c2s check` 仍不寫任何檔，既有唯讀測試通過）
- [ ] 4.3 以兩組吉他角色的已知缺陷與 04～06 的乾淨部件校準門檻（`art/purity_calibration.md` 列出每個樣本的量測值與選定門檻；已知缺陷全數命中、乾淨部件零誤報，或逐筆說明）
- [x] 4.4 `expose_part` 與發布路徑：`uncovered`、`foreign`、`overfill`、`review` 存在時回 FAIL／BLOCKED、不換進正式位置、候選與缺陷標示圖留在候選區、CLI 結束碼非 0（測試：被擋下後已發布的圖層、貼圖、Spine 檔雜湊不變；候選存在；`deliver` 的輸出不含候選）
- [x] 4.5 透明規則反例測試：圖層外緣的真實破洞不放行、只有 See-through 候選支持的透明不放行、動畫新露出區域重新檢查、原圖可見像素保留（四個測試通過；其他門檻常數未改，`git diff` 佐證）→ FO 10.3
- [x] 4.6 兩種新缺陷、待複核與被擋下時回傳格式的文件需求交給 R 線 〔由 v1.5.2 的對應工項完成〕

## 5. 參數來源與 repair-log（P 線；審查第 5 項）

- [x] 5.1 測試（修正前失敗）：Agent 刪除參數不被當人工修改；使用者改 A、Agent 改 B 同時生效；兩邊改同一個才衝突且只列該鍵；兩邊改成相同值不衝突（四個測試，修正前至少第一、二個失敗）
- [x] 5.2 `update_from_source` 改為 design D6 的三方比較；沒有基準時維持現行為（5.1 全過；既有 `--keep-workdir`、`--from-source` 測試通過）
- [x] 5.3 `c2s update --reset 動畫.鍵 ...` 與 `--reset --all`；只寫 `--reset` 時拒絕（測試：指定一個只清那一個；`--all` 清全部；沒指定時結束碼非 0 且參數不變；正式檔與工作目錄一致）
- [x] 5.4 還原版本後基準一致（測試：還原後立刻 update 無衝突、無階段重做）；兩個行程同時 update 由專案鎖擋下一個（測試）
- [x] 5.5 重現並修正 `c2s repair-log list` 的 `'key'` 錯誤，在寫入端修；讀取端認得的舊格式照讀，認不得的回報檔案與第幾筆、結束碼非 0；`list` 不寫檔（對 10 個角色執行，可辨識的全部列出且紀錄檔雜湊不變；新增舊格式、損毀紀錄兩個測試）
- [x] 5.6 `cli.py` 加 `--quality standard|high`（run、prepare），只做參數傳遞（`c2s run --help` 顯示；`tests/test_cli.py` 通過）；update 來源規則、`--reset`、`--quality` 的文件需求交給 R 線

## 6. 高品質模式（H 線；依賴第 4 組的缺陷格式）

- [x] 6.1 Standard 基準：記錄兩個角色目前輸出雜湊；之後沒有缺陷的部件雜湊相同，改變的部件寫進差異紀錄（比對腳本與差異紀錄）
- [x] 6.2 歸屬精修：以 See-through 候選輪廓修正互相遮擋的部件邊界（合成案例測試：琴弦區域歸給吉他而不是手臂；既有 `tests/test_ownership.py` 通過）
- [x] 6.3 完整部件輪廓與四種區域（可見、必要補圖、合法透明、未知），未知不當透明，輸出編輯安全範圍（測試：被遮住的手臂得到完整輪廓；未知區標為推測或待複核）
- [x] 6.4 候選階梯：原圖像素重建 → See-through → MI-GAN → 本機生成式 → 已匯入候選，每個經對位、配色、遮罩、純度與邊緣檢查才採用，紀錄拒絕原因（測試：第一個候選有污染時採用第二個；全部不過時狀態為未通過並進人工補畫清單）
- [x] 6.5 外部候選匯入（由 02_cat_girl 的 ImageGen 流程拆出共用）：自動對位、配色、套遮罩；來源標為人工提供（測試：位移與尺寸不同的候選能對位；無法對位時已發布圖層不變）
- [x] 6.6 雲端用途只在同意紀錄涵蓋用途、Provider、素材時呼叫，否則記 BLOCKED（測試：沒有同意時沒有任何對外呼叫；既有同意不涵蓋的用途也不呼叫）
- [x] 6.7 推測性補圖紀錄與補圖範圍圖（測試：有補圖的部件都有範圍、來源、候選編號；輸出一張範圍圖）
- [x] 6.8 高品質模式的文件需求交給 R 線，註明候選匯入是人工提供、不是自動生成 〔由 v1.5.2 的對應工項完成〕

## 7. 角色重做與美術驗收（A 線與兩位獨立審查者；依賴第 6 組）

- [x] 7.1 記錄 `output/v1.5.1/characters/` 與 `output/v1.4.1`、`output/v1.5.0` 的雜湊基準；工作副本先改 `parts.json` 的 `source`（結束時歷史輸出雜湊不變）→ FO 6.1
- [ ] 7.2 兩組吉他角色以 High Quality 重做：手臂的琴弦與花紋、琴身缺口與手部殘留、頭部輪廓與碎片、後髮的臉部像素、身體的大面積異常補圖、裙子的腿部像素、四肢與關節；回修預算 3 種有根因依據的不同策略、600 秒，高優先缺陷確認新根因時可多一次有紀錄的進階回修（每個部件 `c2s check` 無 `foreign`／`overfill`／`review`，或列入未通過並附標示圖；修復前後分層圖並存；失敗保留最佳候選）
- [ ] 7.3 面試其餘兩張與 01～03 以 High Quality 重新檢查並修復（同 7.2 的完成條件；每個角色有 `repair_history.json` 更新）
- [x] 7.4 每個部件輸出白底、深灰底、棋盤格三張檢視圖，以及爆炸圖、缺陷標記圖、補圖範圍圖、合成預覽（七個角色的檔案齊全，由腳本產生可重跑）
- [ ] 7.5 面試四張的 Idle／Happy 先完成；转场2 髮束重查歸屬、拆層、綁定、旋轉中心與遮擋；人物 拷贝 保留肩膀空隙（官方 3.8.99 runtime 一致性通過；幅度峰值不低於修改前）
- [ ] 7.6 Walk 產品驗收：左右腳交替、相位、重心、接地，必要時最小幅度重拆腿部與調骨架，不降低幅度；失敗不擋面試角色（Walk 腳陷入量在 0.2% 門檻內，否則維持撤回並記為未通過）→ FO 10.4
- [ ] 7.7 改過的動畫在隔離桌面由官方 Viewer 實播擷取，含交界放大；與 Python 模擬預覽分開存放（每段有可解碼、多影格、影格有變化的 GIF 或 MP4；擷取期間前景未改變）→ FO 6.5
- [x] 7.8 兩位獨立視覺審查者各自審查全部目標部件與動畫，互不看結論；不一致的重新擷取複審；未通過的回到 7.2／7.3；未取得送圖授權時記 BLOCKED（兩份判定檔在 `art/review_A.md`、`review_B.md`，每個部件與動畫都有結論或 BLOCKED）→ FO 6.6
- [ ] 7.9 依 design D9 在演算法凍結後選一至三個沒用過的角色（複雜頭髮、手部與道具遮擋、不同服裝姿勢），以 High Quality 跑完整流程；之後若再改核心就換新素材重驗（附「沒用過」的搜尋證據；每個部件有檢查結果；核心程式搜尋角色名稱無命中）
- [ ] 7.10 04～06 回歸：重做前後完整驗收與畫面比對，無新增缺陷；十個角色 24 段動畫的 runtime 一致性，門檻為世界座標 ≤0.5 px、旋轉 ≤0.1°、縮放 ≤0.002、附件四角 ≤0.5 px（24 段全 PASS，或逐段列出）；人工覆寫與通用自動化結果分開統計

## 8. Assistant 部件檢視與修復（U 線；依賴第 4、5 組的介面）

- [x] 8.1 原圖／合成／單一部件切換、放大、三種背景（offscreen 測試：切換後顯示內容正確）
- [x] 8.2 問題部件標記與缺陷位置顯示，白話說明，工程資訊在收合的進階區（測試：有 `foreign` 缺陷的部件被標記；主畫面文字不含工具名稱與原始指標）
- [x] 8.3 指定部件重新拆圖、重新補圖；品質模式與補圖來源（本機／進階 AI／人工替換）獨立選擇；進階 AI 不可用時停用並說明；進度、已耗時間、取消、重試（測試：只改指定部件；取消後回到操作前；無同意時進階 AI 停用）
- [x] 8.4 候選並排、前後比較、套用與還原；被擋下的候選顯示原因且不可套用（測試）
- [x] 8.5 待套用參數在外部更新後仍保留，重疊的鍵先提示不自行覆蓋；四個參數一次套用只一次交易；同一專案未開始的同步只留最新一筆；同步失敗保留上一版（測試）
- [x] 8.6 逐一觸發每個控制項，沒有不做事的（測試）；`API.md` 的修改需求交給 R 線；實際截圖存檔供日後 PDF 使用（截圖在 `ui/screenshots/`）

## 9. 效能（F 線；第 5、6 組併回後）

- [ ] 9.1 分階段計時：AI Agent 啟動、圖片解析、See-through、模型載入、像素歸屬、補圖、回修、露出、Atlas、Viewer 同步、品質驗收；Standard 與 High 分開（`performance/PROFILE.md` 列出每段秒數與限制因素）
- [ ] 9.2 只處理實際量到的瓶頸；每項有「輸入改了就重做」的測試（增量與完整路徑輸出逐位元相同的既有 Gate 通過）
- [ ] 9.3 以同一支腳本量七項操作，Standard 與 High 分開，每項至少 10 次、前後交錯，記錄中位數、P95、最大值與冷暖快取差異；另記每個缺陷的回修總耗時、模型呼叫次數與人工介入次數（`PERFORMANCE_FINAL.json` 記錄 commit；`PERFORMANCE_REPORT.md` 逐項列目標、實測、是否達標與原因）→ FO 4.11

## 10. 定版前的清理、文件與組裝腳本（R 線；所有會影響執行與建置的修改在此組結束前完成）

- [x] 10.1 修正 `scripts/release/generalization.py` 以資料夾名判斷的兩處，或記錄保留原因 → FO 2.2（`scan_paths.py` 通過）
- [x] 10.2 刪除本輪後不再有引用的程式與入口（每項附引用搜尋結果；受影響測試通過）；確認 APP、CLI、兩個 Skill 都呼叫同一份核心
- [x] 10.3 整併各線的文件需求到 SKILL.md、references、`API.md`、README、CHANGELOG（`tests/test_skill_docs.py` 通過；文件中的指令逐一存在）
- [x] 10.4 授權：補 Qt 內部第三方元件聲明、`LICENSES.md` 補 typing_extensions → FO 7.3、9.6
- [x] 10.5 `assemble_v151.py` 加 `--layout human-acceptance`：不壓縮、不覆蓋既有 RC、前置檢查（受測 commit、資料安全測試）、動畫預覽解碼檢查、模擬預覽與 Viewer 擷取分開、`Source/` 含 `openspec/`（測試：資料安全測試失敗時不輸出安裝包；輸出中沒有 `.zip`；單張 PNG 改名的 GIF 被拒）
- [x] 10.6 對整合分支的全部變更跑 deslop、ponytail-review、獨立程式審查（另一個模型）；必須修正的項目修完（三份報告存檔；必須修正項為 0 或逐項列為未解決）→ FO 8.1、8.8 的程式審查部分、8.9 的 ponytail 部分

## 11. 定版與驗收（全部對同一個 release commit）

- [x] 11.1 固定 release commit（工作樹乾淨）；之後只允許工項與驗收紀錄的文件 commit 並另外記錄；任何影響執行或建置的修改都要重新固定並重跑本組（受測 commit 寫入 `gates.json`） → FO 10.9
- [x] 11.2 整輪回歸，結果含 commit；與 1.3 的基準比較，沒有新增失敗 → FO 8.2、9.1（失敗數 0；資料安全相關測試檔逐一列出為通過） 〔由 v1.5.2 的對應工項完成〕
- [x] 11.3 重建 Setup.exe 與 Portable、未壓縮的 Skill 目錄；內容掃描；舊安裝包保留 → FO 8.4（`assistant_build.json` 的 commit 等於 release commit；`--selftest` 通過）
- [ ] 11.4 Clean Install（安裝、首次啟動、開啟角色、Viewer、批次同步、局部補圖、還原、匯出、解除安裝）與 Skill 安裝 → FO 8.5、9.3、9.4（逐項 PASS／FAIL 表；中文與空白路徑；第二顆磁碟實測或記 BLOCKED → FO 7.4）
- [ ] 11.5 真實視窗驗收（隔離桌面）：十個角色逐一開啟，其中兩個跑完整操作，含部件檢視、局部重補、候選、批次同步、自動同步、取消、Provider 設定、多頁貼圖同步與還原 → FO 8.6、9.5、9.8（`ui/acceptance.md` 逐步結果與截圖）
- [ ] 11.6 五個自然語言入口，Claude Code 與 Codex 各自獨立工作階段照 SKILL.md 實跑；不可用記 BLOCKED → FO 5.7、7.1a、8.7、9.2（每個入口有對話紀錄與前後雜湊）
- [ ] 11.7 獨立 UI 審查（美術角度）→ FO 8.8（報告存檔，未通過項列入 `RELEASE_GATE.md`）
- [x] 11.8 `/openspec-verify-change` 兩個進行中的 change；`openspec validate --all --strict` → FO 8.9（CRITICAL 為 0 或逐項列為未解決）
- [x] 11.9 以 10.5 的腳本產生 `output/v1.5.1/Character-to-Spine-v1.5.1-Human-Acceptance/`（結構檢查通過；無 `.zip`；每個動畫預覽可解碼、多影格、影格有變化；既有 RC 資料夾雜湊不變）
- [x] 11.10 `README.md`（含安裝與人工驗收步驟）、`RELEASE_GATE.md`、`CHANGELOG.md`、`LICENSES.md`、`gates.json`、`ACCEPTANCE_REPORT.md`、`SHA256SUMS.txt`；部件品質、動畫品質、產品功能、人工美術驗收分開列；有必要 Gate 未過則標 Human Acceptance RC；`.spine` 原生驗收記 BLOCKED → FO 8.10（以 `SHA256SUMS.txt` 驗證整個資料夾通過；每項 Gate 的受測 commit 等於 release commit）
- [x] 11.11 更新兩個 change 的工項勾選與現況（S 線或主執行緒）；FO 的 PDF 與壓縮包工項加註「延後」；文件 commit 另外記錄；五項回報（`openspec list` 的完成數與 `openspec_reconcile.md` 一致）

## Workflow follow-up

- 三份 PDF 與簡報排版、Full-Release 壓縮包留在 FO（7.5、8.11、10.10），之後另行處理。
- FO 與本提案在人工驗收通過、延後項完成後才封存；封存時把兩份舊提案標示為由 FO 取代（FO 9.9）。
- 合併到 `main` 與 push 由使用者決定。
