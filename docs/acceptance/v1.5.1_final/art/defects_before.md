# v1.5.1 美術修復前缺陷清單（BEFORE）

- 來源：`output/v1.5.0/acceptance/<角色>`（唯讀）。算圖：專案的 `preview.render`（3.8 取樣規則），原圖解析度（scale 1），每段 12 個均勻時間點，深色 #202020 與淺色 #f0f0f0 兩套底，加每個關節最大旋轉那一格的 3 倍放大（含原圖對照）。
- 工具（可重跑）：`C:\Project\char_spine\art_work\render_frames.py`、`run_checks.py`、`zoom.py`、`build_defects.py`。證據圖都在 `C:\Project\char_spine\art_work\before\`。
- bbox 一律是原圖像素 `[x, y, 寬, 高]`。機器可讀版：`defects_before.json`。

## 先修什麼

1. **先改動作幅度，不動圖**：03 的袖子翻 125°、人 happy 的 2 倍速抽搐、01 伸手 43.6° 都是 `motion_overrides` 能直接解的；幅度降下來後，後面一半的補圖露出也跟著消失。
2. **再補露出的那一圈**：转场2（hair_back 13.8%）、人物 拷贝（body 15.3%）、预中奖、03、01、02 的貓掌殘影，用既有的局部補圖只補動畫實際露出的範圍，遮罩邊緣羽化；改 `parts.json` 的重疊修手肘、肩膀、下巴的小破洞。
3. **最後重做 walk**：转场2、预中奖的 walk 看不出踏步，用 `motion_overrides.walk` 加側傾、腳露出裙擺與裙子擺動；转场2 先把 `arm_extra` 的 parent 從 skirt 改掉，否則手肘每段都會斷。

## 人

動畫：idle（1.3s）、happy（1.2s）、shake（2.0s）。缺陷：高 2、中 4、低 2。

| ID | 動畫 | 部件 | 時間 | bbox | 類型 | 嚴重度 | 根因 | 要重跑 | 說明 | 修法 | 證據 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-01-01 | happy | hip, head, flower_crown, hair_back | t=0.000–0.090s、0.600–0.690s（每段 1.2s 兩次） | [2, 0, 628, 887] | 動畫跳動 | 高 | animation curve | animate → exposure → export | motion_overrides happy speed 2.0、energy 1.5：hip 在 0.065s 內下沉 46.6px 再 0.025s 彈回，flower_crown 最高 88.8px/格（60fps）、加速度尖峰 72.8px；整段 1.2s，validator 判 FAIL（happy 不足 2.0s）。看起來是抽搐，不是開心彈跳。 | parts.json motion_overrides.happy 改回 speed≈1.0、energy≤1.0（長度回到 ≥2.4s），重跑 animate 後再量 jitter。 | `C:\Project\char_spine\art_work\before\人\happy\sheet_dark.png`<br>`C:\Project\char_spine\art_work\before\人\metrics.json` |
| B-01-02 | happy | guitar, flower_crown | t≈0.845s（影格 f08 t=0.800s） | [555, 150, 85, 75] | 遮擋錯誤 | 高 | animation curve, draw order | rig → animate → exposure → export | 吉他琴頭插進花冠（quality.assess intrude flower_crown+guitar=0.064，門檻 0.02）：頭轉 15°、吉他轉 6° 方向相反，琴頭畫在花冠上。 | 降低 happy 的 head／guitar 旋轉幅度（motion_overrides），或讓 guitar 跟 head 同向；必要時在 parts.json 把 flower_crown 的 z 調到 guitar 之上。 | `C:\Project\char_spine\art_work\before\人\happy\zoom\headstock_crown_f08.png` |
| B-01-03 | happy | hair_back | t=0.300s（f03）、t=0.800s（f08） | [530, 240, 80, 60] | 補圖雜色 | 中 | inpaint source | prepare-part → exposure → export | 臉右側、琴頭後面的頭髮補圖是橫向拖抹的條紋，頭一轉就露出來（hair_back 為 st_repaired，visual_review 未判定）。 | 對 hair_back 在琴頭／耳朵後那一塊做局部補圖（local inpaint），來源取同側捲髮紋理，不重畫整層。 | `C:\Project\char_spine\art_work\before\人\happy\zoom\headstock_hair_f03.png`<br>`C:\Project\char_spine\art_work\before\人\happy\zoom\headstock_crown_f08.png` |
| B-01-04 | happy | hair_back | t=0.300s（f03） | [585, 365, 25, 30] | 髮絲碎片 | 低 | mask | prepare-part → rig → animate → exposure → export | 右下捲髮尾端有一根不連到主體的黃色亮邊髮絲，跟著頭擺動時看得出是碎片。 | parts.json 修 hair_back polygon 把該髮絲劃入或刪掉（cleanliness drop_dust 門檻以上的碎片）。 | `C:\Project\char_spine\art_work\before\人\happy\zoom\headstock_hair_f03.png` |
| B-01-05 | happy | head, neck | t=0.411s（assess 最差格）；關節放大 t=0.233s | [285, 360, 60, 30] | 白縫 | 中 | overlap | prepare-part → rig → animate → exposure → export | 頭轉 14.9° 時下巴與脖子之間裂開（quality.assess gap:head=0.1111，門檻 0.1）。 | parts.json 加大 head 與 neck 的重疊（head polygon 往下延伸到領口），或把 happy 頭部旋轉降到 ≤10°。 | `C:\Project\char_spine\art_work\before\人\happy\joints\body__head.png` |
| B-01-06 | happy | arm_l, hair_back | t=0.100s | [135, 425, 20, 25] | 破洞 | 中 | overlap | prepare-part → rig → animate → exposure → export | 左肩（畫面左）袖口與頭髮之間透出背景的小三角（淺底可見）。validator 警告 arm_l 有 71px 歸給後面的 guitar。 | parts.json 擴大 arm_l polygon 與 body／hair_back 的重疊。 | `C:\Project\char_spine\art_work\before\人\happy\joints\guitar__arm_l.png` |
| B-01-07 | shake | neck, head, guitar | t=0.300s | [335, 385, 30, 15] | 破洞 | 中 | overlap | prepare-part → rig → animate → exposure → export | 搖頭 9.5° 時下巴下方、吉他上緣之間出現白色三角破洞（淺底清楚）。happy 同位置也有。 | parts.json 加大 neck 的範圍（往上蓋到下巴陰影）與 head 重疊。 | `C:\Project\char_spine\art_work\before\人\shake\joints\guitar__arm_r.png` |
| B-01-08 | happy | arm_r, head | t≈0.875s | [430, 300, 120, 120] | 遮擋錯誤 | 低 | animation curve | animate → exposure → export | quality.assess intrude arm_r+head=0.0399（門檻 0.02）。目視 t=0.8 右手靠近臉頰，未見明顯穿進臉，列低。 | 與上面同：降低 happy 的 head／guitar 旋轉幅度後重量。 | `C:\Project\char_spine\art_work\before\人\happy\zoom\headstock_crown_f08.png` |

- idle：細微擺動，關節放大與原圖一致，沒有縫或破洞。
- 既有檢查：validator FAIL（animations=FAIL; setup_pose=NOT_TESTED; visual_review=NOT_TESTED; animation_quality=NOT_TESTED; seams=NOT_TESTED；spine_import／roundtrip／editable 是試用版限制，與美術無關）。quality.assess 超標：gap:head=0.1111, intrude:arm_r+head=0.0399, intrude:flower_crown+guitar=0.064。細縫最差：(0.141, 'arm_r+guitar', 'happy')（門檻 0.15）。cleanliness 超標：無。

## 人物 拷贝

動畫：idle（1.3s）、happy（2.4s）、walk（2.24s）。缺陷：高 1、中 3、低 1。

| ID | 動畫 | 部件 | 時間 | bbox | 類型 | 嚴重度 | 根因 | 要重跑 | 說明 | 修法 | 證據 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-02-01 | happy | body, head | t=0.600s（f03），happy t=0.4–0.6s | [330, 400, 60, 50] | 補圖雜色 | 高 | inpaint source | prepare-part → exposure → export | 頭轉開後露出的脖子／領口補圖有鋸齒階梯與暗色色塊；repair_priority 記 body 露出 15.3%（不可靠，holdout_error 1.0）。 | body 在脖子與領口那一圈做局部補圖，補圖遮罩邊緣羽化；或降低 happy 頭部旋轉讓露出量降到 <2%。 | `C:\Project\char_spine\art_work\before\人物 拷贝\happy\zoom\neck_guitar_f03.png`<br>`C:\Project\char_spine\art_work\before\人物 拷贝\_source\zoom\neck_guitar.png` |
| B-02-02 | happy | guitar, guitar_front | t=0.333s；walk t=0.833s 亦可見 | [395, 325, 12, 60] | 透明邊緣異常 | 中 | overlap | prepare-part → rig → animate → exposure → export | 吉他面板上出現一條暗紅色細線（guitar 與 guitar_front 的交界邊緣），原圖沒有。 | parts.json 讓 guitar_front 與 guitar 多重疊幾 px，或把交界線移到琴身原有的裝飾邊上。 | `C:\Project\char_spine\art_work\before\人物 拷贝\happy\joints\body__flower_r.png`<br>`C:\Project\char_spine\art_work\before\人物 拷贝\walk\joints\guitar__guitar_neck_front.png` |
| B-02-03 | happy | arm_r, hair_back, body | t=0.200–0.333s | [445, 245, 20, 30] | 破洞 | 中 | overlap | prepare-part → rig → animate → exposure → export | 右肩袖子上緣與頭髮之間透出背景（淺底呈白色月牙）。 | parts.json 擴大 arm_r 袖子 polygon 或 hair_back 往下蓋過肩線。 | `C:\Project\char_spine\art_work\before\人物 拷贝\happy\joints\guitar__arm_r.png`<br>`C:\Project\char_spine\art_work\before\人物 拷贝\happy\joints\body__flower_r.png` |
| B-02-04 | walk | leg_l, leg_r, hip, body | 整段 2.24s（兩步週期 1.12s） | [0, 560, 697, 320] | 動作不自然 | 中 | animation curve | animate → exposure → export | 有可辨識的原地踏步：腳離地最高 6.2%／3.3% 角色高度、兩腳同時著地只占 11%。重心轉移只有 hip 上下 22px（2.5%）＋左右 11px，身體傾斜 0°、拿吉他的手不擺，像原地小跑。 | motion_overrides.walk 加 body 左右傾斜 3–5°、head 反向補償、hip 側移跟著支撐腳；腳步幅度維持。 | `C:\Project\char_spine\art_work\before\人物 拷贝\walk\sheet_dark.png`<br>`C:\Project\char_spine\art_work\before\人物 拷贝\metrics.json` |
| B-02-05 | all | hair_back | 圖層本身 | [63, 213, 25, 33] | 破洞 | 低 | mask | prepare-part → rig → animate → exposure → export | cleanliness：hair_back 小破洞 5 個（門檻 2），最大 25×33px；多數被前層蓋住，BEFORE 影格中未見露出。 | prepare-part 的 close_holes／fill_pinholes 處理 hair_back。 | `C:\Project\char_spine\art_work\before\checks.json` |

- idle：細微擺動，未見問題。
- walk 步態量測：腳離地 L 6.21%／R 3.26% 角色高度，兩腳同時著地 11%，hip 上下 2.5%、左右 11.4px，身體傾斜 0.0°。
- 既有檢查：validator BLOCKED（visual_review=NOT_TESTED；spine_import／roundtrip／editable 是試用版限制，與美術無關）。quality.assess 超標：無。細縫最差：(0.0701, 'arm_r+body', 'walk')（門檻 0.15）。cleanliness 超標：hair_back 的小破洞 5 超過門檻 2。

## 转场2

動畫：idle（1.3s）、happy（2.4s）、walk（2.24s）。缺陷：高 3、中 0、低 1。

| ID | 動畫 | 部件 | 時間 | bbox | 類型 | 嚴重度 | 根因 | 要重跑 | 說明 | 修法 | 證據 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-03-01 | idle,happy,walk | arm_extra, arm_r, skirt, hair_back | walk t=1.500s 最嚴重；idle／happy 皆有 | [680, 840, 50, 70] | 部件分離 | 高 | rig limit, overlap | prepare-part → rig → animate → exposure → export | 背後那隻手：前臂 arm_extra 掛在 skirt 底下（parent=skirt），上臂跟 body 走，兩者在手肘斷開，中間透出背景（walk 破洞 748px、細縫 431px）。 | parts.json 把 arm_extra 的 parent 改成 arm_r（或 body），並把 polygon 往手肘延伸與袖口重疊；重跑 rig 起。 | `C:\Project\char_spine\art_work\before\转场2\walk\joints\skirt__arm_extra.png`<br>`C:\Project\char_spine\art_work\before\转场2\happy\zoom\backhand_f02.png` |
| B-03-02 | happy | hair_back, body | t=0.400s（f02） | [485, 615, 90, 90] | 補圖雜色 | 高 | inpaint source | prepare-part → exposure → export | 身體一彈跳，脖子左側與左肩後面露出 hair_back 補圖：硬邊暗色方塊與花朵的紅色殘影。repair_priority：hair_back 露出 13.8%、body 5.6%（holdout_error 1.0）。 | hair_back／body 在脖子兩側做局部補圖（以周圍捲髮與衣服紅為來源），補完重算 exposure。 | `C:\Project\char_spine\art_work\before\转场2\happy\zoom\torso_f02.png`<br>`C:\Project\char_spine\art_work\before\转场2\_source\zoom\torso.png` |
| B-03-03 | walk | leg_l, leg_r, skirt, hip, body | 整段 2.24s | [400, 1080, 300, 160] | 動作不自然 | 高 | animation curve, rig limit | rig → animate → exposure → export | 沒有可辨識的踏步：腳幾乎全被裙子蓋住，腳離地 3.0%／3.1%、前後移動 44–49px，12 格看起來幾乎一樣。重心轉移只有 hip 上下 22px（2.5%），身體傾斜 0°，裙子只做縮放 → 看起來是上下晃，不是走路。 | motion_overrides.walk：加大抬腳讓鞋露出裙擺、裙子隨支撐腳左右擺 2–4°、body 側傾與 hip 側移；腿的 pivot 放在裙內髖部。 | `C:\Project\char_spine\art_work\before\转场2\walk\sheet_dark.png`<br>`C:\Project\char_spine\art_work\before\转场2\metrics.json` |
| B-03-04 | all | hair_back | 圖層本身 | [488, 663, 7, 16] | 破洞 | 低 | mask | prepare-part → rig → animate → exposure → export | cleanliness：hair_back 小破洞 4 個（門檻 2）；最大 7×16px。BEFORE 影格中未見露出。 | prepare-part 的 close_holes 處理。 | `C:\Project\char_spine\art_work\before\checks.json` |

- idle：除背後手肘斷開（所有動畫共有，已列）外，未見其他問題。
- walk 步態量測：腳離地 L 3.07%／R 3.09% 角色高度，兩腳同時著地 13%，hip 上下 2.5%、左右 11.4px，身體傾斜 0.0°。
- 既有檢查：validator BLOCKED（visual_review=NOT_TESTED；spine_import／roundtrip／editable 是試用版限制，與美術無關）。quality.assess 超標：無。細縫最差：(0.1321, 'arm_extra+arm_r', 'happy')（門檻 0.15）。cleanliness 超標：fx 的零碎小島 16 超過門檻 2, fx 的半透明邊緣寬度 4.77 超過門檻 3.5, hair_back 的小破洞 4 超過門檻 2。

## 预中奖

動畫：idle（1.3s）、happy（2.4s）、walk（2.24s）。缺陷：高 1、中 2、低 1。

| ID | 動畫 | 部件 | 時間 | bbox | 類型 | 嚴重度 | 根因 | 要重跑 | 說明 | 修法 | 證據 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-04-01 | happy | body, arm_r, bouquet | t=0.600s（f03） | [800, 555, 90, 75] | 補圖雜色 | 中 | inpaint source | prepare-part → exposure → export | 捧花的手一抬，腰側露出 body（replaced）的補圖：暗紅硬邊色塊與鋸齒邊。 | body 在捧花手臂後面那一圈做局部補圖（以裙子紅與腰帶為來源），遮罩邊緣羽化。 | `C:\Project\char_spine\art_work\before\预中奖\happy\zoom\waist_f03.png`<br>`C:\Project\char_spine\art_work\before\预中奖\_source\zoom\waist.png` |
| B-04-02 | happy | body, arm_l | t=1.533s | [745, 325, 60, 85] | 補圖雜色 | 中 | inpaint source, mask | prepare-part → rig → animate → exposure → export | 舉手 30° 時肩下露出的胸前花飾是暗紅色的花朵輪廓殘影與橘色碎點（ghost），validator 警告 arm_l 有 178px 歸給後面的 body。 | 修 arm_l／body 的 mask 歸屬，body 在肩下那塊局部補圖去掉花朵殘影。 | `C:\Project\char_spine\art_work\before\预中奖\happy\joints\body__arm_l.png` |
| B-04-03 | walk | leg_l, leg_r, skirt, hip, body | 整段 2.24s | [770, 760, 160, 130] | 動作不自然 | 高 | animation curve, rig limit | rig → animate → exposure → export | 沒有可辨識的踏步：原圖是騰空小跳的姿勢，兩腳懸空，walk 只讓腿擺 ±12°、腳離地 3.1%／3.4%；身體傾斜 0°、hip 只上下 18px（2.5%）＋左右 9.5px。看起來是懸空輕晃，不是走路。 | motion_overrides.walk 改成「蹦跳步」：hip 上下加大、兩腳交替前踢、body 前後傾 3–5°，配合原圖的跳躍姿勢；或此角色不提供 walk。 | `C:\Project\char_spine\art_work\before\预中奖\walk\sheet_light.png`<br>`C:\Project\char_spine\art_work\before\预中奖\metrics.json` |
| B-04-04 | all | hair_back | 圖層本身 | [1052, 382, 7, 12] | 破洞 | 低 | mask | prepare-part → rig → animate → exposure → export | cleanliness：hair_back 小破洞 6 個（門檻 2）；BEFORE 影格中未見露出。 | prepare-part 的 close_holes 處理。 | `C:\Project\char_spine\art_work\before\checks.json` |

- idle：細微擺動，未見問題。
- walk 步態量測：腳離地 L 3.07%／R 3.43% 角色高度，兩腳同時著地 12%，hip 上下 2.5%、左右 9.5px，身體傾斜 0.0°。
- 既有檢查：validator BLOCKED（visual_review=NOT_TESTED；spine_import／roundtrip／editable 是試用版限制，與美術無關）。quality.assess 超標：無。細縫最差：(0.0755, 'leg_l+skirt', 'happy')（門檻 0.15）。cleanliness 超標：fx 的零碎小島 41 超過門檻 2, fx 的小破洞 3 超過門檻 2, hair_back 的小破洞 6 超過門檻 2。

## 01_magician

動畫：idle（1.3s）、happy（2.4s）。缺陷：高 1、中 1、低 2。

| ID | 動畫 | 部件 | 時間 | bbox | 類型 | 嚴重度 | 根因 | 要重跑 | 說明 | 修法 | 證據 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-05-01 | happy | arm_l, body, coat_tail | t=1.533–1.6s（f08） | [195, 545, 80, 80] | 補圖雜色 | 高 | rig limit, inpaint source | prepare-part → rig → animate → exposure → export | 伸出的手往上轉到 43.6°，腋下露出的外套補圖是硬邊方塊加模糊塗抹，外套黑邊斷掉。 | motion_overrides.happy 把 arm_l 旋轉降到 ≤25°；body 腋下那塊做局部補圖並沿外套黑邊接線。 | `C:\Project\char_spine\art_work\before\01_magician\happy\zoom\armpit_f08.png`<br>`C:\Project\char_spine\art_work\before\01_magician\happy\joints\body__arm_l.png`<br>`C:\Project\char_spine\art_work\before\01_magician\_source\zoom\armpit.png` |
| B-05-02 | happy | arm_r, card, body | t=0.333s | [375, 505, 40, 30] | 破洞 | 中 | overlap, joint pivot | prepare-part → rig → animate → exposure → export | 拿牌的手轉 30° 時，拳頭與領口之間透出背景（破洞 418px，淺底可見）。 | parts.json 擴大 arm_r 袖口與 body 的重疊，pivot 移到肩膀側。 | `C:\Project\char_spine\art_work\before\01_magician\happy\joints\body__arm_r.png` |
| B-05-03 | happy | coat_tail, body | t=1.900s | [215, 580, 40, 25] | 部件分離 | 低 | overlap | prepare-part → rig → animate → exposure → export | 外套下擺與身體交界的亮邊錯開一階（約 3px），像接縫。 | parts.json 讓 coat_tail 與 body 的交界落在外套原有的折線上並加大重疊。 | `C:\Project\char_spine\art_work\before\01_magician\happy\joints\body__coat_tail.png` |
| B-05-04 | happy | hat, head | t=0.567s（細縫最差 t=1.7475s） | [300, 190, 120, 50] | 透明邊緣異常 | 低 | mask | prepare-part → rig → animate → exposure → export | 帽簷下緣壓在頭髮上的邊是硬鋸齒（沒有反鋸齒）；seam hat+head=0.1375，接近門檻 0.15。 | hat mask 邊緣羽化 1–2px（refine_mask）。 | `C:\Project\char_spine\art_work\before\01_magician\happy\joints\head__hat.png` |

- idle：細微擺動，未見問題。
- 既有檢查：validator BLOCKED（其餘皆 PASS；spine_import／roundtrip／editable 是試用版限制，與美術無關）。quality.assess 超標：無。細縫最差：(0.1375, 'hat+head', 'happy')（門檻 0.15）。cleanliness 超標：無。

## 02_cat_girl

動畫：idle（1.3s）、happy（2.4s）。缺陷：高 1、中 1、低 2。

| ID | 動畫 | 部件 | 時間 | bbox | 類型 | 嚴重度 | 根因 | 要重跑 | 說明 | 修法 | 證據 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-06-01 | happy | hair_r, head, arm_r | t=0.400s（f02） | [500, 350, 50, 85] | 透明邊緣異常 | 高 | inpaint source | prepare-part → exposure → export | 貓掌揮開後，原本掌心後面的頭髮上留著一塊半透明暗紫色圓形殘影（貓掌的影子被補進頭髮層），是明顯的 ghost。 | hair_r／head 在貓掌背後那塊做局部補圖，補圖來源排除貓掌像素（mask 把掌的範圍劃給 arm_r）。 | `C:\Project\char_spine\art_work\before\02_cat_girl\happy\zoom\paw_ghost_f02.png`<br>`C:\Project\char_spine\art_work\before\02_cat_girl\_source\zoom\paw_ghost.png` |
| B-06-02 | happy | arm_r, body, hair_r | t=0.333s | [482, 505, 40, 60] | 破洞 | 中 | overlap | prepare-part → rig → animate → exposure → export | 揮手轉 30° 時，胸口右側與頭髮之間透出背景（破洞 1074px，淺底為白色月牙）。 | parts.json 加大 hair_r 往下與 body 的重疊，或 arm_r 的手臂段延伸到肩下。 | `C:\Project\char_spine\art_work\before\02_cat_girl\happy\joints\body__arm_r.png` |
| B-06-03 | happy | thighs, tail, body | t=0.567s | [221, 598, 40, 15] | 白縫 | 低 | overlap | prepare-part → rig → animate → exposure → export | 大腿上緣有一條很淡的灰色細線（thighs 圖層邊緣），兩種底色都看得到但很細。 | parts.json 讓 body 往下多蓋 2–3px 到 thighs。 | `C:\Project\char_spine\art_work\before\02_cat_girl\happy\joints\body__tail.png` |
| B-06-04 | all | head | 圖層本身 | [174, 391, 20, 19] | 破洞 | 低 | mask | prepare-part → rig → animate → exposure → export | cleanliness：head 小破洞 7 個、hair_l 4 個（門檻 2）；BEFORE 影格中未見露出。 | prepare-part 的 close_holes 處理。 | `C:\Project\char_spine\art_work\before\checks.json` |

- idle：細微擺動，未見問題（尾巴與身體圍出的空間是原圖就有的背景，不是破洞）。
- 既有檢查：validator BLOCKED（absent_parts=BLOCKED；spine_import／roundtrip／editable 是試用版限制，與美術無關）。quality.assess 超標：無。細縫最差：(0.1362, 'hair_r+head', 'happy')（門檻 0.15）。cleanliness 超標：hair_l 的小破洞 4 超過門檻 2, head 的小破洞 7 超過門檻 2。

## 03_cyber_gambler

動畫：idle（1.3s）、happy（2.4s）。缺陷：高 2、中 1、低 1。

| ID | 動畫 | 部件 | 時間 | bbox | 類型 | 嚴重度 | 根因 | 要重跑 | 說明 | 修法 | 證據 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-07-01 | happy | arm_r | t=0.2–1.0s，最大 t=0.333s（轉 125.7°） | [455, 385, 94, 175] | 部件分離 | 高 | animation curve, rig limit | rig → animate → exposure → export | 右側（畫面右）只有袖口的 arm_r 在 happy 轉到 125.7°，整片袖子翻到頭旁邊、跟肩膀分開漂浮（review B 疑似的「淡紫色部件」就是它）。 | motion_overrides.happy 把 arm_r 旋轉限制在 ±15°（或停用此骨頭的揮手），pivot 放在肩膀接縫。 | `C:\Project\char_spine\art_work\before\03_cyber_gambler\happy\light\f02.png`<br>`C:\Project\char_spine\art_work\before\03_cyber_gambler\happy\joints\body__arm_r.png` |
| B-07-02 | happy | body | t=0.400s（f02） | [415, 485, 55, 130] | 補圖雜色 | 高 | inpaint source | prepare-part → exposure → export | 袖子翻開後露出 body 的補圖：灰紫色模糊塗抹，右緣是一條直的切邊。 | 先修上一條（袖子不再翻開，露出就消失）；仍露出的部分做局部補圖。 | `C:\Project\char_spine\art_work\before\03_cyber_gambler\happy\zoom\under_sleeve_f02.png`<br>`C:\Project\char_spine\art_work\before\03_cyber_gambler\_source\zoom\under_sleeve.png` |
| B-07-03 | happy | hair_back, arm_l | t=0.400s（f02） | [35, 430, 75, 80] | 補圖雜色 | 中 | inpaint source | prepare-part → exposure → export | 伸出的手套一動，後面露出 hair_back（replaced）的方形補圖：直的垂直切邊與水平斷層。 | hair_back 在手套後面那一塊局部補圖，沿髮絲方向延伸紋理。 | `C:\Project\char_spine\art_work\before\03_cyber_gambler\happy\zoom\hair_left_f02.png`<br>`C:\Project\char_spine\art_work\before\03_cyber_gambler\_source\zoom\hair_left.png` |
| B-07-04 | happy | hair_back, goggles | t=2.033s | [231, 90, 62, 23] | 破洞 | 低 | mask | prepare-part → rig → animate → exposure → export | 護目鏡上方的頭髮有一塊平直切角的缺口（cleanliness：hair_back 小破洞 4 個，最大 62×23px 就在這裡）。 | prepare-part close_holes 補 hair_back 頂部缺口。 | `C:\Project\char_spine\art_work\before\03_cyber_gambler\happy\joints\head__hair_back.png` |

- idle：細微擺動，未見問題。
- 既有檢查：validator BLOCKED（其餘皆 PASS；spine_import／roundtrip／editable 是試用版限制，與美術無關）。quality.assess 超標：無。細縫最差：(0.123, 'body+hair_back', 'happy')（門檻 0.15）。cleanliness 超標：hair_back 的小破洞 4 超過門檻 2。

## 無法確認

- 這是 Python 模擬算圖，不是 Spine 官方算圖；網格變形、mix、換膚都沒驗。
- 每段只看 12 個均勻時間點加關節最大旋轉那一格；格與格之間的單格閃爍只靠 60fps 骨頭加速度量測（jitter_top）間接檢查。
- 人物 拷贝 leg_l／leg_r 的補圖露出 8.3%／7.4%（repair_priority 高）在 12 格裡沒看到破綻，未列為缺陷；腳被裙子蓋住的部分無法目視確認。
- 人 沒有 quality_report.json（refine 沒對目前的動畫跑過），quality/round_0 裡的兩張圖是舊動畫（happy t=1.7、1.8s，現在 happy 只有 1.2s）留下的。
- 02_cat_girl 的 arm_l 在原圖就看不到（absent），不是修復範圍。
