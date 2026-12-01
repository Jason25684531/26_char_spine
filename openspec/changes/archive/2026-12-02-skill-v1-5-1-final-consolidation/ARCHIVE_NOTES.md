# 封存標註：skill-v1-5-1-final-consolidation

封存日期：2026-12-02（依使用者指示「先同步後封存、有疑義則標註後封存」，三個 change 一併封存）。

## 封存時的工項完成數

55／70 完成，15 項未完成（使用者已知情並要求封存）。

## 未完成工項（編號、一句現況，取自 tasks.md）

- 4.3 以兩組吉他角色的已知缺陷與 04～06 的乾淨部件校準門檻：tasks.md 無現況註記，未完成
- 7.2 兩組吉他角色以 High Quality 重做：手臂的琴弦與花紋、琴身缺口與手部殘留、頭部輪廓與碎片…：tasks.md 無現況註記，未完成
- 7.3 面試其餘兩張與 01～03 以 High Quality 重新檢查並修復：tasks.md 無現況註記，未完成
- 7.5 面試四張的 Idle／Happy 先完成；转场2 髮束重查歸屬、拆層、綁定、旋轉中心與遮擋；人物 拷…：tasks.md 無現況註記，未完成
- 7.6 Walk 產品驗收：左右腳交替、相位、重心、接地，必要時最小幅度重拆腿部與調骨架，不降低幅度；失敗不…：tasks.md 無現況註記，未完成
- 7.7 改過的動畫在隔離桌面由官方 Viewer 實播擷取，含交界放大；與 Python 模擬預覽分開存放：tasks.md 無現況註記，未完成
- 7.9 依 design D9 在演算法凍結後選一至三個沒用過的角色：tasks.md 無現況註記，未完成
- 7.10 04～06 回歸：重做前後完整驗收與畫面比對，無新增缺陷；十個角色 24 段動畫的 runtime …：tasks.md 無現況註記，未完成
- 9.1 分階段計時：AI Agent 啟動、圖片解析、See-through、模型載入、像素歸屬、補圖、回修…：tasks.md 無現況註記，未完成
- 9.2 只處理實際量到的瓶頸；每項有「輸入改了就重做」的測試：tasks.md 無現況註記，未完成
- 9.3 以同一支腳本量七項操作，Standard 與 High 分開，每項至少 10 次、前後交錯，記錄中位…：tasks.md 無現況註記，未完成
- 11.4 Clean Install：tasks.md 無現況註記，未完成
- 11.5 真實視窗驗收：tasks.md 無現況註記，未完成
- 11.6 五個自然語言入口，Claude Code 與 Codex 各自獨立工作階段照 SKILL.md 實跑…：tasks.md 無現況註記，未完成
- 11.7 獨立 UI 審查：tasks.md 無現況註記，未完成

## 同步到主規格的 capability

desktop-assistant（5 個 Requirement；主規格原有的 Requirement 不動）、high-quality-reconstruction（8）、motion-param-provenance（5）、part-purity-gate（7）、skeleton-viewer-bridge（4，主規格原有的 Requirement 不動）、spec-traceability（4）。delta 全為新增，與主規格沒有同名 Requirement。

## 未同步的 delta 與原因

- `human-acceptance-delivery`：未同步：已由 v1.5.2 的 release-channels 取代。它的資料夾名稱 `Character-to-Spine-v1.5.1-Human-Acceptance/`、`Unseen-Test/` 分組與 v1.5.2 的 `...-Developer-Master/`、`...-PoC/` 不一致，且該名稱的交付物沒有產出；「同一個 release commit」等條文與 release-channels 重複。檔案移到本資料夾的 `superseded-specs/human-acceptance-delivery/spec.md`，內容保留。

## 同步時加註的地方

- desktop-assistant：介面沒有空殼按鈕（真實視窗人工操作未做）（1 處）
- skeleton-viewer-bridge：背景操作不改變使用者的前景視窗（曾有搶到前景的紀錄）（1 處）
- high-quality-reconstruction：高品質模式強制部件純度、高品質部件的區域分類、遮擋區域的候選階梯、通用性驗證（4 處；區域分類以 regional-reconstruction 為準，本機生成式補圖只對剛體道具與背層啟用）
- part-purity-gate：門檻以實測校準且不因個案放寬（校準紀錄缺）（1 處）
- 共 7 處，皆以「現況（v1.5.2 PoC）：」開頭。

## 已知疑義

- part-purity-gate 的 Purpose 原本少於 50 字，同步前已補一句。
- 與 v1.5.2 的重疊：「同一個 release commit」同時出現在被取代的 human-acceptance-delivery 與 release-channels（只同步後者）；區域分類（四種 vs. regional-reconstruction 五種）與純度判定語意重疊，以 v1.5.2 較新的 regional-reconstruction 為準。
- 未完成工項在 v1.5.2 final-release 的承接：4.3→FR 4.3、7.2／7.3→4.4／4.5、7.5→4.7、7.6→4.8、7.7／7.10→4.9、7.9→10.12（BLOCKED）、9.1～9.3→10.9／12.13、11.2→10.3、11.4→10.6、11.5／11.7→10.7、11.6→10.8，全部有承接。
- tasks 4.6 與 6.8 已勾選，依據是 v1.5.2 的對應工項（2.5、3.3）已落地；SKILL.md 是否逐字寫了「foreign／overfill／review 與被擋下時的回傳格式」沒有核對。
- 本資料夾的 tasks.md 沒有逐項「現況」註記，上列未完成工項的說明為標題原文。
- 未對實作逐條驗證各 delta；加註依 openspec_verify_final.md 與 tasks.md，未加註不代表已驗證。motion-param-provenance、spec-traceability 沒有核對。
- 同步由 `openspec archive` 以程式合併（delta 全為 ADDED，無衝突）完成。
