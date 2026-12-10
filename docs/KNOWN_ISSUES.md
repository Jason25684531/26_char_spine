# 已知問題

## 未解決

| # | 問題 | 狀態 | 影響 | 解除方式 |
|---|---|---|---|---|
| K-01 | 只有 Spine 試用版，CLI 沒有匯入參數也不能存檔 | BLOCKED | 無法產生 `.spine`、無法往返驗證與 Editor 可編輯性驗證 | 使用者取得完整版授權後，設定 `SPINE_EXE` 指向 `Spine.com` 並重跑 `c2s export` |
| K-90 | Spine Editor 的 `.spine` 匯入、儲存、編輯驗收（v1.5.0） | BLOCKED | 只有試用版；官方播放改由 Skeleton Viewer 3.8.99 驗收，不列為正式版必要門檻 | 取得完整版授權後重跑 `c2s spine import` |
| K-91 | Spine 4.3 JSON 輸出不再維護（v1.5.0） | 設計決定 | 輸出固定是 3.8.99；`--spine-version` 選項已移除 | 需要 4.3 時使用 v1.4.1 |
| K-92 | Skeleton Viewer 與 Java 不隨發佈包散布 | 授權限制 | 需要網路由 `install.ps1 -Viewer` 從官方下載；沒裝時 Viewer 步驟 BLOCKED，其餘輸出照常 | 執行 `install.ps1 -Viewer`，或 `-ViewerJar <路徑>` |
| K-02 | 使用者把 `.claude/*`、`.codex/*` 加入 `.gitignore`（同時移除了先前加入的 `openspec`） | 已接受 | Skill 只有 `skills/character-to-spine/` 這份正本進版控；clone 後需要自行複製到 `.claude/skills/`、`.codex/skills/` | 見 README「安裝 Skill」 |
| K-03 | Python Simulation Preview 只支援本專案輸出的功能（rotate／translate／scale、bezier） | 設計限制；**v1.2：改解真正的三次 bezier，任意 bezier 都正確** | 在 Spine 裡手動改成其他曲線後，預覽會不準 | 預覽只用於自我檢查，正式預覽以 Spine 為準 |
| K-04 | 自動填補只用 OpenCV Telea 邊緣延伸 | 設計限制 | 大面積遮擋的部件標為 `needs_manual`，需要人工修補 | 人工修好後 `c2s prepare --replace` |
| K-05 | skirt 的次要動作沒有自動化測試 | 自動化 NOT_TESTED；真實角色預覽中目視可見裙擺擺動 | 與 hair 走同一段程式 | 需要時加一個帶裙擺的合成角色 |
| K-06 | `转场2.png` 是 AI 生成圖，有第三隻手（右側下垂） | 素材瑕疵 | 已獨立成 `arm_extra` 部件，跟著身體小幅擺動 | 美術在 Spine 刪除該插槽，或修圖後重跑 |
| K-07 | 真實角色有被大面積遮擋的部件（`人.png`：body、hair_back、leg_l、leg_r；`转场2.png`：body、hair_back、leg_l） | BLOCKED（需人工） | 目前用 OpenCV 填補草稿；在動作幅度內大多不會露出，但品質未經人工確認 | 依各工作目錄的 `repair_tasks.md` 補畫，`c2s prepare --replace` 匯回 |
| K-09 | 沒有透明度的圖片用邊界 flood fill 去背，容許差 14；灰階或與背景顏色接近的部件可能被一起去掉 | 設計限制 | 被去掉的部件會在 rig 階段以「缺少圖層」停下（結束碼 2） | 先提供帶透明度的 PNG，或用遮罩 |
| K-10 | 往返驗證用 `Spine -e json`（官方 CLI 頁的語法列有此寫法，但範例只示範 export settings 檔） | 無法驗證（需完整版） | 授權到位後若往返驗證 FAIL，先檢查是否需要改用 export settings 檔 | 看 `spine/spine_roundtrip.log` |
| K-11 | `test_skill_copies_identical` 在 `.claude`／`.codex` 複本不存在時只檢查正本；`test_no_character_specific_code` 只比對字串，無法抓到寫死的座標 | 測試限制（最終審查指出） | 座標寫死改以人工審查確認：兩次獨立審查都未發現 | — |
| K-12 | 自我修正只能降低動作幅度，不能修改部件範圍 | 設計限制 | 重疊不足造成的細縫（如 synth_b 手臂只重疊 2px）修不掉，判 BLOCKED | 依異常影格擴大相鄰部件的 polygon 讓它們多重疊 |
| K-13 | 補圖可靠度是保守判定：單色部件的輪廓被深度遮住也會判為不可靠，抬手露出後改為 needs_manual（synth_a、synth_b 的 body） | 設計取捨 | 真實角色的被遮輪廓確實是猜的，寧可多交給人 | 人工確認後用 `--replace` 匯回原圖層即可 |
| K-14 | 品質檢查以 10 fps、最長邊 480px 抽樣 | 設計限制 | 小於約 2px 的細縫、兩個抽樣點之間的瞬間問題可能漏掉 | 需要時提高 `quality.FPS` 或 `PREVIEW_MAX_SIDE` |
| K-15 | 部件的前後順序（z）是 parts.json 的語意判斷，程式無法自動驗證 | 設計限制（最終驗收審查指出） | 對調 z 時，重組與 setup_pose 仍會一致（像素依 z 分配）；只有穿插、露出等間接指標可能改變 | 寫 parts.json 後用 `layer_preview.png` 第三欄目視確認順序 |
| K-16 | 「逐位元組相同」只在同一台機器、同一路徑、相同套件版本下成立 | 範圍限制 | JSON 內含絕對路徑；OpenCV 版本不同時，量測值可能跨過門檻、讓 tuning 不同 | 用 `requirements-lock.txt` 安裝 |
| K-17 | 接觸約束只限制骨頭自身的旋轉幅度；為了保持接觸，抱吉他的手臂幅度只剩 0.018～0.07 倍，幾乎不動 | 設計取捨 | 手不會離開吉他，但撥弦動作很小 | 需要更明顯的手部動作時，改用 Spine 內的 IK（Professional），或人工加關鍵影格 |
| K-18 | 撥弦手的最大位移（5.1px）仍未達 13px 的目標 | NOT MET | 限制來源依序是：吉他後方的草稿（反事實實測：補好吉他後 9.5px、每秒 74px），其次是 9px 的接觸容許值（全部補好後 10.2px） | 依修補優先順序補畫吉他；全部補好後再試「容許位移改看道具內部空間」（H1，現在套用會先被草稿露出卡住） |
| K-20 | 露出量以面積比例計算，沿邊緣的細縫與整塊露出算法相同 | 量測限制（子代理觀察） | 細縫為主的部件可能排得比看起來高 | 看三格對照圖的第三格判斷 |
| K-08 | 部件邊界由 Agent 目測多邊形，交界處（頭髮捲曲邊緣、蕾絲）不是像素級精準 | 設計限制；**v1.1：多邊形外側貼著部件的細邊自動併入最近部件（D-51）；v1.2.1：看得見的邊界以 GrabCut 貼齊影像邊緣，逐部件驗證、沒改善就還原（D-65）。被遮住的邊界仍是目測** | 動畫時交界可能出現細縫或多帶一點相鄰部件 | 需要精準時改用遮罩（`mask`），或人工修圖後 `--replace` |
| K-21 | Skill session 不確定格式時，會主動在專案裡找別的角色的 `parts.json` 當範例（四次實測都發生，含讀到舊角色 `转场2.parts.json`） | 已在 SKILL.md 禁止；保留集實測驗證是否遵守 | 參考別的角色的拆法、座標與 pivot | 見 v1.0 泛化測試報告的 Skill 實測一節（留在分支 `v1.5.2`） |
| K-22 | 刪掉圖片旁的 `parts.json` 後重跑 `c2s analyze`，會默默沿用工作目錄裡上一次的正規化複本 | 未修正（設計上用來支援「只在工作目錄改」） | 以為重新分析，實際用的是舊答案 | 刪除 `output/<圖名>/` 後再分析 |
| K-23 | `attach` 與 `absent` 由分析的 Agent 自己宣告；宣告 attach 的手臂不受 2% 動作量下限檢查，宣告 absent 的部件不建骨頭也就量不到 | 評估限制（獨立審查 S2） | 開發集 D 第二次分析把兩手都 attach 到相機，動作只剩 0.7% 而不被自動量測判失敗 | 保留集預登記 expected_absent／attached_arms；持物手臂的下限留給下一階段 |
| K-29 | 自動檢查抓不到「坐姿角色只剩整體跳動」（手腳仍有 2%～5% 的小動作，不觸發 bounce_only）與「骨架父子顛倒」 | 未解決 | 保留集 H4、H2 的這兩個 BAD 只靠目視發現。H4 的 session 只提醒「跳起來對坐姿可能不自然」，沒有當成失敗；H2 的 session 完全沒提到 | 加入姿勢與階層的自動檢查，或讓 Skill 在回報前看驗收圖 |
| K-25 | 新角色的自我修正多半跑滿 3 輪仍有異常（最終輪 9 張中 7 張；×0.125 是 3 輪的下限 0.5³） | 量測事實；**v1.1：只因草稿露出時最多縮到 ×0.5（D-53），Ref_pic 對照重跑最低係數由 ×0.125 升到 ×0.5** | 報告不能寫成「已自動修正」，只能寫「已降低」 | — |
| K-27 | 測試集角色多樣性有限：開發集 B、C 是同一個角色（Wikipe-tan）的不同畫作，D 與保留集多張屬同系列吉祥物；全部是 2D 動漫線稿，不是使用者實際的 3D 算圖風 Q 版 | 素材限制 | 結論不能外推到 3D 算圖風角色 | 使用者提供自己的角色圖放進 manifest 重跑 |
| K-31 | Skill 實測仍在同一台機器、同一個 Claude 帳號執行；已用 `--setting-sources project,local`、`--strict-mcp-config` 排除使用者層設定與 MCP，PATH 移除本專案，c2s 由 Skill 自己的 `.venv` 安裝 | 測試限制 | 全域 `~/.claude/CLAUDE.md` 等帳號層內容可能仍被載入；沒有在另一台機器驗證 | 在另一台電腦照 README 安裝一次 |
| K-33 | 雙手抱的道具帶著手臂，道具旋轉時肩膀也會被帶離身體 | 設計取捨（D-35／D-44） | ren 目前吉他只轉約 1.25°（×0.125），看不出來；道具幅度放大時會出現 | 需要時改用 Spine 的 IK |
| K-34 | 柔和投影的圖：上層部件邊緣的半透明陰影疊在下層不透明的補圖上，重組與原圖差異超過門檻 | 保留集 N4 FAIL（`setup_pose` 0.0226 > 0.02） | 畫面幾乎一樣，但驗證判 FAIL、結束碼 1 | 去掉投影再處理，或人工修補；不為了保留集放寬門檻 |
| K-35 | 泛化判定的「未分配前景」把與角色相連的特效算成漏切 | 評估限制；**v1.1：特效改收進 fx 圖層，不再從輸出消失（D-51）；判定指標本身未改** | N1 2.5% 判 FAIL，五個最大區塊都是法杖頂端的光芒（已正確排除在部件外）。yz 1.6% 則是真正的漏切（手鍊、花束邊緣），Agent 修正一輪後仍未補齊 | 判定改為排除特效前須先預登記，不在保留集執行後修改 |
| K-36 | Skill session 偶爾違反 Skill 規則：N1 中文提問卻用英文回報；N4 在沙盒外建診斷腳本追查原因 | 已補強 SKILL.md（語言規則移到開頭、禁止診斷程式），補強後的驗收兩次都遵守；**v1.1 Ref_pic：12 次中 2 次最後回報改用英文（中途進度是中文）。改為 `c2s run` 輸出最後附 `next` 回報提醒後，4 次都用中文（樣本小，不能算證明）** | 回報語言不一致、留下沙盒外檔案 | — |
| K-37 | Happy 模板是站姿跳躍：跑步姿勢（rq）、坐姿（H4）只剩整體跳動 | 範圍限制；**v1.2：節奏改依參考影片（D-61），姿勢變體仍只有站姿** | 動作不自然；Skill 會在回報中說明 | 新增非站姿模板 |
| K-39 | 舉起的手鑽到 z 較高的頭髮、帽子後面（f2：arm_l z=3 在雙馬尾後），抬手後原位置露出透明洞 | **v1.2：`occluded` 自動檢查抓得到，列入 unresolved、不靠縮幅掩蓋**；修正仍要改 z | 動作中手消失一部分 | Skill 第 5 步已加入目視檢查項目；修 parts.json 的 z |
| K-40 | 半身構圖（腰或大腿以下被裁掉）一律 unsupported：Ref_pic 九張中 01～03 三張 | **v1.3.0 已解決**：`humanoid-bust` preset 與半身模板（D-77、D-78） | 半身角色得不到任何輸出 | 需要半身模板（不跳躍、不動腿）；或提供全身圖 |
| K-41 | fx 是單一圖層、掛在 hip、只跟著跳：繞身的光環（f4）不會分前後層，也沒有自己的飄動 | 設計取捨（D-51） | 光環整體在角色後方 | 在 Spine 內拆分或加關鍵影格 |

