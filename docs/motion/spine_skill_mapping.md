# Spine-SKILL 規則對照表（v1.2.0 實作依據）

- 來源：https://github.com/zxzAndyMAC/Spine-SKILL ，commit `046495249897f5f4dcf16ee516f176d5f72d71d8`（2026-10-11，"Delegate installation to Skills CLI"），shallow clone 閱讀，未執行其中任何腳本。
- 讀過的檔案：`skills/spine-animation/SKILL.md`、`references/motion-and-rig.md`、`references/diagnosis-and-lessons.md`、`references/editor-delivery.md`、`references/spine-4.3-feature-index.md`，以及 feature index 指向的手冊 `docs/Spine-4.3-complete-manual.zh-CN.md` 中與本專案相關的段落（§5、§11.5、§12、§13、§15、§25、G1.3、T5、A2、A6、A8、R5）。
- 對照的 c2s 程式：`src/character_to_spine/animation_builder.py`、`quality.py`、`rig_builder.py`，另查了 `image_processor.py`、`preview.py` 的相關行。

## 先講結論

Spine-SKILL 幾乎全是判準，沒有給動畫參數。它明確說 Hog Rider 案例的 0.64 秒週期、角度、取樣數「不可移植」（`diagnosis-and-lessons.md` Validated case 末段）。整個 repo 裡跟 Idle／Happy 有關的精確數字只有：

- 循環至少看連續 3 個週期（`SKILL.md` §4）。
- 首尾同姿勢的循環若同時輸出首格與重複的末格，會多停一格（手冊 §17.3）。
- Physics 4.3 新建預設 FPS 20（舊 60），與時間軸 FPS、輸出 FPS 是三個不同參數（手冊 §11.5、T5.1）。
- Physics volume 模式：`abs(s) >= 0.7` 時 Y 乘 `1/abs(s)`，否則 Y 乘 `4 - 3.67347*abs(s)`（手冊 T5.2）。
- Timeline FPS 30 時第 30 格 = 1 秒（手冊 A2，只是換算範例）。
- 效能取樣：暖機 5 秒後 60 秒前景播放（`editor-delivery.md`，與本專案無關）。

所以下表「具體數值或判準」欄大多是原文判準，加上 c2s 目前的數值（標「c2s 現值」）或本文件的建議值（標「建議值」，不是 Spine-SKILL 的數字）。c2s 的數值是實際讀程式或跑模板得到的。

## 對照表

### P0（對 Q 版 Idle／Happy 價值最高）

