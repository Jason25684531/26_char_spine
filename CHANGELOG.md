# Changelog

## 1.5.2_v2（程式版本 1.5.2.post2，PoC，2026-12-05）

同一版的第二次交付，輸出到 `output/v1.5.2_v2/`，`output/v1.5.2/` 與分支 `v1.5.2` 不動。四個 OpenSpec change：美術圖層、資料安全、Skill／APP／速度、清理與交付。

### 美術圖層
- **空圖層不交付**：特效範圍裡的前景都歸給別的部件時，不再產生只剩幾個透明點的圖層與插槽；驗收對所有角色類別檢查空圖層。06_ 的 `fx`（整層 2 個像素）因此移除。判斷放在切圖、去掉碎屑之後：第一次的修正放在切圖前，合成測試通過，真實角色上沒生效。
- **離體區塊不論大小都進品質報告**（原本只報小於 5% 的）。緊貼另一個部件、材質也像對方的大型離體區塊改歸對方；被別的部件隔開、材質像自己的照舊保留。High Quality 重建後重新量測雜訊。碎片仍不擋發布。
- **美術計分表** `scripts/release/art_scorecard.py`：逐圖層量不透明像素、離體區塊、硬邊比例，並列審查判定，比較兩個版本。v1.5.2 的基準：103 個圖層中 1 個空圖層、28 個有離體區塊。
- **十個角色在複本上重跑、兩位審查者盲測**（Opus 與 Sonnet，不給新舊對照）。採用 3 個角色的改動，其餘 7 個維持 v1.5.2：
  - 人物 拷贝：重跑後 head、leg_l、leg_r、skirt 改變，計分表 4 項變好、0 項變壞；審查者一位判新版較好（腿上的碎片較少），一位判相同。
  - 06_：空圖層 `fx` 移除，骰子旁的金色光痕整段回到骰子層；兩位審查者都判新版較好。
  - 04_jester：籌碼 `chip` 用 Codex 產圖第 3 次通過發布關卡；兩位審查者都判新版較好（舊版被手套蓋住的地方是一塊發白的缺口）。
  - 01、02、03、人、转场2 的重跑結果不採用：03 計分表變壞 1 項；人 的圖層雜訊由通過變未通過；转场2 三項驗收由通過變未通過（v1.5.2 收尾時手動改過工作目錄，完整重跑重現不了）；01、02 圖層不變但人工補畫清單被清空（舊交付由更早的程式產生）。预中奖、05_ 重跑後圖層與 v1.5.2 逐檔相同。
- **Codex 產圖**：03 的後髮與「人」的吉他各 2 次被擋。擋下的像素在原圖看得見的範圍，任何產圖都過不了，第 3 次沒有上傳。7 次工作階段稽核都只讀了隔離資料夾的 `input.png`。
- **純度關卡沒有改規則**：逐像素重算後，「近黑補在近黑後方被誤判」在現有資料上是 0 個像素。校準發現漏報遠多於誤報（`docs/KNOWN_ISSUES.md` K-106）。
- 計分表的離體區塊有一部分是「動畫會露出的那一圈」補圖，與部件主體分開。審查者單看圖層時把它們當缺陷，所以計分表照舊算進去（K-121）。

### 資料安全
每一項都先寫失敗測試重現，再修：
- 做完的 High Quality 專案用 `--resume` 不再整個重做或被降成 Standard。
- 部件清單放在別的資料夾時，續跑看得到人工修補圖；`--regenerate` 的備份包含圖片旁的人工修補資料夾。
- 素材包清理只刪自己產生的檔，美術放在裡面的 PSD 不再被刪。
- 重新分析保留 Mesh 設定與工作目錄的動畫參數；兩邊不同時停下來，指向 `c2s update`。
- 生成圖取代人工修補圖前先備份，備份檔名帶時間。
- 在複製出來的工作目錄更新參數，不再寫回原專案的來源檔。
- APP 匯入同檔名的另一張圖改用新資料夾，不再蓋掉舊專案；APP 匯出取專案鎖。
- 沒有輸入圖時 `prepare --begin` 不扣產圖次數。
- **行為改變**：`c2s prepare --quality high` 不搭 `--replace` 時回報結束碼 2（原本靜默以 Standard 執行）。

### Skill 與 CLI
- 新指令 `c2s imagegen plan <工作目錄>`：列出該交給 Codex 產圖的部件與原因；沒有品質報告時回報尚未檢查。Skill 第 4 步改用它。
- `c2s imagegen prepare` 只接受道具與後方背層，`prepare`、`apply` 取專案鎖；每個部件 3 次上限由程式計數。**行為改變**：對手臂執行會被拒絕。
- Skill 文件刪掉重複與互相矛盾的同意規則；`SKILL.md` 行數不變。

### APP
- 開放「版本還原」「還原上一版網格」「重新補圖」（補圖來源選本機或人工替換）。人工替換先成為候選、看前後比較，再按「套用這個候選」。
- 移除「局部補圖」按鈕：它接的程式與人工替換重複，提示卻寫著沒做的 Codex 產圖。介面上不再有「尚未開放」的灰色控制項。
- 重新補圖結果與目前相同時顯示「沒有變更」，不建立新版本。High Quality 專案的進度不再停在「修復細節」。

### 速度
四項都不改演算法與門檻，實測見 `docs/acceptance/v1.5.2_v2/perf/`：
- 生成完成時寫好增量紀錄：生成後第一次套用參數 0.92 秒（同一步完整重做 21.14 秒）。真實角色上七個步驟的增量結果與完整重做相同。
- 解析快取命中時不重算衍生檢查：6 次中位 0.39 秒（v1.5.2 是 1.93 秒）。
- Mesh 輸入沒變時不重建網格：重複匯出中位 0.065 秒。
- 局部替換不重做其他部件的補圖融合；成功替換一個部件 62.4 秒（1 次）。同時修掉重拆單一部件時其他部件的候選紀錄從 metadata 消失的問題。

### 清理
- 刪除 363 個追蹤檔、23,422 行：沒有引用的量測腳本、過期的狀態與架構文件、誤入版控的舊驗收檔、v1.0 時期的報告與 294 張證據圖、沒用到的 `defusedxml` 鎖定。這些檔留在分支 `v1.5.2` 與 git 歷史。
- 刪除舊的像素歸屬路徑。**行為改變**：`C2S_OWNERSHIP=0` 不再有作用。
- 交付腳本 `assemble_v152.py` 改名 `assemble.py`，交付標籤只定義在 `LABEL`；`assemble_v151.py` 的共用函式搬入後刪除。