| K-38 | 影子修正只清乾淨影子圖層本身；Agent 畫的腿、裙子多邊形若含有影子，那些灰色像素會跟著角色離地 | 未解決（三輪修正已用完） | C 裙下一條灰帶、E 與 N2 腳下淡灰殘邊跟著跳起（獨立目視 MINOR） | 影子多邊形與腿、裙子分界畫準；或人工修圖後 `--replace` |

| K-42 | v1.2 接縫判定在高對比花紋上偏嚴：保留集 c2（人物 拷贝）body 的生成上衣目視可用，接縫帶誤差 0.140 > 0.12 被拒絕 | 已知誤判（保留集 1/4） | 好的候選被列為人工 | 每次融合結果都存在 `<圖名>.overrides/generated/<部件>_<n>_fused.png`，美術確認後 `c2s prepare --replace` 匯入；不放寬門檻 |
| K-43 | 大面積遮擋（人.png body 被吉他、手臂、頭、裙子蓋住 87%）時，image_gen 會重新排列上衣的花紋，和僅剩 13% 的可見像素對不上 | 第一輪 3 次＋第二輪 3 次全部拒絕 → needs_manual | 人.png 的左手與吉他交界在 Happy／Idle 露出白色細縫（body 草稿被隱藏） | 人工補畫 body；或提供同角色、身體沒被遮住的參考圖 |
| K-44 | 生成圖把遮擋者「重新畫一遍」時（非逐像素相同），遮擋者複製檢查抓不到：预中奖 arm_r 通過，但手心殘留花瓣 | **v1.2.1：數值指標試過但沒有鑑別力（D-64），改由必填的目視判定把關；未判定不得為 PASS** | 花束移開時手心有花瓣；花束與手一起動，實際幾乎不露出 | Skill 第 5 步要求目視並回報；需要時加顏色分佈檢查 |
| K-45 | Codex 會自行對 image_gen 的結果做後製（貼回原圖），或一次生成兩張自己挑一張 | 已防護：同尺寸且可見像素相同判為已合成並拒絕；**v1.2.1：每次匯入記錄 SHA-256 並在 `$CODEX_HOME/generated_images` 比對，找不到標「來源未驗證」** | 自行挑選的那張不計入 c2s 的 3 次 | 實驗紀錄以雜湊比對 `$CODEX_HOME/generated_images` 的原始檔 |
| K-46 | Ref_pic 六張全身角色（19 個人工部件的基準）不在本次雲端處理許可範圍內 | **v1.3.0：改以本機 See-through 處理，不需要雲端許可**；本次的 Ref_pic 是另一組六張（01～06） | 「19 → ≤9」無法驗證 | 使用者許可後以同一流程重跑 |