| 優先 | 規則（原文出處檔名＋段落） | 具體數值或判準 | 目前 c2s 是否已有 | 建議落點 | 最小實作描述 |
| --- | --- | --- | --- | --- | --- |
| P0-1 | 循環接縫要看方向與速度，不只首尾值相同。`SKILL.md` §3「For loops, inspect direction and velocity across the boundary as well as matching endpoints」；手冊 A8「首尾同值且為 Bezier 時，接縫另一側柄也可顯示」 | 判準：接縫處進入斜率 = 離開斜率，數值穿越接縫時斜率不可為 0。c2s 現值：`_keys` 每段都用平切線，所以每個關鍵格速度都是 0。實測模板中數值「穿越」關鍵格的地方都會頓一下：idle 的 head、hair、accessory 在 t=0 接縫；happy 的 body／head／hair／accessory rotate 在 0 與 1.2；arm 在 0、0.7、0.9、1.2、1.9、2.1；hip translate y 與 ground scale 在 0.8、2.0 | 部分有。`animation_builder.py:_keys` 保證首尾值相同、速度連續（都是 0），但沒有處理穿越點，`quality.py` 沒有接縫檢查 | 模板參數＋品質檢查 | `_keys` 改用自動切線：前後鄰格在兩側時，斜率 = (v_next − v_prev)/(t_next − t_prev)，首尾格以循環方式取鄰格；極值格維持平切線；控制柄的值夾在相鄰兩格之間，避免 overshoot（`diagnosis-and-lessons.md`「tangent overshoot」）。`quality.py` 加一個純資料檢查 `loop_seam`：每條 timeline 首格離開斜率與末格進入斜率差值不得超過容許值 |
| P0-2 | 跳躍要有壓縮、起跳、空中軌跡、落地吸收、回穩，不能是一條垂直正弦。`motion-and-rig.md` Organize timing「Jump, landing」列；Curves「Brief acceleration, readable holds… can communicate more force than uniformly smooth interpolation」；同表 Attack 列把「Identical easing throughout, no speed… at impact」列為假品質 | 判準：落地瞬間要有向下速度，頂點速度為 0。c2s 現值：HAPPY hip y 為 0.2s −0.04h → 0.5s +0.14h → 0.8s 0 → 0.9s −0.025h → 1.2s 0，0.8s 著地時速度被平切線壓成 0（落地漂浮）。建議值：頂點→落地段用拋物線（重力）曲線 | 階段有（`animation_builder.py:HAPPY["hip"]`），曲線沒有（`_keys` 一律平切線） | 模板參數 | 模板影格支援第 4 個元素指定段落曲線。頂點 (t0,v0)→著地 (t1,v1) 用二次曲線升階：c1 = (t0+Δ/3, v0)、c2 = (t1−Δ/3, v1 + ⅔(v0−v1))；起跳段鏡像：c1 = (t0+Δ/3, v0 + ⅔(v1−v0))、c2 = (t1−Δ/3, v1)。只套在 hip translate 與 ground scale |
| P0-3 | 重心與支撐：壓縮是「抵著支撐面」，身體起伏跟著支撐變化。`motion-and-rig.md` Jump 列「Compression against support」、Locomotion 末句「Body bounce and pitch… should follow changes in support」；手冊 §25「待機／走路 → 重點檢查：重心與循環」 | 判準：著地階段腳底不得低於地面。c2s 現值：leg 掛在 hip 下（`rig_builder.py:PRESETS`），hip 下沉時腳一起沉。happy 0.2s 沉 0.04h、0.9s 沉 0.025h，idle 1.0s 沉 0.008h。世界原點就是腳底，所以這就是腳穿進地面的量 | 沒有。`quality.py` 也不量（ground role 被排除在部件之外） | 模板參數＋品質檢查 | `_animation` 對 leg 加 translate，值 = −min(0, hip_y)（換到 hip 座標），腳釘在地面，腿根藏進身體的重疊區。`quality.py` 加 `foot_sink`：hip y ≤ 0 的影格，leg 圖層最低列比初始姿勢低多少 ÷ 角色高度，門檻建議 0.005 |
| P0-4 | 身體伸展要對應飛行狀態。`motion-and-rig.md` Jump 列假品質「body extension unrelated to flight」 | 判準：拉長最大在起跳（向上速度最大），頂點接近原形，著地壓扁。c2s 現值：HAPPY body scale 0.2s (1.06, 0.92) → 0.5s (0.96, 1.06) → 0.9s (1.05, 0.94)，最大伸展落在頂點 0.5s（速度 0 的時刻）；skirt 同樣在 0.6s | 沒有（`animation_builder.py:HAPPY["body"]["scale"]`、`["skirt"]`） | 模板參數 | 建議值：body scale 改為 0.2s (1.06,0.92)、0.3s (0.96,1.06)、0.5s (1,1)、0.8s (1.02,0.97)、0.9s (1.05,0.94)、1.2s (1,1)；skirt 沿用相同時間再晚 0.1s |
| P0-5 | 樞軸放在解剖或機構的轉動點，不是裁切框中心。`SKILL.md` §2「Place pivots at the anatomical or mechanical rotation point, not the crop rectangle's center」；`diagnosis-and-lessons.md`「accessory piercing or leaving its anchor → Pivot and inheritance」 | 判準：hair／skirt／accessory 的 pivot 落在它接到父部件的地方。c2s 現值：preset 外的部件沒寫 pivot 時預設 (0.5, 0.5)，也就是裁切框中心 | 必要部件有（`rig_builder.py:PRESETS["anchors"]`），其餘沒有（`image_processor.py` prepare 第 283 行 `preset["anchors"].get(name, (0.5, 0.5))`） | 模板參數（預設 pivot）＋SKILL.md 目視項目 | 沒寫 pivot 的非必要部件，預設 pivot 改為它與父部件（預設 body，parts.json 的 parent 優先）alpha 各膨脹 3px 後重疊區的重心，照抄 `rig_builder.py:_contacts` 的作法；沒有重疊才退回 (0.5, 0.5)。SKILL.md 第 5 步「關節位置合理」加上「頭髮、裙擺、飾品繞著接點轉，不是繞中央轉」 |
| P0-6 | 次要動作在主動作之後，延遲與幅度隨重量、材質、強度調整；軟物體要有驅動端、波傳遞、慣性衰減，不能全部同相。`SKILL.md` §3「add follow-through, drag, overlap… Scale their amplitude and delay to the subject's weight, material, and action intensity」；`motion-and-rig.md` Soft bodies 列；手冊 A6 Offset「把衣擺、髮梢、腳步的循環峰值向後挪…而不延長整個循環」 | 原文無延遲數值。c2s 現值（極值時間）：idle head 0.5／1.5s → hair 0.7／1.7s（晚 0.2s）、accessory 0.8／1.8s（晚 0.3s）、skirt 1.1s（body 1.0s，晚 0.1s）；happy head 0.2／0.5／0.9s → hair 0.3／0.6／0.95s（晚 0.1／0.1／0.05s），skirt 對 body 同樣晚 0.1／0.1／0.05s。建議值：延遲 ≥ 0.1s | 有，寫死在模板時間裡（`animation_builder.py:IDLE`、`HAPPY` 的 hair／skirt／accessory） | 模板參數（加測試鎖住） | 在 `tests/` 加一個檢查 `TEMPLATES` 的測試：每個次要 role 的每個極值都比對應驅動 role（hair、accessory 對 head，skirt 對 body）的極值晚至少 0.1s，最後一個擺幅小於前一個（衰減）。happy 第三個極值目前只晚 0.05s，要改成 1.0s |
| P0-7 | 只縮小幅度不會讓動作變好，縮過頭會變僵硬。`SKILL.md` §3「Small amplitudes or dense keyframes do not automatically produce better motion」；`diagnosis-and-lessons.md`「Stiff or puppet-like… amplitude alone is insufficient」與 Hog Rider「stiffness after restricting motion」 | 判準：修問題先改姿勢、樞軸、時間，不是一路縮幅度。c2s 現值：refine 每輪把歸因骨頭 ×0.5，最多 3 輪（最低 ×0.125）；只有 exposure 有下限 `EXPOSURE_FLOOR = 0.5`，之後 regrow 每次 ×√2 | 部分有（`quality.py:refine` 的 `EXPOSURE_FLOOR` 與 regrow） | 品質檢查 | 把 `EXPOSURE_FLOOR` 的下限套到所有異常類型：某骨頭 tuning 已 ≤ 0.5 時不再縮小，該異常直接列入 `unresolved`，報告寫「需要改姿勢或 pivot，不再縮小動作」 |
| P0-8 | 從實際畫面判斷：先正常速度看全身，再慢放；循環至少看連續 3 個週期；結構指標通過不代表畫面合格。`SKILL.md` §4 | 數值：≥ 3 個連續循環。「Zero flips, small IK error, or high FPS do not establish visual quality」 | 部分有。`preview.py:write_previews` 輸出無限循環 GIF（`loop=0`），也沒有重複末格；SKILL.md 第 5 步只看關鍵影格靜態圖 `visual_check.png` | SKILL.md 目視項目 | SKILL.md 第 5 步加一條：「開 `preview/*.gif`，以正常速度看連續 3 個循環，接縫處沒有停頓或跳動；再看一次慢放」。PASS 只代表數值檢查，回報時分開寫 |

