# 货币与场景归属映射

依据 `_probe/calculator.il.txt`（`Calculator::UpdateStat` / `ForceUpdateScience`）、`iteminfo.il.txt`、`ltecontroller.il.txt`、`savesystem.il.txt` 与真机验证（游戏版本 `52_46`）整理。

## Cry 结构体槽位

`Cry` 由 `Calculator` 的 bank 指针访问；`backingA/backingB` 为 BigDouble（mantissa double + exponent int64 + cache double），`c..h` 为 double。

| # | 字段 | 主模拟 | 中生代山谷 | 超越 | 探索活动 |
|---:|---|---|---|---|---|
| 0 | `backingA` | 熵 `stat_entropy` | 不更新 | 星尘 `stat_stardust` | 活动货币① `stat_currency_event` |
| 1 | `backingB` | 想法 | 想法（不更新） | 超越能量 `stat_energy` | 活动货币② `stat_currency_event_2` |
| 2 | `c` | 达尔文元素（推断） | — | — | — |
| 3 | `d` | 元比特 | 元比特 | — | — |
| 4 | `e` | 知识结算缓冲（非 UI 余额） | 诱变剂结算缓冲 | 暗物质 `stat_dark_matter` | 活动货币③（活动货币数 ≥ 3 时） |
| 5 | `f` | — | 化石 `stat_currency` | — | 活动货币④（活动货币数 = 4 时） |
| 6 | `g` | **知识**（`bank_g`） | — | — | — |
| 7 | `h` | 未确认 | 未确认 | 未确认 | 未确认 |

## 已接入面板的货币

| 面板项 | 场景 | 写入接口 | 模式 |
|---|---|---|---|
| Logits | 通用 | `DooberAndLogitsDebugMenuController::ModifyLogits(double,bool)` | 增加 / 设为 |
| 达尔文元素 | 通用 | `DarwiniumDebugMenuController::ModifyDarwiniumAmount(double,bool)` | 增加 / 设为 |
| 熵 | 主模拟 | `Cry.backingA` | 增加 / 设为 |
| 星尘 | 超越 | `Cry.backingA` | 增加 / 设为 |
| 想法 | 主模拟 | `Cry.backingB` | 增加 / 设为 |
| 元比特 | 主模拟 | `Cry.d` | 增加 / 设为 |
| 知识 | 主模拟 | `Cry.g`（`bank_g`） | 增加 / 设为 |
| 化石 | 中生代山谷 | `Cry.f` | 增加 / 设为 |
| 诱变剂 | 中生代山谷 | `DebugController::GiveScience(double)` → `stat_stored_muta` | 仅增加 |
| 暗物质 | 超越 | `DebugController::GiveDarkmatter(double)` → `stat_stored_dark` | 仅增加 |
| 探索活动货币① | 探索活动 | `Cry.backingA`（BigDouble） | 增加 / 设为 |
| 探索活动货币② | 探索活动 | `Cry.backingB`（BigDouble） | 增加 / 设为 |
| 探索活动货币③ | 探索活动（`currencyCount` ≥ 3） | `Cry.e`（double） | 增加 / 设为 |
| 探索活动货币④ | 探索活动（`currencyCount` = 4） | `Cry.f`（double） | 增加 / 设为 |

## 关键辨析

- **`Cry.e` 不是主模拟 UI 知识余额**：`LteController::TryFixMutagenPre` 中它被称为 `mutagen`（诱变剂结算缓冲）；`ItemInfo["stat_science"].ownedDouble` 是累计诱变剂 `totalMutagen`。
- **主模拟知识在 `Cry.g`**：`ItemInfo::MaxPlayerCanBuy` 以 `bank.g` 支付知识升级；`LegacyMutagenSaveRepair` 将溢出诱变剂返还给 Knowledge 时写 `bank_g`。
- **熵与星尘共用 `Cry.backingA`**：二者在不同场景含义不同（主模拟为熵、超越为星尘），独立成行、按场景分别启用，避免玩家误解为同一货币。
- **探索活动与主模拟共用 `Cry.a/b`**：活动场景禁用「熵」「星尘」「想法」，必须通过活动货币项写入。
- **探索活动货币数量与名称是动态的**：服务器下发的 `LTEData.currencyCount` 决定本次活动的货币数量（1~4），`LTEData.currencyOne..Four`（Sprite）的 `get_name()` 给出图标名（实测 `EmojiTwo_4/5/13/14`）。`BankGroupUI::Update` 的活动分支直接显示 `Cry.a/b/e/f`；修改器在连接后读取 `LteServer._instance → loadedData → LTEData`，按数量动态生成 1~4 个活动货币行，未连接或读取失败时回退默认 2 行。
- **活动货币③④ 无 `ItemInfo` 统计键**：`Calculator::UpdateStat` 的活动分支只同步 `stat_currency_event → Cry.a` 与 `stat_currency_event_2 → Cry.b`；`Cry.e/f` 只被银行 UI 直接显示，写入第 3/4 种货币会改变银行显示值，但不会推进依赖 `ItemInfo` 统计的任务进度。
- **修改器只显示当前场景可用的货币**：已连接且场景已知时，界面仅列出 `visible_items(scene)`（基础货币 + 当前场景货币 + 当前活动启用的活动货币行），行连续排列、窗体高度随行数收缩；未连接或场景未知时显示全部行（基础 10 + 当前活动 1~4）。隐藏行的输入与热键保留在模型中，切回场景即恢复。
- **星座货币**：存档中只有 `stat_constellation_currency` 键，无 `Cry` 槽位或写入方法证据，仅任务奖励获得，未接入。

## 上限与校验

- Logits / 达尔文元素：double 上限约 `1.8e308`；源码作弊检测阈值 500000。
- BigDouble 类（熵/星尘/想法/活动货币）：指数上限 1002（约 `1e1003`）。
- 元比特：作弊检测阈值约 `1e75`。
- 全部写入为单次触发，不做定时器冻结；写后回读校验，异常值拒绝写入。
