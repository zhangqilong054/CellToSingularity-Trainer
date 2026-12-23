# Cell to Singularity Trainer

面向 Windows 版《Cell to Singularity》的本地修改器工程，提供两种形态的同源产物：

| 产物 | 路径 | 依赖 | 说明 |
|---|---|---|---|
| **CE 表** | `dist/CellToSingularity_Trainer.CT` | Cheat Engine 7.x | `LuaScript` 内嵌全部逻辑，已真机验证可用 |
| **独立修改器** | `dist/CellToSingularity_Trainer.exe` | 无（自包含） | 独立进程附加 + 进程内 Mono 桥接，不依赖 Cheat Engine |

> 仅用于单机本地存档的数值实验。修改前请先点「深度备份」，并自行承担存档风险。

## 货币归属（已真机确认）

| 场景 | 货币 | 写入目标 |
|---|---|---|
| 通用 | Logits | `ModifyLogits(double,bool)` |
| 通用 | 达尔文元素 | `ModifyDarwiniumAmount(double,bool)` |
| 主模拟 | 熵 | `Cry.backingA`（BigDouble） |
| 主模拟 | 想法 | `Cry.backingB`（BigDouble） |
| 主模拟 | 元比特 | `Cry.d`（double） |
| 主模拟 | 知识 | `Cry.g`（`bank_g`） |
| 中生代山谷 | 化石 | `Cry.f` |
| 中生代山谷 | 诱变剂 | `GiveScience(double)` → `stat_stored_muta` |
| 超越 | 星尘 | `Cry.backingA`（BigDouble） |
| 超越 | 暗物质 | `GiveDarkmatter(double)` → `stat_stored_dark` |
| 探索活动 | 活动货币①② | `Cry.backingA` / `Cry.backingB`（BigDouble） |

星座货币仅任务奖励获得，未接入。面板按当前场景自动只显示对应货币行。

详见 [`docs/CURRENCY_MAP.md`](docs/CURRENCY_MAP.md)。

## 目录结构

```
.
├── CellToSingularity_Trainer.CT   # CE 表源文件（build_ct.py 的输出）
├── trainer.lua                    # CE 表内嵌 Lua 主逻辑
├── smoke_test.lua / test_lua.py   # CE API 桩冒烟测试与单元测试
├── build_ct.py / check_lua.py / run_lua.py  # 打包与验证工具
├── standalone/                    # 独立修改器源码（C 桥接 DLL + Python 宿主）
├── dist/                          # 交付产物：CT 表 + 独立 exe
├── docs/                          # 货币映射与逆向证据说明
└── _probe/                        # IL dump / 字符串与字段扫描等逆向材料
```

## 快速使用

1. 启动游戏，加载 `dist/CellToSingularity_Trainer.CT`（或 `dist/CellToSingularity_Trainer.exe`）。
2. 顶栏显示已连接与当前场景后，货币行内直接显示当前值；不可用货币置灰并提示可用场景。
3. 输入数值，选择「增加」或「设为（覆盖）」，点击行按钮、按回车或使用热键；热键不设默认值，点热键列自行设置。
4. 修改前建议先点「深度备份」；「立即保存」可主动落盘。速度、槽位探测、说明与操作日志收在「高级」折叠区；顶栏可「置顶」/「隐藏 (Ctrl+Alt+H)」。

## 构建与验证

```bash
# CE 表：语法 / 单元 / 冒烟 / 一致性验证
python check_lua.py trainer.lua
python check_lua.py smoke_test.lua
python test_lua.py
python run_lua.py smoke_test.lua
python build_ct.py

# 独立修改器：协议自测 / 业务层单测 / GUI 冒烟 / 打包
python -u standalone/test_bridge.py
python standalone/test_core.py
QT_QPA_PLATFORM=offscreen python standalone/test_gui.py
python standalone/build.py
```

独立版通过注入 `mono_bridge.dll` 在游戏进程内调用 Mono 嵌入 API，以命名管道与宿主通信，等价替代 CE 的 `MonoDataCollector`；不含 CE Speedhack 倍率功能，其余货币、场景显隐、增加/设为、实时监视、Cry 只读探测与存档按钮均同源。详见 [`standalone/README.md`](standalone/README.md)。

所有写入均为**单次写入**（非冻结/锁定），带上限保护、NaN/∞ 拒绝和写后回读校验。