### P1

| 優先 | 規則（原文出處檔名＋段落） | 具體數值或判準 | 目前 c2s 是否已有 | 建議落點 | 最小實作描述 |
| --- | --- | --- | --- | --- | --- |
| P1 | Idle 要有情緒、視線、呼吸與停頓，不要「全身一直動、節拍器式眨眼」。`motion-and-rig.md` Organize timing「Idle, expression, dialogue」列 | 原文無數值。c2s 現值：IDLE 8 個 role 全部連續動，週期都是 2.0s，沒有任何停留 | 呼吸有（`IDLE["hip"]` −0.008h、`IDLE["body"]` scale (1.012, 1.02)），停頓沒有 | 模板參數 | 建議值：head 在兩個極值各加一段緩慢停留，例如 0.5s 1.5° → 0.8s 1.3° → 1.5s −1.5° → 1.8s −1.3° → 2.0s 0；arm、prop 的 idle 擺動刪除或減半，讓不是每個部件都在動 |
| P1 | 分清哪些體積要固定、哪些可以擠壓伸展，誇張要一致。`motion-and-rig.md` Volume and seams 第一段；Physics volume 公式在手冊 T5.2 | 公式：`abs(s) >= 0.7` 時 sy = 1/abs(sx)。c2s 現值 sx·sy：happy body 0.975／1.018／0.987、skirt 0.987／1.028／0.998；idle body 1.032（呼吸，刻意膨脹）、skirt 1.004 | 沒有規則，數值是手寫的 | 模板參數（加測試） | happy 的 body／skirt 擠壓伸展改成只寫 sx，sy 由 1/sx 算出（idle 呼吸除外）；或加測試要求 happy 每格 \|sx·sy − 1\| ≤ 0.03 |
| P1 | 短循環在有幫助時要逐格看；只看關鍵格會漏掉快速動作。`SKILL.md` §4「Inspect short loops frame by frame when useful」；手冊 A2 Timeline FPS 30 範例 | c2s 現值：`quality.py` `FPS = 10`（外加每個關鍵格）。happy `arm_strum` 每 0.2s 在 ±110° 間來回，10 FPS 下每段只取到一個中間格。建議值：30 | 有取樣，密度低（`quality.py:assess`） | 品質檢查 | `FPS` 10 → 30，或只對 happy 用 30。時間約變 3 倍，先量 refine 實際耗時再決定 |
| P1 | 有接觸時先鎖接觸，再加次要動作；握持用 parenting 或 Transform constraint。`SKILL.md` §3 第 2 段；`motion-and-rig.md` Choose a driving method「Grips → Parenting or Transform constraints」 | 判準：接觸點不分離、無雙重變換 | 有。`rig_builder.py:build_rig`（單手：道具掛手下；雙手：手掛道具下）、`animation_builder.py:contact_limits`（`CONTACT_TOL = 0.01`）、`quality.py` 的 attach／intrude | 已有，不需改 | 無 |
| P1 | 補齊被遮住的區域並保留關節重疊，動作中檢查縫隙、殘留舊肢體、接縫。`SKILL.md` §2 第一點；`diagnosis-and-lessons.md`「Detached joints, tearing, exposed gaps」「Duplicate limbs」列 | 判準：極端姿勢無破洞、縫隙、草稿露出 | 有。`quality.py` hole／gap／exposure（門檻 0.003／0.1／0.02），補圖在 `image_processor.py` | 已有，不需改 | 無 |
| P1 | 關鍵姿勢先求可讀，再調過渡；預備動作方向、動作點、回復。`SKILL.md` §1、§3；`motion-and-rig.md` Organize timing 的 Attack 列 | c2s 現值：happy 0.2s 蹲（arm −10°，反向預備）→ 0.5s 頂點 → 0.7s arm 95°（移動停留）→ 0.9s 落地吸收 | 有（`HAPPY` 的關鍵時間） | 已有，不需改 | 無 |
| P1 | 依角色在畫面上的大小判斷可讀性。`SKILL.md` §1「intended on-screen size」；§4「Both full-view readability and local integrity must hold」 | 原文無數值。c2s 現值：idle head ±1.5°、arm 3°、hair 2° | 沒有 | SKILL.md 目視項目 | SKILL.md 第 5 步加：「用實際顯示大小看 idle，動作要看得出來但不搶戲」 |