### 文件與交付
- 現行文件單一來源、進版控：`docs/ARCHITECTURE.md`（公開版）、`docs/ARCHITECTURE_INTERNAL.md`、`docs/USER_GUIDE.md`、`docs/USAGE.md`、`docs/CONVENTIONS.md`、`docs/ROADMAP.md`。`.gitignore` 放行 `docs/*.md`。
- 重跑交付遇到交付資料夾裡不認得的檔案會停下來，不刪；使用者附加的內容放 `output/<交付標籤>/PoC-extras/`，組裝時帶進 PoC 並分開列示。PoC 的說明文件改寫成五分鐘試用與逐項說明。
- 官方 Viewer 擷取認得平放的檔案結構。
- 目錄規範認得交付標籤（`v1.5.2_v2`）與交付項目。
- 逐元件授權稽核表：`docs/acceptance/v1.5.2_v2/licenses_audit.md`。

### 定版前的審查修正
`/openspec-verify-change` 與 `/ponytail:ponytail-review` 找到的問題，每項先寫失敗測試再修：
- 產圖 3 次上限在換過圖或流程自動重開本機來源後不再歸零；換過圖的部件也能附理由重開。
- 舊專案的空 `fx` 在局部替換或重拆單一部件時維持原狀，不再變成圖層在、資料不在的孤兒；只有完整拆圖才移除。
- 重新分析時寫下動畫參數的同步基準：只在正式檔改了速度，不再被誤判成兩邊衝突。
- 人工修補圖的時間戳備份每個部件只留最新 5 份。
- 舊專案的原圖搬走後，APP 匯入同檔名的新圖不再沿用舊資料夾。
- 計分表的空圖層改用產品的定義（結果不變）。
- 素材包資料夾仍在 APP 交易範圍內（v1.5.2 既有）列為 K-122。

### 定版前的審查修正
`/openspec-verify-change` 與 `/ponytail:ponytail-review` 找到的問題，每項先寫失敗測試再修：
- 產圖 3 次上限在換過圖或流程自動重開本機來源後不再歸零；換過圖的部件也能附理由重開。
- 舊專案的空 `fx` 在局部替換或重拆單一部件時維持原狀，不再變成圖層在、資料不在的孤兒；只有完整拆圖才移除。
- 重新分析時寫下動畫參數的同步基準：只在正式檔改了速度，不再被誤判成兩邊衝突。
- 人工修補圖的時間戳備份每個部件只留最新 5 份。
- 舊專案的原圖搬走後，APP 匯入同檔名的新圖不再沿用舊資料夾。
- 計分表的空圖層改用產品的定義（結果不變）。
- 素材包資料夾仍在 APP 交易範圍內（v1.5.2 既有）列為 K-122。

### 沒做的事
寫在 `docs/KNOWN_ISSUES.md` 的 v1.5.2_v2 一節（K-104 起）：內部交界柔邊、分割模型、補圖內容品質、Walk 接地、IK、APP 接 Codex 產圖、幅度沒算過時的融合時間、取消長工作、AI 工具偵測逾時、帳號名稱超出字碼頁時的 Java 路徑。面試簡報沿用 v1.5.2 版，沒有更新。

## 1.5.2 PoC（PoC RC）

### Happy 手臂脫節與清理（2026-12-04 下午）
- **Happy 手部擺動過大、手臂與身體脫節**：接觸約束用「手臂與道具重疊區的重心」到關節的距離當力臂。重心剛好落在關節上時（「人」的右手只差 4 px）約束幾乎失效，撥弦照模板甩到 127°。力臂改成重心距離加上與重疊區同面積的圓半徑。另外，雙手抱著的道具自己轉動會把肩膀拖離身體（「人物 拷贝」肩膀移動約 27.6 px），現在道具的旋轉也受肩膀位移限制。門檻 `CONTACT_TOL` 沒有改。實測：「人」右手 63.5°→9.8°，「人物 拷贝」吉他 8.0°→2.5°。
- **APP**：「開啟資料夾」在交付資料夾已產生時直接開 `deliver`，使用者不必在中間檔裡找成果。
- **清理**：刪掉 `assistant_evidence.py` 兩個只剩測試在呼叫的函式；`check_layout.py` 在中文主控台不再因為印不出的字元中斷；測試字串的非法跳脫字元改正。
- 已知待優化：工作目錄的中間檔仍和 `deliver` 放在同一層，要收進隱藏子資料夾需要改路徑解析與 Skill 文件；重疊區半徑是估計值，細長的重疊區可能低估。

### 收尾審查與最後一次身體部位實驗（2026-12-04）
- **純度檢查補上邊界漏洞**：12/03 晚的材質判斷取樣到部件邊緣。歸屬圖沿邊多收 1 px 鄰居的顏色時，鄰居的顏色會被當成自己的材質，把整張臉照抄進後髮也不報。改成只取內縮 2 px 的樣本，這種情況回到 `foreign←head`。12/03 過關的後髮候選與今天的手臂候選在新複本上重跑，仍然通過。
- **Codex 產圖的對位**：原圖整張 alpha 只有 251 左右的角色（04_jester）原本沒有像素可對位，`c2s imagegen apply` 直接報錯。對位改用 alpha 250 以上的像素。
- **Skill**：上傳前先告訴使用者是哪幾個部件，使用者說不要上傳就跳過產圖。舊的整張圖產圖流程不在全面授權範圍內，要另外同意。`layer_purity` 的 `review` 也會觸發產圖。資料夾裡有 `src/character_to_spine` 就停止，不再要求同時有 `.git`。步驟編號跟上新流程（`c2s run` 的提示、`user-requests.md`）。
- **APP**：訊息裡縮短路徑時不再把兩個路徑之間的文字吃掉。
- **交付腳本**：把 APP 搬進 PoC 的那一步也改用會重試的改名。
- **實驗（測試複本，交付版角色沒動）**：「人」的右手臂 `arm_r` 用 Codex 產圖，第 1 次就通過發布關卡；只有 `arm_r` 的雜湊改變，完整驗收沒有項目從 PASS 退步，`arm_r` 從人工補畫清單移出。兩位盲測審查者都判候選比現行版好，但單獨看仍待優化（鋸齒缺口、小破洞）。裙子用既有候選仍被擋（`foreign←guitar` 92 px，另兩項 `review` 是現行圖層本來就有的）；兩位審查者同樣判候選較好。04_jester 的右手臂在對位修正後進到關卡，被 `protected` 擋下。
- 已知待優化：身體部位的產圖規則沒有放寬，仍只有道具與後方頭髮自動產圖，手臂只有 1 個過關樣本；`c2s imagegen prepare` 不檢查部件角色，也不取專案鎖；`BUILD_MANIFEST.json` 把十個角色的官方 Viewer 擷取列為缺，實際檔案在 `Acceptance/viewer/`（組裝腳本找的是舊版資料夾結構，而且擷取的長度不符合單圈長度檢查）；02_cat_girl、人物 拷贝、05_ 沒有 `quality_report.json`。

