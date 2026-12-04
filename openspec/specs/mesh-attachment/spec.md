# mesh-attachment Specification

## Purpose

讓部件以 Spine 3.8.99 的 mesh attachment 輸出，可依骨架變形，並控制全角色的三角面數。

## Requirements

### Requirement: Mesh 預設關閉且不影響既有輸出
系統 SHALL 提供 Mesh 的啟用與停用，預設停用。停用時輸出 MUST 與加入本功能前逐位元相同。

#### Scenario: 停用時不變
- **WHEN** 以 Mesh 停用對既有角色重新匯出
- **THEN** Spine JSON、Atlas 與貼圖的雜湊與加入本功能前相同

### Requirement: 全角色目標三角面數
啟用時使用者 SHALL 能指定全角色目標三角面數（100～10,000）與個別部件的密度；系統依輪廓複雜度與變形需求分配到各部件，並回報目標面數、實際面數、頂點數與受影響部件。範圍外的數值 MUST 被拒絕。

#### Scenario: 指定 2,000 面
- **WHEN** 目標設為 2,000
- **THEN** 實際總面數不超過 2,000，回報各部件的面數與頂點數

#### Scenario: 到不了目標
- **WHEN** 目標超過該角色或 runtime 能安全支援的面數
- **THEN** 系統輸出可支援的最大值，回報實際面數、原因與可用範圍，不輸出不合法的資料

### Requirement: 網格是合法且貼合輪廓的
產生的網格 MUST 滿足：頂點在部件圖片範圍內、沒有退化或重複的三角形、三角形不跨越部件的透明區域、UV 對應原始貼圖。系統 MUST NOT 以無效三角形或無意義的細分湊足面數。

#### Scenario: 拓樸檢查
- **WHEN** 對任一啟用 Mesh 的部件執行網格驗收
- **THEN** 退化三角形、重複三角形、越界頂點與落在透明區的三角形數量都是 0

#### Scenario: 初始姿勢與原圖一致
- **WHEN** 以 mesh 算出初始姿勢的畫面
- **THEN** 與 region 輸出的初始姿勢畫面差異在既有門檻內

### Requirement: 自適應與均勻兩種配置
系統 SHALL 提供自適應（依輪廓與關節加密）與均勻兩種網格配置；剛性道具預設維持 region。

#### Scenario: 剛性道具
- **WHEN** 角色有標為剛性的道具部件
- **THEN** 該部件維持 region attachment，除非使用者明確對它啟用 Mesh

### Requirement: 骨架權重
需要變形的部件 SHALL 輸出加權網格；每個頂點的權重和 MUST 為 1，影響它的骨骼數 MUST 在 runtime 支援的上限內；不需要變形的部件 MUST 只綁定單一骨骼。

#### Scenario: 權重正規化
- **WHEN** 檢查任一加權網格
- **THEN** 每個頂點的權重和與 1 的差小於 0.001

#### Scenario: 動畫中不翻面
- **WHEN** 以官方 3.8.99 runtime 取樣全部動畫
- **THEN** 沒有三角形的面積正負號相對初始姿勢反轉

### Requirement: Spine 3.8.99 相容
啟用 Mesh 的輸出 MUST 能被官方 3.8.99 runtime 解析並由官方 Skeleton Viewer 播放；骨骼的一致性門檻不變。系統 SHALL 記錄 100、500、2,000、5,000、10,000 各級距的實際面數、產生時間、檔案大小與是否可載入。現況（v1.5.2 PoC）：官方 3.8.99 runtime 解析與官方 Viewer 擷取用的是 Mesh 關閉的輸出；Mesh 開啟時的官方 Viewer 實播與記憶體沒有量，各級距只量了面數、產生時間與檔案大小。

#### Scenario: 官方 runtime 解析
- **WHEN** 以官方 3.8.99 runtime 載入啟用 Mesh 的輸出
- **THEN** 解析成功，mesh 的頂點數與三角形數與輸出紀錄相同

### Requirement: 變形後重新計算露出範圍
啟用 Mesh 後，露出範圍 MUST 依實際變形後的輪廓計算，MUST NOT 沿用只對剛性部件成立的結果。

#### Scenario: 彎曲露出新區域
- **WHEN** 一個部件因網格變形露出原本被遮住的區域
- **THEN** 該區域列入露出範圍並經品質檢查