### P2 與不適用

| 優先 | 規則（原文出處檔名＋段落） | 具體數值或判準 | 目前 c2s 是否已有 | 建議落點 | 最小實作描述 |
| --- | --- | --- | --- | --- | --- |
| P2 | 首尾同姿勢的循環，同時輸出首格與重複末格會多停一格。手冊 §17.3 | 輸出 N 格時只取 t = 0 … (N−1)/fps | 有。`preview.py:write_previews` 用 `range(round(duration*fps))`，不含 t = duration | 已有，不需改 | 無 |
| P2 | 時間軸 FPS、輸出 FPS、物理 FPS 是三個參數。手冊 §17.3、T5.1、`editor-delivery.md` Performance | Physics 4.3 預設 20（舊 60） | 隱含：品質取樣 10 FPS（`quality.py:FPS`），預覽 20 FPS（`preview.py:write_previews`），匯出用秒數 | 不適用（文件註記即可） | 在 `quality_report.json` 已有 `fps`；預覽 GIF 標題寫上 fps 即可 |
| P2 | 確認角度相對／絕對、秒／格、預設縮放、曲線編碼要對照同版本範例。`editor-delivery.md` Authoritative project 第 3 點 | 4.x curve 每個 channel 4 個數字 [t1, v1, t2, v2]（絕對座標） | 有。`animation_builder.py:_keys` 註解與實作；`spine_exporter.export` 走 Spine CLI 匯入 | 已有，不需改 | 無 |
| P2 | 以 setup pose 為方向基準，不假設第一格正確。`editor-delivery.md` 第 4 點 | 判準：比較對象是 setup pose | 有。`quality.py:_prepare_context` 以 t = 0、無動畫的初始姿勢為基準 | 已有，不需改 | 無 |
| P2 | 互動動作要測混合、中斷、回到原狀態。`SKILL.md` §3；`motion-and-rig.md` Curves and transitions 第 3 段；手冊 R5 | 判準：混合時 attachment／draw order 是瞬間切換（`mixDrawOrderThreshold`） | 間接有：idle、happy 都從 setup pose 開始並結束，彼此混合不會跳 | 不適用（目前不做狀態機） | 無 |
| P2 | 驗證分四種狀態分開記：結構驗證、目視、目標裝置效能、使用者回饋。`SKILL.md` §5 末段 | 只把實際做過的項目標成通過 | 部分有：`refine` 回 PASS／BLOCKED，`validation_report.json` | SKILL.md 目視項目 | SKILL.md 第 7 步回報要分開寫「自動檢查通過」與「已目視」 |
| P2 | 一隻手要同時在道具前後時，拆成兩個 slot（`hand/front` 在道具上、`hand/back` 在道具下），同一根骨頭。手冊 G1.3 原創操作；`diagnosis-and-lessons.md`「separate occlusion layers where needed」 | 判準：骨頭父子順序不影響遮擋，遮擋只看 slot 順序 | 沒有。每個部件一個 slot（`rig_builder.py:build_rig` 依 z 排序） | 不適用（目前 parts.json 一部件一層；真遇到抱樂器手指要在琴頸前後時再做） | 無 |
| 不適用 | Physics constraint 用於頭髮、衣擺、飾品。`motion-and-rig.md`「Inertial accessories or hair → Physics or authored secondary tracks」；手冊 §11.5、T5.3 | Physics FPS 4.3 預設 20；循環起點 Reset 會造成首尾跳變；沒有身體碰撞 | 沒有，c2s 用手寫次要 track | 不適用 | 原文把手寫次要 track 列為同等選項。Physics 會破壞 Python 逐格模擬（`quality.py` 無法重現）與循環首尾一致性 |
| 不適用 | 連續柔軟表面用加權 mesh；剛性部件用分開的旋轉片。`SKILL.md` §2 第 2 段；`motion-and-rig.md` Choose a driving method、Volume and seams | 判準：體積、接縫、拓撲 | 沒有 mesh，全部是 region attachment | 不適用 | 自動產生 mesh 與權重超出 v1.2 範圍；目前靠關節重疊與補圖處理縫隙 |
| 不適用 | IK 用於手腳接觸目標。`motion-and-rig.md` Choose a driving method | — | 沒有 IK | 不適用 | Idle／Happy 沒有固定手腳目標；握持用 parenting 已是原文列出的另一種作法 |
| 不適用 | 遮擋用 masking／clipping，不要放大身體去蓋錯誤的肢體。`motion-and-rig.md` Volume and seams 末段 | — | 沒有 clipping | 不適用 | c2s 用補圖與 z 順序處理；clipping 會增加 CPU 成本（手冊 §25「揭示／挖空」） |
| 不適用 | 附加特效先決定空間（跟著發射源或出生後脫離）。`diagnosis-and-lessons.md` Attached effects | — | `fx` 圖層掛 hip，跟著跳不轉（`rig_builder.py` 註解、`image_processor.py`） | 不適用 | Q 版圖上的散落特效不是發射型特效 |
| 不適用 | 眼、眉、嘴的表情關係；眨眼不要節拍器式。`motion-and-rig.md` Idle 列 | — | 沒有臉部部件 | 不適用 | 目前不拆臉部；未來加眨眼時間隔要不規則 |
| 不適用 | 版本、`.spine` 為權威檔、重新開啟、LAN 交付、效能量測。`editor-delivery.md` 全篇 | 效能：暖機 5 秒後量 60 秒 | 部分（`spine_exporter`、`SPINE_EXE`） | 不適用 | 交付流程，不是動畫規則 |