| K-47 | Spine 匯入只能以新版本另存；使用者在舊版本專案手動改的關鍵影格不會自動搬到新版本 | 設計取捨（v1.2.1 Spine Bridge） | 骨架或動畫重新生成後，手動編輯要人工合併 | 只改圖片時用 `c2s spine sync`（不動專案檔）；動畫合併需要完整版 Spine 實測後再設計 |
| K-48 | 官方文件說 `-o` 指向已存在的專案時是「匯入到該專案」；JSON 的 `images: ./images/` 是否相對於專案檔解析，文件沒寫 | 需完整版驗證（BLOCKED） | 專案若放在 `spine/projects/`，圖片可能找不到 | 授權到位後實測；不行就把專案放在 `character.json` 旁或改用絕對路徑 |
| K-49 | 開發機可用記憶體常低於 1 GB（瀏覽器、多個編輯器與代理程式），v1.2 的完整測試與 Codex 驗收因此被系統停止 | 已緩解 | 長時間工作被中斷 | `scripts/run_tests.py` 分批與續跑、`c2s run --resume`、生成前登記；重工作一次只跑一個 |

| K-50 | 遮擋物邊緣的半透明反鋸齒像素仍被算成下層部件看得見的像素，融合時原樣保留：人.png 後髮補圖沿原琴頸留下一條亮線 | **v1.3.0 部分解決**：有 See-through 圖層時以圖層校正可見像素歸屬（D-74）；遮擋物烘焙在下層的接觸陰影仍會殘留（K-58） | 生成圖即使完全移除了遮擋物，圖層上仍有一條殘影 | 融合時把遮擋物邊緣 1～2px 視為被遮區；或人工修邊 |
| K-51 | 部件邊界貼齊讓手臂縮小約 19%，原本被手臂蓋住的下層草稿在動畫中露出變多（人物 拷贝 的吉他草稿超過門檻，改列人工） | 設計取捨（拆圖更準的代價） | 人工部件 +1 | 補好吉他草稿；不放寬門檻 |
| K-52 | 生成工具會把遮擋物重畫一遍，v1.2.1 實測 31 次生成、15 次數值通過、15 次全部目視不通過 | **v1.3.0 暫停**：雲端生成改為使用者主動要求才用，預設改用本機 See-through | 生成式補圖目前無法自動產出可採用的部件 | 接近可用的候選保存在 `generated/*_fused.png` 供美術採用修邊；下一步研究以參考圖或分段生成降低殘留 |

