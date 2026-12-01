# half-body-template Specification

## Purpose

讓半身與截切式構圖的角色也能得到骨架與動畫，使用適合該構圖的模板，而不是被判為不支援或被補上原圖沒有的下半身。

## Requirements

### Requirement: 依圖片內容判定構圖類型
系統 SHALL 依圖片內容把角色判為全身、半身或截切式，判定結果與依據 MUST 寫入分析輸出。判定 MUST NOT 依賴檔名。

#### Scenario: 腰部以下被畫面切掉
- **WHEN** 角色在畫面下緣被切斷且看不到腿
- **THEN** 分析輸出標為半身，並記錄被切斷的位置

#### Scenario: 全身角色
- **WHEN** 角色的腳完整出現在畫面內
- **THEN** 分析輸出標為全身，流程與 v1.2.1 相同

#### Scenario: 改檔名
- **WHEN** 同一張圖改成任意檔名重跑
- **THEN** 判定結果相同

### Requirement: 半身角色不產生下半身
半身與截切式角色 MUST NOT 被補上原圖不存在的腿或下半身，也 MUST NOT 建立對應的骨頭。被畫面切斷的邊緣 MUST 保持為切斷，不向外延伸。

#### Scenario: 半身角色的輸出
- **WHEN** 半身角色完成流程
- **THEN** Spine JSON 沒有腿的骨頭與插槽，圖層沒有超出原圖下緣的內容

### Requirement: 半身動畫模板
半身角色 SHALL 取得 Idle 與 Happy 兩段動畫，動作由上半身完成：重心與呼吸起伏、頭部、手臂、頭髮與服飾的跟隨。整體 MUST NOT 跳離畫面下緣而露出被切斷的邊。

#### Scenario: 半身 Happy
- **WHEN** 半身角色產生 Happy 動畫
- **THEN** 動畫中被切斷的下緣始終留在原圖下緣之下或與之對齊，頭與手臂有可見的動作

#### Scenario: 循環
- **WHEN** 播放半身的 Idle 與 Happy
- **THEN** 首尾影格相接沒有跳動

### Requirement: 全身角色行為不變
全身角色的骨架與動畫 MUST 與加入半身模板前相同。

#### Scenario: 既有角色回歸
- **WHEN** 以原有引擎重跑四張面試圖
- **THEN** 骨架與動畫輸出與 v1.2.1 相同