## Draw order timeline：Spine-SKILL 怎麼說

- `SKILL.md` §3 把 draw order 列在「as needed」的工具清單裡，並要求「Record only features actually used and verified」。它沒有要求每個動畫都打 draw order 鍵。
- 手冊 §5.2：舊的 draw order 鍵一次換掉整個 slot 列表；4.3 可以對 slot 資料夾單獨打鍵，讓不同軌道的動作只管自己那組。舉的使用情境是武器動畫改變武器部件前後，以及轉身動畫調整身體部件。改層級後要一起檢查 clipping 範圍。
- `motion-and-rig.md` Turns 列與 Choose a driving method：換視角、換拓撲時用 attachment 切換，並檢查「depth continuity」。
- 手冊 A8、R5：draw order 和 attachment 一樣是瞬間切換，貝塞爾曲線不會讓它漸變；混合時由 `mixDrawOrderThreshold` 決定切換點。
- 手冊 G1.3：握持遮擋的建議作法是拆成前後兩個 slot，而不是在動畫裡改順序。

對 c2s 的意思：正面 Q 版的 Idle／Happy 沒有轉身、沒有部件繞到身體後面，固定 z 順序符合原文。只有在某個動作確實讓部件穿到另一個部件的另一側時（例如手臂從頭前繞到頭後），才需要 draw order 鍵，而且要放在只含相關 slot 的資料夾裡。