## 已修正

2026-11-23 草稿第一次執行與獨立審查發現的問題，全部已修正並有回歸測試：

| 問題 | 回歸測試 |
|---|---|
| `setup_pose` 比對把白底一起平均，附件旋轉全部反向仍會 PASS | `test_validate_catches_flipped_rotations` |
| 骨架原點與外框受散落特效影響 | `test_stray_pixels_do_not_move_origin` |
| `role`／`motion` 沒有接上，手臂一律舉高 110°，沒有頭髮、裙擺、道具動作 | `test_motion_factor`、`test_secondary_motion_for_hair` |
| `--part` 沿用過期的 metadata，結果和完整重跑不同 | `test_partial_rerun_equals_full` |
| 尺寸錯誤的替換圖先被存進 `overrides/`，之後每次 prepare 都失敗 | `test_replace_wrong_size` |
| 圖片旁的 `parts.json` 會蓋掉使用者在工作目錄修改的版本 | `test_workdir_parts_json_wins_over_sidecar` |
| 工作目錄存相對路徑；`--workdir` 不更新「上一次使用的目錄」 | `test_run_with_workdir` |
| 明確指定 SpineTrial 時被當成完整版執行；執行檔不存在時崩潰 | `test_trial_blocked_even_when_given_explicitly`、`test_missing_exe_is_fail_not_crash` |
| `--motion idle` 一定驗證失敗；動畫檔殘留舊內容 | `test_idle_only_is_valid` |
| 可用 `root`／`hip` 當部件名稱、可有重複 z、多邊形格式不檢查 | `test_parts_format_errors` |
| 預覽沒有「Python Simulation Preview」標示；大圖角色的預覽記憶體用量可達 GB 級 | `test_preview_labelled_and_moving` |
| 擠壓伸展方向相反：Spine 的 scaleX 沿骨頭方向，直立的骨頭要對調 x／y（檢視主要角色預覽時發現） | `test_crouch_is_wider_on_screen` |
| **最終驗收審查**：`setup_pose` 拿匯出圖片跟自己比，換錯圖、翻轉都 PASS | `test_validate_catches_wrong_image_content`（已確認舊版會失敗） |
| **最終驗收審查**：parts.json 語法錯誤、型別錯誤時結束碼 1（應為 2） | `test_malformed_parts_json_is_needs_parts` |
| **最終驗收審查**：NaN／Infinity 座標被接受並寫進 Spine JSON | `test_malformed_parts_json_is_needs_parts`；`save_json` 拒絕 NaN |
| **最終驗收審查**：預覽標示、曲線數值、FAIL 結束碼、整體狀態的測試在功能壞掉時仍會通過 | 加強 `test_preview_labelled_and_moving`、`test_trial_environment_not_pass`；新增 `test_curve_values_are_absolute_bezier`、`test_validation_fail_exits_1_with_log` |
| **最終驗收審查**：驗證 FAIL 時沒有寫 `c2s_error.log`；成功後殘留過期的 log | `test_validation_fail_exits_1_with_log` |
| **最終驗收審查**：刪除部件後舊圖層殘留；rig 拒絕時留下舊 `rig.json` | `test_removed_part_leaves_no_stale_layer`、`test_missing_required_layer_refuses` |
| **quality-hardening 驗收審查**：穿插只是宣稱、沒有檢查 | `test_detects_interpenetration`（新增 intrude 檢查） |
| **quality-hardening 驗收審查**：不可靠補圖露出量在門檻內時，驗證完全不提 | `test_unreliable_exposure_within_threshold_is_reported` |
| **quality-hardening 驗收審查**：改了圖片旁的 parts.json 後直接 prepare，修改被默默忽略 | `test_sidecar_edit_requires_reanalyze` |
| **quality-hardening 驗收審查**：接觸基準量到 0 時檢查失效；各類違規單位不同卻直接加總；10 fps 抽樣漏掉 0.95、2.15 秒的關鍵影格；覆蓋人工修補圖沒有備份 | `test_override_backup`；其餘以程式修正，見 design.md §8 |
| **最終驗收審查**：1×1 圖片讓 OpenCV 崩潰（unexpected_error）；非圖片的 `--replace` 回報為 unexpected_error | `test_tiny_and_unreadable_inputs_are_clean_errors`、`test_replace_with_non_image` |
| **v1.0**：K-24 破洞誤判（初始就是背景的被圍區域、微動讓圍住與否翻轉）與縫隙量錯關節（手指碰角）。D-42、D-43 | `test_real_holes_only_count_what_a_departed_part_used_to_cover`、`test_gap_joint_follows_skeleton_not_largest_contact` |
| **v1.0**：K-28 單手拿的道具讓手臂掛在道具下、骨架上下顛倒；持物的手被多餘的接觸約束縮小（K-19）。D-44 | `test_single_hand_holds_prop_as_child`、`test_prop_carries_hugging_arms`、`test_carried_arm_strums` |
| **v1.0**：自我修正只會減半，三輪就縮到 ×0.125（過度縮小動作）。D-45 | `test_refine_does_not_over_reduce` |
| **v1.0**：K-30 Skill 引用專案內的 `scripts/visual_report.py`。D-47 | `tests/test_visual_report.py`（報告由 `c2s run` 產生） |
| **v1.0**：K-26 Skill 實測依賴本專案 `.venv`。改為打包安裝，c2s 由 Skill 自己的 `.venv` 提供。D-48 | 乾淨沙盒實測，見 v1.0 Skill 報告（留在分支 `v1.5.2`） |
| **v1.0**：影子圖層混入腳尖、靴子、裙襬，角色跳起時留在地上（E、C、N2）。三輪修正：RGB 中位數 → 連通區塊 → 納入透明度並把被腳擋住的影子平塗。D-49 | `test_ground_shadow_keeps_only_shadow_pixels`、`test_ground_shadow_behind_feet_stays_shadow` |