### Codex 產圖整合（2026-12-03 晚）
- **Codex 產圖換得上去**：純度檢查原本把「深色後髮補在深色臉部彩繪後方」判成 `foreign←head`（上午 694 px，下午 1,084 px），所以產圖都被擋下。附近顏色分不出歸屬時，改看部件自己的材質，這種誤判降到 0；把遮擋者整塊照抄進補圖區仍會被擋。實測（測試複本，交付版角色沒動）：「人物 拷贝」的 `hair_back` 新 Codex 候選通過發布關卡並換上，126 秒，只有 `hair_back` 的雜湊改變，其他 12 個圖層不變。
- **透空的縫保持透明**：融合時，原圖本來就透空的縫（例如捲髮之間）不再補成白色或灰色。
- **Skill 一律產圖**：使用者全面授權。所有角色的道具與後方頭髮，本機補不好、或 `layer_purity` 有 `foreign`／`overfill` 時，一律走 Codex 產圖；手臂、身體、頭、腿、裙子不產圖。Agent 在原始碼 repo 內啟動時停止，請使用者改從 repo 外啟動；repo 根目錄新增 `AGENTS.md`、`CLAUDE.md`。`c2s consent` 要在第一次 `c2s run` 之後才能執行，太早執行時給中文提示。
- **APP**：High Quality 專案按「重新拆圖」只改指定部件；訊息裡含空白的路徑不再被截斷。
- **交付**：`scripts/release/deliver.py` 與 `assemble_v152.py` 改名時遇到防毒或檔案監看鎖住剛寫好的檔案（專案資料夾內實測約 5 秒）會等它放手再試；原本組裝交付物連續兩次在這裡失敗。
- **Poisson 融合實驗**：比較 OpenCV seamlessClone 三種設定，盲測審查判定沒有實質改善，不整合。
- 已知待優化：換上的後髮沿頭部輪廓有一條斜接縫，初始姿勢下被頭擋住，動畫中沒有確認；APP 對 High Quality 專案仍顯示「修復細節」未完成；不用 Codex 的本機補圖品質不變。

### 面試前收斂（2026-12-03）
- **指令只動它說要動的東西**：`c2s prepare --replace` 在 High Quality 專案上只換指定部件，其他圖層逐檔不變（原本會重做全部）；`c2s refine` 沒帶 `--motion` 時沿用專案現有的動畫，不再只剩 happy；`c2s viewer sync --restore` 之後匯出的是還原後的版本。新增 `tests/test_only_what_it_says.py` 用雜湊鎖住「其他檔不變」。
- **Mesh 全角色面數上限改成 3,000**（原 10,000）。舊專案存了更大的值時照 3,000 做並說明。
- **Codex 產圖補單一部件（預覽功能）**：`c2s imagegen prepare / run / apply`。只把單一部件、要補的地方塗洋紅的一張圖放進隔離資料夾交給 Codex 內建產圖，本機對位融合後走原本的發布關卡。資料夾在專案或 git 裡、或多放了其他檔，程式拒絕執行。實測兩個部件都產得出圖，也都被發布關卡擋下，沒有換上：自動換上的品質待優化。
- **APP 鎖住四個尚未開放的功能**：局部補圖、重新補圖、版本還原、人工替換顯示為灰色，滑鼠移上去說明預計功能。對應的 `c2s` 指令不受影響。
- **清理**：刪除 8 支上一版專用的腳本與只測它們的測試；新增 `scripts/release/deliver.py`，一次組出並核對三份交付物。
- 已知待優化：High Quality 專案在 APP 按「重新拆圖」仍會重寫全部部件；`c2s review --verdict fail` 記到目前採用中的那一筆；純度檢查對「補在深色部件後方的深色像素」會誤判。

### APP 更新（補圖來源、AI 模型、版面）
- **拿掉「進階 AI」補圖來源**：APP 沒有接上雲端產圖，這個選項一直是灰色、按不了，還帶著「進階 AI 無法使用」的提示。局部補圖的來源只剩本機與人工替換，兩者行為不變。`service.advanced_ai` 一併移除；核心與 CLI 的雲端產圖匯入（`gen_repair`）不受影響。
- **AI 模型改成下拉選單**：「AI 設定」的模型欄改成可輸入的下拉選單，第一項是「預設（由該 AI 決定）」。選 Codex 時列出 Codex 存在本機的模型目錄（`models_cache.json`，只列 `visibility` 為 `list` 的，不連網、不啟動模型）；選 Claude Code 時列出 `claude --help` 寫的別名 fable、opus、sonnet（Claude Code 沒有不花額度就列出模型的指令）。清單以外的名稱照樣可以輸入，已存的值不在清單裡也照樣顯示。「自動選擇」一律用各 AI 的預設模型，不再把同一個模型名稱同時交給兩家。
- **主視窗各區塊可以拖拉**：左右兩側、預覽與部件清單、上方工作區與下方狀態列之間都有分隔條，各區塊有最小尺寸、拖不到看不見。品質檢查結果與錯誤原因改在狀態列區塊內捲動，原本結果一多會把預覽擠到剩 58 像素高（離屏實測，1440×900）。分隔條位置在關閉時存進設定檔，下次開啟還原；設定檔的版面壞掉或版本不合時用預設版面。
- **品質檢查找到的問題改稱「待優化」**：品質檢查跑完、找到可以改善的地方時，結果顯示橘色的「待優化」（只有缺工具時是「待處理」），不再是紅色的「失敗」，也不顯示「重試」；狀態列區塊開頭寫「待優化 N 項、待處理 N 項」，每一項附「建議：」，部件說明多一行建議做法。工作當掉、逾時、被擋下仍是紅色的「失敗」與原因。`驗收摘要.md` 第一段改寫「待優化 N 項」並在每一項後面寫下一步，不再寫「未通過」。Skill 的回報改成結論先行、一張最多 5 列的表、檔案位置一行，不寫交付判定。只改給人看的字：`validation_report.json`、`c2s` 的 JSON 輸出與結束碼不變。