## 與 c2s 目前做法的衝突

1. **固定 z 順序**：不衝突。理由見上一節。
2. **模板關鍵格＋貝塞爾**：模板本身符合原文「先擺關鍵姿勢（pose to pose）」的作法。衝突在 `_keys` 把每一段都設成同樣的平切線緩入緩出。原文把「Identical easing throughout」「no speed at impact」列為假品質，並要求循環接縫的速度方向連續。實測 10 條 timeline 在數值穿越的關鍵格會停頓，包括 idle 的 head／hair／accessory 接縫與 happy 0.8s 著地（見 P0-1、P0-2）。
3. **頭髮、裙擺的次要動作**：不衝突。原文把手寫次要 track 列為與 Physics 同等的選項，也要求先鎖主動作再加次要動作，c2s 正是這樣做。兩個落差：延遲是固定時間，沒有隨強度調整（P0-6）；沒寫 pivot 的頭髮、裙擺、飾品預設繞裁切框中心轉，原文明確反對（P0-5）。
4. **refine 用縮小幅度修問題**：原文的 Hog Rider 失敗紀錄就是「限制動作後變僵」，與 `quality.py:refine` 的 ×0.5 縮小相衝突。現有的 `EXPOSURE_FLOOR` 只擋住 exposure 一類（P0-7）。
5. **支撐**：hip 下沉時腿一起沉，腳穿進地面。原文要求壓縮「抵著支撐面」（P0-3）。