## v1.3.0 新增

| # | 問題 | 狀態 | 影響 | 解除方式 |
|---|---|---|---|---|
| K-53 | **See-through 補圖的殘留主要來自手畫多邊形與語意分界不一致**：鄰近部件的像素（琴弦、蕾絲、鞋、身體的花朵）被算成這個部件看得見的像素，或候選圖在被遮區帶著它們 | 未解決（v1.3.0 主要品質瓶頸） | 人.png 雙 seed 後六個部件數值通過、目視只過 1 個；05 兩個數值通過、目視 0 個 | 以圖層產生部件遮罩取代手畫多邊形（`--draft-from`，未實作）；或 Agent 依 `visual_review` 修多邊形 |
| K-54 | See-through 的頭部第二階段以裁切框處理，超出框的帽子被截成方塊（01、05 的高禮帽） | 模型限制 | 帽子沒有可用的圖層 | 帽子維持原有引擎；需要時人工補畫 |
| K-55 | 3D 算圖風的臉部彩繪（骷髏妝）不會出現在 face 圖層，臉被重畫成素臉 | 模型限制（訓練分佈外） | 3D 角色的頭部補圖可見區誤差 0.11～0.21，一律退回原有引擎 | — |
| K-56 | 1280 解析度在 8 GB 筆電顯卡不可行：VRAM 溢出、慢三倍、Windows 分頁檔自動擴大 7 GB | 硬體限制 | 預設 1024；1280 的畫質比較 NOT_TESTED | 12 GB 以上顯卡 |
| K-57 | 每張圖分解兩個 seed，8 GB 顯卡約 21 分鐘（有快取後重跑為 0） | 設計取捨（D-79） | 第一次處理較慢 | — |
| K-58 | 遮擋物烘焙在下層部件上的接觸陰影（吉他壓在裙子上）是原圖可見像素，不會被補圖取代 | 設計限制（不改原圖可見像素） | 遮擋物移開後陰影留在原處 | 人工修圖 |
| K-59 | 四肢左右仍需 Agent 畫多邊形：See-through 的標籤是服裝語意，沒有手臂、腿與左右 | 設計限制 | parts.json 仍由 Agent 撰寫 | 官方 `tblr_split`／`heuristic_partseg` 未實測 |
| K-60 | 人.png 的 guitar 在 legacy 是 auto_repaired、在 auto 轉為 needs_manual：auto 的 reassign 把原本歸給手臂的琴弦與手下木頭陰影還給吉他（arm_l 少 4415 px，見 `docs/acceptance/v1.3.0/img/ren_arm_owner_diff.png`），手臂變小後吉他不可靠補圖在 Happy 露出 2.92%（legacy 1.79%，因琴弦藏在手臂圖層裡跟著手移動） | 量測如實，不是退步 | 人的人工部件數 auto 與 legacy 同為 4，但組成不同（auto：guitar；legacy：leg_r） | 吉他被手遮住的區域需要人工補畫或更好的補圖候選 |
| K-61 | 目視判定 fail 後退回「較早一個數值通過」的補圖，那一個可能沒人看過（舊規則產生的候選） | 設計行為（驗證把未判定的補圖標 NOT_TESTED，不會當成通過） | 需要再看一輪 | — |
| K-62 | 背景批次在 16 GB RAM 筆電上兩次被 Claude Code 因系統記憶體不足而終止（都在 See-through 載入模型時） | 環境限制 | 预中奖、02、03、04、06 未完成 v1.3.0 處理 | 關閉其他程式後重跑 `scripts/v130_batch.py`（可續跑），或以 `CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP=1` 啟動 |
| K-63 | 鏤空蕾絲的孔裡看得到後面的鞋子：那些是原圖可見像素，歸裙子圖層；裙子單獨移動時鞋子的碎片跟著裙子動 | 設計限制（不改原圖可見像素） | 人.png skirt 下擺 | 人工修圖 |
| K-64 | 人物 拷贝 的 skirt 在 v1.3.1 新路徑下擺掛著一小塊腿（三個候選都一樣），v1.3.0 舊路徑同一部件目視通過 | 未解決（原因未查清）；v1.5.2_v2 已移除舊路徑，`C2S_OWNERSHIP=0` 不再有作用 | 人物 拷贝 人工部件 v1.3.0 5 → v1.3.1 6 | 查該區塊的歸屬來源；要對照舊路徑請用分支 `v1.5.2` |
| K-65 | See-through 在 3D 角色的身體（上衣＋花朵）與被手遮住的吉他畫出原圖沒有的花紋或抹痕；換材質合成只能得到馬賽克 | 模型限制 | 人、人物 拷贝 的 body、guitar 需人工 | 人工補畫（`manual/<部件>/` 素材包） |
| K-66 | 同角色參考圖對位在面試四張上全部對不上（姿勢差太大，對應點 0～10） | 素材限制 | 參考圖備援對這組圖沒有貢獻 | 提供同姿勢、不同遮擋的參考圖 |
| K-68 | v1.3.1 對 K-53／K-59／K-60 的處理：K-53 分界改由像素歸屬決定（D-83），整合類殘留減少，但模型類（圖層畫了遮擋物）仍是主要瓶頸；K-59 左右改為成對部件共用圖層、依位置分（D-86），转场2 的腿仍不乾淨；K-60 確認為量測修正（`compare_notes.md`） | 部分解決 | 見 `docs/acceptance/v1.3.1/diagnosis.md` | — |
| K-67 | 拆圖備援（OpenCV／SAM 2.1 Tiny）與部件草稿（`--draft-from seethrough`、物品拆分）未實作 | 未完成（v1.3.1 範圍內） | 帽子（K-54）等圖層解釋不了的部件仍用多邊形 | 下一版 |
| K-69 | v1.4.0 的補圖只補了交付動畫會露出的那一圈：新增動作、加大幅度、改圖層順序、單獨使用圖層都會露出沒補的地方 | 設計限制（D-90，使用者同意） | 圖層不是完整的獨立素材 | `validate` 的 `exposure_scope` 會擋；重跑 `c2s run --resume` 重算 |
| K-70 | 備援 B1（成對部件鏡射）與 B2（本機補圖模型）沒有實作；B2 的權重授權未確認（D-95） | **v1.4.1 已處理（D-99）**：expose 的露出圈來源鏈加入鏡射與本機模型 MI-GAN（權重 MIT，`docs/acceptance/v1.4.1/LICENSES.md`）；本機模型為選用（`install.ps1 -Inpaint`），沒裝時跳過並記錄 | 數值判定看不出補進了不相干的紋理（`inpaint_trial.md`），本機模型補的圈仍要目視 | 盲審（v1.4.1 task 6.2） |
| K-71 | 不再用縮小動作藏露出（D-92）之後，原本靠動作減半才「通過」的部件現形：04_jester、06_ 在舊規則下的人工部件數比 v1.3.1 多（見 `docs/acceptance/v1.4.0/compare.md`） | 預期行為 | 這兩張圖的人工部件數上升，但動作幅度回到設計值（v1.3.1 的 06_ 有 6 根骨頭被縮到 ×0.5～0.71） | 補畫，或照報告的建議自行降低該骨頭的幅度 |
| K-72 | 邊緣染色只處理「緊貼前方部件」的那一側；部件壓在別人上面的那一側，邊緣仍帶著後方部件的顏色（反鋸齒） | 未解決 | 部件移到別的背景上時，邊緣可能有一圈淡淡的原背景色 | 需要做真正的去混色（估計前景色與透明度），留待之後 |
| K-73 | 2D 手繪圖的柔邊與光暈：半透明邊緣寬度 2～3.3 px 是原圖本來的樣子，門檻定 3.5 px；帶光暈的部件（06_ 的骰子 6.4 px）會被判超標 | 量測限制 | `layer_cleanliness` 對光暈部件誤報 | 把光暈拆成 `role: effect` 的部件（特效不檢查） |
| K-74 | `scripts/release/acceptance.py`、`generalization.py` 的預設輸出位置還是舊的（`output/acceptance`、`output/generalization`），執行後 `check_layout.py` 會報 `output/` 不合規範。`package_deliverables.py` 已改為 `output/v<版本>/deliverable/` | 部分解決 | 只影響重跑這兩支舊流程時 | 執行時指定輸出位置，或之後改預設值 |
| K-75 | 已採用的 See-through 補圖候選是用整理前的部件範圍做的；雖然會補回缺的可見像素與小洞，仍可能留下少量破洞（05_ 的 skirt、arm_l） | 未解決 | 這些圖層的 `layer_cleanliness` 為 FAIL | 目視判定為 fail 後會退回自動補的草稿 |
| K-76 | 部件歸屬錯誤（例如「人物 拷贝」裙襬下的一小塊小腿皮膚被分到裙子）不在雜訊清理的範圍：它連在裙子上、面積不小，量測看不出來 | 未解決 | 動畫中那塊皮膚跟著裙子動；手工成品是用角色專用的座標修的，工具沒有等價的通用規則 | 修正 `parts.json` 的範圍，或人工修補 |
| K-77 | Walk 用整隻腿（沒有膝蓋）做抬腳與擺動，Shake 沒有手部動作；表情、布料變形都沒有 | 設計限制 | 和參考影片的差距列在 `motion_vs_reference.md` 的「未涵蓋的差距」 | 拆更細的部件、加網格變形（下一版） |
| K-78 | 像素歸屬把一個部件裡面的區域歸給後面的部件：预中奖 的頭部，眼睛與嘴被歸給後髮（頭部圖層在那裡是洞）。靜止時看不出來，頭相對後髮轉動時眼嘴會留在頭髮上 | 未解決（v1.4.0 審查者發現；是否 v1.3.1 就有沒有查） | 該角色的 Happy、Walk | 修正 `parts.json`（頭部用遮罩或擴大範圍）。幾何上和「鏤空看得到後面」分不出來，所以去雜訊沒有處理 |
| K-79 | 半身三張（01～03）動畫中帽簷、肩與頭髮之間出現白縫，數值檢查（破洞、關節縫隙）都在門檻內，兩位審查者目視判不通過 | 未解決 | 01～03 的 Idle、Happy | 擴大相鄰部件在 `parts.json` 的重疊；量測門檻對細長的白縫不敏感，之後要補一項「沿部件交界的細縫」量測 |
| K-80 | 列為人工補畫的部件，草稿仍在成品動畫裡露出（人物 拷贝 與 预中奖 的 body、03 的 hair_back）：v1.4.0 不再用縮小動作把它藏起來 | 預期行為（D-92） | 補畫完成前，這些動畫不能當成品 | 補那一圈；或照報告建議降低該骨頭的幅度 |
| K-81 | Codex 內建 image_gen 補露出圈：7 次真實嘗試（03 的 hair_back 4 次、预中奖 的 body 3 次）沒有一次被採用。它會重畫整張圖，補上的內容與原圖對不齊（對齊誤差 0.19～0.61，門檻 0.10）；唯一數值通過的一次目視有手指與花束殘留 | 工具限制 | 雲端生圖目前救不了本機補不好的部件 | 本機來源鏈；仍不行則覆寫圖或人工（`docs/acceptance/v1.4.1/repair_sources.md`） |
| K-82 | 兩個部件相鄰但互不遮擋時（人物 拷贝 的前臂與琴頸），動作一拉開就露出背景；露出圈量測是 0（沒有誰擋誰），只有 `seams` 抓得到 | 未解決（以覆寫圖處理個案，D-101） | 其他角色遇到同樣的情況要改 parts.json 讓兩者重疊，或提供覆寫圖 | `seams` 的訊息會指出部件對與影格 |
| K-83 | 被遮區裡看得見的像素大多是別的顏色的裝飾時（预中奖 的 body 有 84% 是胸前花朵），邊緣延伸與 MI-GAN 會把裝飾的顏色抹進補圖 | 未解決（以覆寫圖處理個案，D-101） | 接縫色差略超過門檻而列人工 | 把裝飾拆成獨立部件，或提供覆寫圖 |
| K-84 | `package_deliverables.py` 發現 `dist/` 已有同版本的 Skill zip 就直接沿用，不檢查是否比原始碼舊；掃描絕對路徑與權重檔時不看 zip 內部 | 未解決 | 改了程式卻沒重建 zip 時，發佈包會帶到舊的安裝包 | 打包前先刪掉舊 zip 再執行 `build_skill.py` |
| K-85 | `c2s doctor` 的「Skill 安裝位置」只看預設位置，不跟 `install.ps1 -SkillRoot` 指定的位置 | 未解決（v1.5.0 Clean Install 發現） | 用 `-SkillRoot` 安裝時 doctor 誤報 | 以 `-SkillRoot` 指定的資料夾手動確認 |
| K-86 | `examples/synthetic/synth_a.parts.json` 引用 `synth_a_masks/`，但 examples 內沒有這個資料夾；第一次 run 結束碼 2（parts_errors「找不到遮罩」） | 未解決（v1.5.0 Clean Install 發現） | 用 examples 的合成角色試跑 | 以 `tests/synthetic.py` 的 `make('synth_a', <資料夾>)` 重新產生 |
| K-87 | 重跑 `c2s refine` 在部分角色（04_jester、05_）會改寫圖層與動畫 | 未解決；是否為 v1.4.1 既有行為尚未查明 | 「只檢查」的要求也可能改到輸出 | 重跑前記下 `spine/images/*.png` 的 SHA-256，回報差異 |
| K-88 | 「只改動畫幅度」後需重算露出範圍（`exposure_scope` FAIL），重算可能改到露出圈的像素 | 預期行為（露出圈跟著動作幅度） | user-requests.md (b) | 照實回報，使用者同意後再 `c2s run --resume` |
| K-89 | 合成角色的手臂與身體白縫（`seams` BLOCKED）Agent 無法自動修好：手臂遮罩與身體不重疊，要改遮罩 | 未解決 | 合成角色 Clean Install 實測 | 人工改遮罩讓相鄰部件重疊 |