### 最終輪（像素歸屬、人工修補保護、Mesh、Skill 安全）
- **五官留在頭部**：後方背層（後髮）拿到的區塊若被前方部件整圈圍住、又在該部件自己的圖層範圍內，改歸前方部件；高品質重建的歸屬精修不再把它搬回去。位於頭之上的部件（前髮、手、飾品）不受影響。
- **人工修補不被蓋回**：人工修補過的部件重建時只寫入這次移進來的像素，人工擦掉或改過的像素不再被原圖蓋回；修補狀態與來源紀錄保留。搬入像素全被撤回的部件不重寫圖層。
- **局部替換被擋下會還原**：`c2s prepare --replace` 被純度檢查擋下或中途失敗時，來源旁的人工修補資料夾（`<圖名>.overrides/`）回到呼叫前的狀態。
- **Mesh 在圖層定案後才建立**：網格改在輸出前依最後的圖層建立並處理翻面；Mesh 開著做完整重跑或在 Assistant 同批套用滑桿與網格，不再出現落在透明區或翻面的三角形。`mesh.configure` 失敗時專案回到原狀。`c2s mesh --part 名稱=密度` 只給密度時不強制把部件變成 mesh。
- **Skill 只執行可信位置的 `c2s`**：`C2S_CLI`、安裝程式登記的 `cli.json`、交付資料夾固定位置的可攜版；不再掃上層資料夾。安裝路徑含中文時也讀得到登記檔。
- **防誤重生看工作狀態與既有成果**：有圖層、部件資料或骨架就算已有成果；完成的專案不再被說成「上次中斷」。
- **內容沒變就不重寫**：調一個動畫參數後更新，寫入的檔案由 47 個降到 8 個（實測，01_magician 副本；耗時沒有變快）。
- **Skill 備份**：不含 `.venv`，只保留最近 5 份。發布包稽核展開不了安裝檔時不算通過。
- 工具：`scripts/dev/build_interview_deck.py`（面試簡報 PPTX／PDF）、`scripts/dev/workdir_io_probe.py`（工作目錄讀寫盤點與寫入量量測）、`scripts/release/interview_final.py`（面試成果資料夾）。
- 已知限制：獨立部件的美術品質沒有全面通過目視，複雜遮擋區仍需人工補畫；沒有原生 `.spine` 專案；軟體授權系統沒有做。

### Skill 路由與 CLI 契約
- **`c2s run` 不再覆寫已有成果**：工作目錄已有 `spine/character.json` 時，沒有 `--resume` 就拒絕（`status: refused`，不改任何檔案），並在 `commands` 列出各操作的固定指令：調參數 `c2s update`、補圖 `c2s prepare --replace`、檢查 `c2s check`、還原 `c2s viewer sync --restore`、匯出 `c2s export`、Mesh `c2s mesh`。`--resume` 只接續沒做完的專案（中斷，或 `c2s prepare` 換圖後刪了驗收報告）；已完整的專案輸入沒變時全部跳過，有階段要重做時拒絕。
- **`--regenerate`**：明確允許改寫，先把現有成果複製到工作目錄的 `backups/<時間>/`；搭配 `--resume` 時沒變的階段照樣跳過（加動作、改 parts.json 用這個）。Assistant 的一鍵生成不受影響。
- **Skill 改為輕量版**：不再附核心的 wheel、不再自建執行環境。`scripts/c2s.py` 依序找 `C2S_CLI`、安裝程式登記的 `%LOCALAPPDATA%\character-to-spine\cli.json`、可攜版的 `c2s.exe`，版本與 Skill 不同就不執行並說明兩個版本；找不到時說明要先安裝 APP 或可攜版。
- **`install.ps1` 先備份**：更新前把目的地既有的 Skill 整個複製到 `%LOCALAPPDATA%\character-to-spine\skill-backups\<時間>\`，`-Restore` 還原；不刪除既有 Skill 資料夾裡的 `.venv`。移除 `-SkipRuntime`。
- **SKILL.md**：日常操作改成每種操作一條固定指令（新角色、調參數、Mesh、只修一個部件、品質檢查、還原、匯出）；`--quality high` 已接上。

### 快取
- **解析快取按需載入**：See-through 圖層第一次縮放回原圖座標後存回快取（附 SHA-256，損毀就重算），之後不再逐層解碼；命中快取時不查 GPU。實測（兩個 seed、35 層，n=1，機器同時有其他工作）：12.06 → 1.29 秒，結果逐位元相同。
- **補圖快取**：幅度 1.2 → 1.4 → 1.2 第三次不補圖、圖層改變不沿用、超過上限先淘汰最久沒用的，三項都有測試。v1.5.1 效能報告裡的一次未命中來自量測腳本（兩個腳本以不同模組名稱替換補圖函式，快取鍵跟著不同），不是快取只記一個值。

## 1.5.1 Final Consolidation

### 已完成
- **規格進版控**：`openspec/` 的主規格、變更提案、設計與工項納入版控，29 份主規格補齊用途並通過 strict 驗證。
- **Viewer 自動化只用隔離桌面**：刪除把前景還回去的做法與 `C2S_VIEWER_BACKGROUND`、`C2S_VIEWER_DESKTOP`。測試與擷取只把 Viewer 開在隔離桌面（預設 `c2s_test`），使用者桌面不會出現 Viewer、不被搶前景。擷取腳本啟動的 Viewer 放進 Job Object，裡面只有本程式啟動的行程，腳本被強制結束時跟著結束。
- **Viewer 工作階段認身分**：紀錄加 `managed`。沿用、狀態與 `c2s viewer close` 只認本程式在使用者桌面開、看得到視窗的 Viewer，不碰使用者自己開的。`sync` 對隔離桌面的 Viewer 回 `not_running` 並附 `desktop`、`pid`。行程結束或 PID 被重用時，下次 `sync`、`open`、`close` 清除紀錄。`c2s viewer open` 在行程結束或 30 秒等不到視窗時回 FAIL。
- **`c2s update` 三方比較**：以上次同步的值為基準逐參數比較，只有一邊改的直接採用；兩邊都改了同一個參數且值不同才停下來（結束碼 2），訊息只列衝突的鍵。`--keep-workdir` 只決定衝突的鍵，`--from-source` 全部照正式檔。
- **`c2s update --reset 動畫.鍵 ...` 與 `--reset --all`**：把參數清回預設；只寫 `--reset`、只寫 `--all` 或兩者都給會被拒絕。
- **`c2s repair-log` 認得舊格式**：`list` 標出每筆的格式（`c2s`、`art_notes`），認不得的紀錄回報檔案與第幾筆、結束碼 1；`list`、`allowed` 唯讀，不寫錯誤紀錄。
- **不壓縮交付**：`assemble_v151.py --layout human-acceptance` 組出不含 `.zip` 的人工驗收資料夾（見 README）。
- **程式不含專案外的絕對路徑**：程式與現行文件只用專案相對路徑或 `%LOCALAPPDATA%` 這類環境變數。

### 進行中（尚未併入）
- **多來源純度 Gate**：foreign、overfill、review 三類問題的檢查與擋下發布。目前只併入角色檢視圖與缺陷盤點的量測腳本，Gate 本身還沒併入。
- **`--quality high`**：`c2s run`、`c2s prepare` 的 `--quality standard|high`（預設 standard）。high 的處理已在 v1.5.2 接上（完整部件輪廓、遮擋處走候選階梯）。

## 1.5.1 — 桌面 Assistant 與 Skill 同一版核心

### 給使用者的改變
- **桌面程式 Character-to-Spine Assistant（Windows）**：開啟或匯入角色、在官方 Skeleton Viewer 3.8.99 即時預覽、用滑桿調整動畫參數、只替換一個部件、版本還原、品質檢查、匯出。安裝檔 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`（每使用者安裝，不需要管理員，不需要 Python）與可攜版 zip。Skill 安裝包改名為 `character-to-spine-v1.5.1.zip`，兩者是同一版核心。
- **一次套用多個參數**：速度、幅度、頭髮擺動、彈性可以一次改好再套用；只產生一個新版本，Viewer 只重新載入一次，Viewer 視窗不重開。
- **更新變快**：只改速度時不重算圖片與露出範圍；沒有改到的階段沿用上一次的結果。
  - 實測（角色「人物 拷贝」，中位數，同一台電腦前後交錯量測）：只改速度 107.7 秒 → 1.05 秒；幅度調回算過的值 99.2 秒 → 2.94 秒；幅度調到沒算過的值 102.1 秒 → 44.4 秒（補圖要重算）；完整生成 282.6 秒 → 240.0 秒。
  - Skill 也走同一條快速路徑：改好圖片旁 parts.json 的 `motion_overrides` 後執行 `c2s update --viewer`。它不做品質修正與驗收，交付前仍要 `c2s run … --resume`。
  - 懷疑結果沒更新時，`c2s run … --no-cache` 讓每個階段都重做。
