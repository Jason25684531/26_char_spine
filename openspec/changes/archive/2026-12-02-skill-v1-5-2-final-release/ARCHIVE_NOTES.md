# 封存標註：skill-v1-5-2-final-release

封存日期：2026-12-02（依使用者指示「先同步後封存、有疑義則標註後封存」，三個 change 一併封存）。

## 封存時的工項完成數

60／90 完成，30 項未完成（使用者已知情並要求封存）。

## 未完成工項（編號、一句現況，取自 tasks.md）

- 2.3 獨立程式審查剩下的 6 項應修正逐項處理並附測試：組裝的資料安全清單涵蓋交易式發布測試與批次中斷、被…：tasks.md 無現況註記，未完成
- 2.4 補上 verify 指出的測試缺口：來源矛盾必須得到 `review` 的嚴格測試、交付輸出不含候選…：tasks.md 無現況註記，未完成
- 3.6 架構清理：刪除沒有引用的程式與入口、整理相依清單：tasks.md 無現況註記，未完成
- 4.3 純度校準：以兩位審查者上一輪的逐部件判定為獨立標註，量各來源的命中與誤報並調整：tasks.md 無現況註記，未完成
- 4.4 人物 拷贝 以區域級混合重做；兩位獨立審查者逐部件比較重建前後：未通過：兩位審查者都判右手臂變差，已撤回到重建前，新版留作候選
- 4.5 4.4 通過後套用到人、转场2、预中奖、01～03；仍未通過的部件列入人工補畫清單並保留候選：部分：人、转场2、01 保留新版
- 4.6 候選 PNG 匯入接到 CLI 與 Assistant 的同一個後端；確認 ImageGen 的實際…：tasks.md 無現況註記，未完成
- 4.7 转场2 髮束：檢查拆層、綁定、旋轉中心與遮擋，能以拆層修的就修；人物 拷贝 的肩膀空隙保留：tasks.md 無現況註記，未完成
- 4.8 Walk：對四個原圖兩腳不等高的角色處理支撐腳與接地：tasks.md 無現況註記，未完成
- 4.9 十個角色 24 段動畫重新驗收：官方 3.8.99 runtime 一致性：runtime 一致性與 Viewer 擷取已做（見 12.12）
- 4.10 兩位獨立視覺審查者對最終版本逐部件與逐動畫判定：部分：只做了逐部件判定，沒有逐動畫判定
- 5.9 各級距在兩個角色上的實測：實際面數、產生時間、記憶體、檔案大小、官方 Viewer 能否播放：Mesh 各級距的耗時與大小已量（perf_final.md）
- 5.10 七個重點角色以合適的面數產生 mesh 並由審查者看網格比較圖與動畫：部分：只有兩個角色開 Mesh
- 6.1 閱讀 Claude-BugHunter 的 README、授權、NOTICE 與要用的 Skill，…：BLOCKED：讀取被工具端的安全過濾擋下，改用本機方法
- 8.2 逐元件授權稽核表：程式碼、權重、素材、商業使用、修改、散布、署名、原始碼與重新連結義務、本產品如何符…：tasks.md 無現況註記，未完成
- 8.4 模型權重與測試、面試圖片的授權與可否散布；確認前不進 PoC 操作版：tasks.md 無現況註記，未完成
- 10.1 deslop、ponytail-review、獨立程式審查：獨立程式審查兩輪與 ponytail-review 已做
- 10.5 獨立安全審查者對最終安裝檔、可攜版、安裝後資料夾、Skill、暫存目錄與日誌做內容稽核：部分：稽核由建置線與主執行緒做，沒有另派獨立審查者
- 10.6 Clean Install：安裝、首次啟動、開啟角色、Viewer、批次同步、Mesh、局部補圖、還…：靜默安裝、CLI、自我檢查、Skill 找 CLI、解除安裝通過（clean_install_4c63ecb.md）
- 10.7 真實視窗驗收：部分：只有打包後 APP 的自動自我檢查與離屏擷取，沒有人實際逐項操作
- 10.8 五個自然語言入口，Claude Code 與 Codex 各自獨立工作階段，一次只跑一個、每項給足時…：FAIL：3 個入口 0 通過（nl_entry_test.md）
- 10.9 效能正式量測，單獨時段，同一硬體與角色，每項至少 10 次：七項操作、Standard 與 High…：部分：見 12.13
- 10.10 `/openspec-verify-change` 三個 change 與 `openspec va…：v1.5.2 已 verify 兩次（openspec_verify_final.md）
- 10.12 新角色通用性：有未用過且有使用權的圖片才執行，否則維持 BLOCKED：BLOCKED：沒有新圖片
- 11.2 面試四張角色的成果資料夾與簡報，聚焦拆補圖、Happy 動畫與製作流程；未通過的部件如實標示：沿用 v1.5.1 的面試成果，沒有重做簡報
- 12.5 面試四張與 01～03 用修正後的程式重做；每個部件的三種背景圖、修復前後、缺陷位置；兩位審查者逐部…：部分：只有「预中奖」採用新版
- 12.9 日常操作不重寫沒變的檔、除錯圖需要時才產生；清快取不刪正式資產；既有專案仍可開啟：部分：內容沒變不重寫已做（寫入 47→8 個檔）
- 12.13 效能量測：部分：只量到純速度同步與 Mesh 各級距
- 12.17 verify、ponytail-review、audit／debt：必須修正項處理完；死碼、死檔與不…：部分：verify、ponytail-review、audit 已做，必須修正項已修、兩處死碼已刪
- 12.18 三個 change 先同步主規格再封存：tasks.md 無現況註記，未完成

另：tasks 8.3（DEFERRED）Spine 授權逐條稽核與詢問信：本輪不做，文件寫明內部概念驗證、不散布 Viewer 與 Runtime。

## 同步到主規格的 capability

cache-reuse、core-protection、desktop-assistant（1 個 Requirement，接在 final-consolidation 同步的 5 個之後）、mesh-attachment、regional-reconstruction、release-channels、security-audit、skill-operation-routing、third-party-compliance（共 9 個 capability）。regional-reconstruction 的「人工修補受保護」與「生成式候選的適用範圍」已在同步前改寫成符合實作。

## 未同步的 delta 與原因

- 無：沒有排除任何 delta。

## 同步時加註的地方

- cache-reuse：日常操作不重寫沒變的產出（除錯圖延後產生沒有做）（1 處）
- core-protection：發布包不含專有原始碼與開發資料（安裝後資料夾稽核 1 個命中 `unins000.dat`）（1 處）
- mesh-attachment：Spine 3.8.99 相容（Mesh 開啟時的官方 Viewer 實播與記憶體沒有量）（1 處）
- release-channels：發布狀態如實（PoC RC）、對外文件適合使用者閱讀（逐頁目視沒做）（2 處）
- third-party-compliance：逐元件授權稽核、不散布受限或未確認的元件、素材只在有使用權時散布（3 處）
- skill-operation-routing：每種操作有固定指令（自然語言入口實測沒有通過）（1 處）
- desktop-assistant：進階網格設定（真實視窗人工操作沒做）（1 處）
- regional-reconstruction：不比重建前差（只代表沒有退步）（1 處）
- 共 11 處，皆以「現況（v1.5.2 PoC）：」開頭。

## 已知疑義

- 發布狀態為 PoC RC：必要 Gate 尚有未通過項（見未完成工項）。
- Purpose 原本少於 50 字的 cache-reuse、core-protection、release-channels、security-audit、skill-operation-routing、third-party-compliance 已在同步前補長。
- 12.18 的第二項「`v1.5.2` 合併回本機 `main`（不 push）」不在本次封存範圍，沒有做。
- 「人工修補受保護」依實作改寫：不另存遮罩，以已發布的人工圖層為保護依據；「原圖被換掉但人工圖層仍保留」不偵測（已知限制，`image_processor.py` 對 replaced 部件不重生圖層，換圖時需使用者明確重新拆圖）。
- security-audit 的「壓縮檔路徑穿越」找不到專屬測試，`src/` 也沒有解壓縮呼叫（無作用的要求）；6.1 BLOCKED 不影響主規格。
- 已勾選的 10.2、10.13、11.4 現況註記有的仍寫舊 commit，交付資料夾與 Gate 檔以 release commit 4c63ecb 重新產生為準。
- tasks 11.5「主規格只同步已完成的要求」：本次依使用者指示同步全部 delta 並加註未做的部分，與該工項原文不同。
- 本 change 的 delta 未對實作逐條重驗，其餘 capability 沿用 openspec_verify_v152.md 的結論；未加註不代表已驗證。
- 同步由 `openspec archive` 以程式合併（delta 全為 ADDED，無衝突）完成。
