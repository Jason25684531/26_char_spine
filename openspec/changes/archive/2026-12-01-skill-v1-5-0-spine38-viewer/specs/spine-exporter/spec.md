## MODIFIED Requirements

### Requirement: 輸出 Spine JSON 與圖片
系統 SHALL 輸出 Spine 3.8.99 格式的 `spine/character.json` 與 `spine/images/`，JSON MUST 含有 `skeleton`、`bones`、`slots`、`skins`、`animations`，且每個附件 MUST 對應到 `images/` 內存在的同名 PNG。Spine 3.8.99 是唯一的正式輸出規格，系統 MUST NOT 輸出 4.x 格式。

#### Scenario: 結構完整
- **WHEN** 對完成骨架與動畫的角色執行 export
- **THEN** JSON 的骨頭以 root 開頭且父骨頭排在子骨頭之前，每個插槽對應到存在的骨頭與 default skin 內的附件，每個附件的寬高等於對應 PNG 的實際尺寸

#### Scenario: 指定版本
- **WHEN** 執行 `c2s export` 而不指定版本
- **THEN** `skeleton.spine` 為 `3.8.99`

#### Scenario: 拒絕 4.x
- **WHEN** 匯出器被要求輸出 4.x 版本（例如 4.3.26）
- **THEN** 匯出失敗，訊息說明只支援 3.8.x，且不寫出任何 JSON；`c2s` 不提供選擇輸出版本的選項

#### Scenario: 與官方匯出檔的鍵名一致
- **WHEN** 檢查輸出的 JSON
- **THEN** rotate 關鍵格使用 `angle`（沒有 `value`），曲線只以 `"stepped"` 或 `curve`／`c2`／`c3`／`c4` 四個數字表示（沒有陣列形式的曲線），且官方 3.8 runtime 能解析而不報錯

#### Scenario: 圖片不變
- **WHEN** 對 v1.4.1 的工作目錄重新 export
- **THEN** `spine/images/` 內每個 PNG 的 SHA-256 與 v1.4.1 相同，`rig.json`、`animations.json`、`layers/` 沒有被改寫

## ADDED Requirements

### Requirement: 曲線依 3.8 規則轉換且不退化為線性
匯出器 SHALL 把 `animations.json` 的每條 bezier 轉成 3.8 的正規化曲線。可以精確表示的區段 MUST 精確換算；無法以單一曲線表示的區段（translate／scale 的 x、y 曲線不成比例）MUST 以插入中間關鍵格的方式細分，細分後每段仍是 bezier。系統 MUST NOT 把原本是 bezier 的區段改成線性或 stepped，也 MUST NOT 只改 `skeleton.spine` 字串而保留 4.x 的資料格式。

#### Scenario: 單一 channel 精確換算
- **WHEN** 匯出一條 rotate timeline
- **THEN** 原有關鍵格的時間與角度都保留，每個 bezier 關鍵格都有正規化曲線；3.8 的折線近似誤差低於細分門檻的區段不新增關鍵格

#### Scenario: x、y 曲線不同的區段
- **WHEN** 匯出一個 x 與 y 曲線不成比例的 translate 區段
- **THEN** 原有關鍵格的時間與數值都保留，區段內新增的關鍵格讓 3.8 取樣結果與原曲線的差不超過凍結的細分門檻，新增的關鍵格數量寫入匯出報告

#### Scenario: 無法在門檻內表示
- **WHEN** 某個區段細分到 1/240 秒仍超過門檻
- **THEN** 匯出失敗並指出動畫、骨頭與時間，不寫出 JSON

#### Scenario: 旋轉差超過 180 度
- **WHEN** 相鄰兩個 rotate 關鍵格的差值絕對值大於或等於 180°
- **THEN** 匯出器插入中間關鍵格，使官方 3.8 runtime 的旋轉方向與原設計相同

#### Scenario: 原本就是線性或 stepped
- **WHEN** 來源關鍵格沒有曲線或是 `stepped`
- **THEN** 輸出維持相同的內插方式

### Requirement: 內建取樣採用 3.8 規則
內建預覽與動畫壓力量測 SHALL 以 3.8 runtime 的規則（10 段折線近似的 bezier、最短路徑旋轉）對 `spine/character.json` 取樣，其結果 MUST 與官方 3.8 runtime 的取樣結果一致。

#### Scenario: 與官方 runtime 一致
- **WHEN** 對同一個 JSON 以內建取樣與官方 runtime 取樣器各取 60 fps 的骨頭世界變換
- **THEN** 兩者每一格每根骨頭的座標差不超過 0.001 px、旋轉差不超過 0.001°