- **只修一個部件**：`c2s prepare --replace <部件>=<圖>`（Assistant 的「替換部件」）只改寫這個部件，其他部件的圖檔不變。會因此露出空白的相鄰部件列在結果裡，由你決定要不要一併更新（`--expand`／「一併更新相鄰部件」）。
- **共用專案鎖**：同一個角色同時只能有一個寫入者。Assistant 正在處理時，`c2s` 的寫入指令回報 BLOCKED（結束碼 4），不會改到任何檔案；反過來也一樣。不同角色互不影響。
- **唯讀檢查**：新指令 `c2s check`（Assistant 的「品質檢查」）只看不改；加 `--part`／`--motion` 是只看部分範圍的快速檢查。
- **精簡的交付資料夾**：`c2s export --to <資料夾>`、Assistant 的「匯出」與 `c2s run` 的結尾都產生同一種資料夾，只有 `spine/`、`layers/`、`preview/`、原圖、總覽圖與一份白話的 `驗收摘要.md`。
- **動畫參數**：`motion_overrides.<動作>.speed`（0.5～2.0）只改播放速度；幅度、各部位倍率與 `squash` 照舊。
- **Walk**：原地踏步加上重心左右移、身體傾斜，頭髮與裙擺跟著晚一點擺。人工驗收時四個角色的兩腳落地高度不一致，未通過（見已知限制）。
- **AI 設定**（Assistant）：可選 Claude Code、Codex 或自動，設定逾時與重試次數。第一次把角色圖交給 Claude Code／Codex 前會詢問，不同意就不送；同一張圖的解析結果會快取，不重複呼叫。
- **一鍵生成可以取消**：在階段之間取消，已完成的階段保留。
- **安裝**：Assistant 安裝資料夾附第三方授權全文（`licenses\`：LGPLv3、GPLv3、Python 與各套件）；從開始功能表啟動時，新專案預設建在「文件\Character-to-Spine」；解除安裝不刪使用者的專案。Assistant 呼叫外部程式（Claude Code、Codex、Java、git）時不再跳出黑色命令列視窗。

### 移除
- `--spine-version`：只輸出 Spine 3.8.99，不再需要指定。
- `c2s export --format`：只有一種格式。
- 既有專案與既有的日常指令照常可用。

### 修正
- Viewer 同步：多頁 Atlas 還原、精確檔名比對、含空白的路徑、同步歷史上限、先驗證再發佈、JSON 原子寫入；發佈中途被終止後重新開啟時回到完整的上一版。
- 專案鎖改由作業系統管理，程式結束（含被強制結束）就釋放。
- 曲線細分上限改為層數，與動畫速度無關。

### 已知限制
- 沒有網格變形（Mesh）、IK 與表情。
- 原生 `.spine` 專案需要 Spine 3.8 授權；本機只有試用版，維持 BLOCKED。
- 原圖是跳在半空中的姿勢時，Walk 會變成原地小跳步。
- Walk 在四個角色上兩腳落地高度不一致，人工驗收未通過。

### 驗收
- 見交付資料夾的 `ACCEPTANCE_REPORT.md`。

## 1.5.0（2026-11-30）— Spine 3.8.99 輸出、官方 Skeleton Viewer 即時預覽、自主驗收

### 變更（BREAKING）
- **正式輸出改為 Spine 3.8.99 JSON**：`--spine-version` 預設 `3.8.99`，只接受 3.8.x，傳入 4.x 會被拒絕。rotate 鍵名 `angle`、正規化曲線；x／y 無法共用一條曲線的區段在匯出時細分，不改成線性，`rig.json`、`animations.json` 與圖片不變。Spine 4.3 輸出不再維護，只保留在 v1.4.1。

### 新增
- **Atlas**：`c2s export` 一併產生 `spine/character.atlas` 與 `spine/character.png`（不旋轉、不裁邊），`spine/images/` 原始 PNG 逐位元不變。
- **官方 Skeleton Viewer 3.8.99**：`c2s viewer open|sync|validate|close`（`sync --restore` 回到上一版）、`c2s run … --viewer`。同步先在暫存區驗證，通過才發佈，失敗自動回復；需要重開 Viewer 才生效的情況標為 fallback。結束碼 0 PASS、1 FAIL、2 BLOCKED；沒有 Java 或 Viewer 時 `run --viewer` 其餘流程照常完成，Viewer 步驟 BLOCKED。
- **`c2s doctor`**：新增「Java」與「Skeleton Viewer」兩項（缺少 BLOCKED 並附安裝指令；jar 雜湊不符 FAIL）。
- **`install.ps1 -Viewer`／`-ViewerJar <路徑>`**：從官方下載 Skeleton Viewer 3.8.99 jar（核對 SHA-256）；機器沒有可用 Java 時下載 Temurin 17 JRE（版本與 SHA-256 釘選）。放在 `%LOCALAPPDATA%\character-to-spine\viewer`、`java`，不改 PATH、不需要系統管理員；`-Uninstall` 一併移除。兩者都不放進發佈包。
- **Skill**：自主流程（理解需求 → 檢查環境與既有資產 → 生成或局部修改 → 3.8.99 JSON → Atlas → 開啟／同步 Viewer → 品質檢查 → 定位修正重驗 → 交付）；`references/user-requests.md` 加入四類自然語言操作的指令順序；新增 `references/viewer.md`；`references/qa-checklist.md` 加入四層驗收（Technical／Animation／Visual／Integration）與 PASS／FAIL／BLOCKED／NOT_TESTED 定義；`scripts/summary.py` 回報 Viewer 狀態。Claude Code 與 Codex 共用同一份。
- **發佈**：`Character-to-Spine-v1.5.0.zip`，每個角色含 `character.json`、`character.atlas`、`character.png`、`images/`、`validation_report.json` 與 Viewer 證據；附 `CHANGELOG.md`、`LICENSES.md`、`SHA256SUMS.txt`。`release_gate.py` 掃描發佈包：不得有第三方 `.jar`（本專案取樣器除外）、金鑰樣式字串、開發機絕對路徑。

### 驗收
- 見 `docs/acceptance/v1.5.0/ACCEPTANCE_REPORT.md`。

### 已知限制
- Spine Editor 的 `.spine` 匯入、儲存、編輯仍為 BLOCKED（只有試用版）。

## 1.4.1（2026-11-30，候選版本）— 品質補強、補圖備援、活潑感、Skill 正規化、發佈包

### 新增
- **部件交界細縫**（`quality.seams`、驗收項目 `seams`，D-98）：在最長邊 1024 的畫面逐格量初始姿勢相接的任兩個部件之間新出現、透出背景的細縫，回報部件對、動畫與時間點，標出細縫的影格在 `quality/seams/`。門檻 0.15，依 v1.4.0 審查者指出白縫的影格校準（`docs/acceptance/v1.4.1/seam_calibration.md`）。工具：`scripts/dev/seam_survey.py`。
- **逐動作的驗收結論**：`validation_report.json` 新增 `animations`（每段動畫的 status 與 reasons：未解決的異常、露出的待人工部件、細縫、補圖後被改過、腳下沉）。某段沒過不影響其他段；整體 `status` 仍取所有檢查中最差的一項。
- **部件內被後方部件佔據的封閉區域警告**：`metadata.json` 的 `enclosed_behind`、`repair_tasks.md` 的待確認清單、`validation_report.json` 的 `warnings`。只提示、不改歸屬，也不影響 PASS／FAIL。

### 變更
- 露出計算的畫面由預覽的最長邊 480 提高到 1024（`exposure.MAX_SIDE`），改成外層跑影格、內層由前往後累積，記憶體不隨影格數成長；相同解析度下結果與 1.4.0 逐像素相同。
- 重跑 prepare 不再刪掉上一次 expose 算出的露出圈（`masks/<部件>.exposed.png`）：連續兩次匯入同一張生成圖時，第二次原本會改用整個被遮區判定。
- `skill-v1-4-0-exposure-driven-pipeline` 中沒有實作的三項要求改寫成 v1.4.0 的實際行為，未做的部分由本版承接。

- **補圖來源鏈與本機補圖模型**（D-99）：邊緣延伸 → See-through 圈內 → 成對鏡射 → MI-GAN（MIT，`install.ps1 -Inpaint`）→ Codex 生圖 → 人工。每個部件試過的來源記在 `metadata.json` 的 `exposed.sources`。
- **頭部擠壓伸展**：Happy 2.5～3.5%、Idle 1%，`motion_overrides.squash` 可調，0 關閉。
- **Skill 正規化**：`SKILL.md` 100 行以內，細節移到 `references/`；`scripts/summary.py` 讀出成品摘要；`references/qa-checklist.md` 供獨立 Subagent 驗收。
- 工具：`scripts/dev/repair_sources.py`、`own_color_fill.py`、`showcase.py`、`seam_survey.py`、`version_gallery.py`；`package_deliverables.py` 改為產生 `Character-to-Spine-Deliverables-v<版本>/`。
- 文件：迭代報告與交付報告（Markdown＋PDF，`docs/reference/`）、`README.md` 重寫、`docs/acceptance/v1.4.1/`。

### 修正
- 雲端生圖用完次數不再蓋掉本機已補過關的露出圈；雲端次數不再被本機 See-through 的嘗試吃掉（`exhausted` 也改以雲端次數判定）；交給生成工具的局部輸入圖只留部件本身（D-100）。
- `--replace` 取代生成圖時，先前的嘗試紀錄移到 `provenance.json` 的 `replaced_history`，不再刪除。
- 本機補圖模型逾時或無法啟動時視為該來源失敗，補圖鏈接著試下一個（原本會讓整個 expose 中斷）。
- 發佈包 `STATUS.md` 的逐動作說明欄原本永遠是空的。

### 素材
- 七張目標圖的 `parts.json` 修正（`docs/acceptance/v1.4.1/parts_changes.md`）；三個部件使用程式產生的覆寫圖（D-101）。

### 驗收
- 數值：七張目標圖 18 段動畫逐動作結論全部 PASS；完整回歸 495 passed。
- 盲審：兩位審查者都判通過的是 7／18（v1.4.0 為 4／18），**未全數通過**；03_cyber_gambler 三輪修正後仍不通過。
- Codex 內建 image_gen 真實呼叫 7 次，0 次採用（K-81）。
- 見 `docs/acceptance/v1.4.1/ACCEPTANCE_REPORT.md`。

### 未做
- Codex 與 Claude Code 各以一句話從頭跑完一張圖的實測；原生 `.spine` 驗證；表情、關節、網格變形。

## 1.4.0（2026-11-29）— 只補動畫會露出的那一圈、圖層去雜訊、Walk／Shake（候選版本）

### 新增
- **露出範圍補圖**（`exposure.py`、`c2s expose`、流程新階段 `expose`）：逐格算出每個部件在交付動畫中實際露出的像素，圖層只留「原圖看得見的像素＋露出圈」，其餘透明。`masks/<部件>.exposed.png`、`expose/draft/`。
- **`exposure_scope` 驗收項目**：補圖之後動畫或圖層順序改過就判 FAIL，要求重算。
- **圖層去雜訊**（`cleanliness.py`、`layer_cleanliness` 驗收項目）：零碎小島歸給看得見的鄰居、部件範圍裡被前方部件蓋住的小洞補進範圍、緊貼前方部件的邊緣染色換回自己的顏色；四項量測有凍結門檻。
- **Walk、Shake 動作**；`--motion` 可用逗號指定多個（`--motion happy,walk`）。半身角色回報不適用。
- **生成工具用不了不計次數**：`c2s prepare --unavailable <部件> --reason`。匯入生成圖時只判露出圈；`gen_inputs/` 只標露出圈。
- 人工補畫素材包的範圍改為露出圈；`repair_tasks.md` 與 `manual/<部件>/README.md` 寫明補圖適用的動畫。
- 列人工時附上「把某根骨頭的幅度降到約 ×N 就不會露出」供參考（不套用）。
- 工具：`scripts/release/check_layout.py`（目錄與命名規範）、`scripts/dev/motion_compare.py`（成品動畫對參考影片）、`scripts/dev/noise_survey.py`、`scripts/dev/manual_compare.py`（新舊規則並列）、`scripts/dev/md_to_pdf.py`。
- 文件：`docs/USAGE.md`、`docs/CONVENTIONS.md`、`docs/reference/Character-to-Spine_Iteration_Report.md`（含 PDF）、`docs/motion/reference_ranges.json`。

### 變更
- **驗收規則（使用者同意，D-90）**：被遮面積超過 35% 不再直接列人工，改看露出圈補得好不好。人工部件數因此下降是換了規則，報告並列舊規則的數字。
- **露出的補圖不再靠縮小動作處理**（D-92）：動作幅度維持設計值；補不好就列人工。
- Happy 的頭髮關鍵影格整組延後 0.08 秒（原本比頭早，和參考影片相反）。
- `scripts/` 分為 `release/` 與 `dev/`；`v131_batch.py` 改名 `batch.py`（每張圖可指定動作）、`v131_compare.py` 改寫為 `manual_compare.py`。
- `.gitignore` 不再忽略 `docs/`、`openspec/`、`examples/`（D-96）。四份說明 PDF 移到 `docs/reference/`。
- `README.md` 依現行流程重寫。

### 移除
- 沒有引用的腳本：`ownership_sheet`、`part_status`、`refpic_motion`、`refpic_sheet`、`refpic_summary`、`seethrough_sheet`、`v130_package`、`v130_overview`、`v130_batch`（與其測試）、`v12_compare`、`rejudge`、`repair_experiment`、`zoom_part`、`qa_slides`、`review_sheet`。

### 未做
- 備援 B1（成對部件鏡射）、B2（本機補圖模型，授權未確認，D-95）。
- 網格變形、眨眼與表情、手肘手腕膝蓋關節。
- 原生 `.spine` 驗證（仍需完整版 Spine）。

### 驗收
- 見 `docs/acceptance/v1.4.0/ACCEPTANCE_REPORT.md`。

## 1.3.1（2026-11-29）— 拆補圖品質：像素歸屬（候選版本）

### 新增
- **像素歸屬（Ownership Map）**（`ownership.py`）：每個前景像素歸一個部件或 Unknown、帶可信度；Visible／Amodal／Repair 三張遮罩保留 alpha，寫在 `masks/`。多邊形只當提示，不影響完整輪廓。左右成對部件共用圖層、依位置分（K-59）。
- **材質檢查**（`material.py`）：改判像素與補圖候選都要符合部件材質；新策略 `seethrough-material`（只換抄自遮擋物的顏色）。
- **同角色參考圖對位**（`reference.py`、`--reference`）：相似變換，原貌／輪廓／材質三項驗收，不連網。
- **人工補畫素材包**（`manual_kit.py`、`manual/<部件>/`）。
- **快取診斷**（`scripts/dev/diagnose_candidates.py`）：顏色、結構、材質、輪廓四類證據。
- **資源檢查與單 seed 優先**：記憶體不足不啟動分解（`ResourceShort`）；`scripts/release/batch.py` 依試點結論啟動各類別、延後重試、三次 BLOCKED、可續跑。
- **工項清單**（`scripts/release/checklist.py`）與保護測試（`tests/test_guardrails.py`：凍結門檻、動畫幅度、角色專用規則）。
- `docs/ROADMAP.md`：拆補圖品質最優先；暫停 Web UI 與新動畫。

### 變更
- 沒採用圖層候選的部件，補圖範圍退回 v1.2.1 的定義（D-84）。
- v1.3.0 的 `reassign`／`owners`／`extend` 保留（取代證明只部分成立），`C2S_OWNERSHIP=0` 回到舊路徑。

### 驗收
- 面試四張人工補畫部件合計 ≤ 6：**FAIL**（見 `docs/acceptance/v1.3.1/ACCEPTANCE_REPORT.md`）。

## 1.2.1（2026-11-28）— Quality Fix + 自主修正 + Spine Bridge 預研

### 新增
- **自主修正循環寫進程式**：`c2s prepare --begin`（生成前登記，中斷也算一次）、`--reopen <部件> --reason`（用盡後需附理由才能重開）、`--rollback`（回到上一個通過的成果）、`--strategy`；未通過時回傳下一個策略（`mask` → `mask-local` → `reference`），同一部件不重複建議。
- **目視判定是狀態的一部分**：`c2s review <部件> --verdict pass|fail|unsure --note --by`；`prepare` 為每個生成式補圖輸出 `visual_review/<部件>.png`；`validate` 新增 `visual_review`（未判定 NOT_TESTED、不確定 BLOCKED）；`fail` 會撤回補圖並計次。
- **來源指紋**：每次匯入記錄 SHA-256，並在 `$CODEX_HOME/generated_images` 找相同檔案；找不到標「來源未驗證」。同一檔案重複匯入只算一次。
- **退步保護**：新的通過結果比目前採用的差時不取代。
- **部件邊界貼齊**（`refine_mask.py`，D-65）與下層縫隙偵測（`underlay_gaps`，D-66）。
- **中斷續跑**：`c2s run --resume`（D-67）；`scripts/release/run_tests.py` 分批測試、檢查點、續跑、記憶體下限。
- **動畫壓力量測**（Layer 3）：`validate` 直接量交付的 Spine JSON 的腳下沉與循環接縫跳動，超過門檻為 FAIL。
- **Spine Bridge 原型**：`c2s doctor`、`c2s spine import|open|sync`（匯入另存新版本、單一部件 PNG 原子替換並保留上一版）。Spine 偵測加入 Windows 安裝登錄。
- **安裝**：`install.ps1`（檢查依賴、安裝 Skill 到 `~/.agents/skills`／`~/.claude/skills`、在 `%LOCALAPPDATA%\character-to-spine\runtime` 建共用執行環境、重複安裝、更新、`-Uninstall`）；啟動器優先使用共用執行環境。
- `scripts/release/release_gate.py`：11 項發佈關卡彙整，沒有證據不得為 PASS。

### 變更
- 融合對齊改為雙錨點：部件自己看得見的像素太少時，用被遮區周圍的整個畫面對齊與查核。
- 生成式補圖的紀錄與狀態搬到 `gen_repair.py`；`image_processor` 保留相容的匯入位置。

### 未採用
- 遮擋物殘留的數值指標：校準後沒有鑑別力（D-64），改由目視判定把關。

### 實測中發現並修正
- 邊界貼齊：累積面積變化上限、不得吃掉下層部件一半以上可見像素、鎖住與結構父部件的關節重疊。
- 目視判定保留全部紀錄：每位判定者取最新一筆、不同判定者取最嚴（D-70）。
- 安裝戳記與續跑指紋改用內容雜湊：同版本重新打包或程式改變時會更新、會重做。
- 圖層改變時刪除過期的驗證報告。

### 驗收
- 發佈關卡：候選版本（8 PASS、2 FAIL、1 BLOCKED），見 `docs/acceptance/v1.2.1/RELEASE_GATE.md`。

## 1.2.0（2026-11-27）— Codex-first / Quality First

### 新增
- **生成式補圖**：`c2s prepare --generated <部件>=<PNG> --prompt "..."`。Codex 內建 `image_gen` 生成，Python 對齊、只取被遮住的像素、原圖看得見的像素不變，並判定可見區誤差、接縫、遮擋者複製、覆蓋率；連續 3 次未通過 → needs_manual（D-60）。
- `c2s consent <圖片>`：記錄使用者對雲端處理的明確許可；沒有許可時拒絕匯入雲端生成圖。
- `prepare` 為需要補圖的部件輸出 `gen_inputs/<部件>.png`（被遮區塗洋紅色），直接交給 image_gen 編輯。
- 來源紀錄 `<圖名>.overrides/provenance.json`：原圖、部件、prompt、工具、每次量測與判定、許可；未通過的融合結果也保留供人工判斷。
- parts.json 選填 `motion_overrides`：自然語言「更活潑」「頭髮多擺」轉成倍率，接觸約束仍優先。
- 品質檢查 `occluded`：舉起的手被頭髮、帽子蓋住（K-39），不觸發縮幅。
- Skill：Codex 用法（`$character-to-spine`、專案 `.agents/skills/`）、生成式補圖流程、一句話修改、`references/generative-repair.md`。
- 工具：`scripts/dev/video_motion.py`（參考影片動作分析）、`scripts/repair_experiment.py`、`scripts/rejudge.py`、`scripts/v12_compare.py`。

### 變更
- Idle／Happy 模板依四支參考影片重寫（D-61）：Idle 1.3 秒、頭部起伏約 2.4%；Happy 蹲→起跳→落地緩衝→小彈跳，單手舉到水平以上 45° 左右交替。
- 曲線切線改單調插值，循環接縫與穿越點保留速度；預覽解真正的 bezier（D-63）。
- 蹲下、落地時腳不沉進地面（v1.1 下沉 4% 角色高度 → 0）。
- 非必要部件預設樞軸改在與父部件相接處。
- 自動縮幅下限 ×0.5 套用到所有異常（D-62，取代 D-53）。

### 未變
- OpenCV 補圖、`--replace` 人工匯回、Claude Code 用法與 v1.1 相同；沒有 image_gen 時流程與 v1.1 一致。

## 1.1.0（2026-11-27）
- 特效收進 `fx` 圖層、邊緣細節自動併入部件（D-51）；Happy 舉手依初始姿勢（D-52）；露出縮幅下限（D-53）；回報語言提醒。

## 1.0.0（2026-11-24）
- 第一個可安裝的 Character-to-Spine Skill：分析、拆圖、OpenCV 補圖、骨架、Idle／Happy、逐格品質檢查、Spine JSON、Python 模擬預覽。
