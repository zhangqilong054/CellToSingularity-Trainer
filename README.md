简体中文 | [English](README.en.md)

# Cell to Singularity Trainer

《Cell to Singularity》的本地 Windows 修改器工具，适配游戏版本 `52_46`：

| 产物 | 路径 | 依赖 | 说明 |
|---|---|---|---|
| **CE 表** | `dist/CellToSingularity_Trainer.CT` | Cheat Engine 7.x | `LuaScript` 内嵌全部逻辑 |
| **独立修改器** | `dist/CellToSingularity_Trainer.exe` | 无（自包含） | 独立进程附加 + 进程内 Mono 桥接，不依赖 Cheat Engine |

## 货币归属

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

1. 启动游戏，加载 `dist/CellToSingularity_Trainer.CT`（或运行 `dist/CellToSingularity_Trainer.exe`）。
2. 顶栏显示连接状态与当前场景后，货币行内直接显示当前值；不可用货币置灰并提示可用场景。
3. 输入数值，选择「增加」或「设为（覆盖）」，点击行按钮、按回车或使用热键；热键不设默认值，点热键列自行设置。
4. 修改前先点「深度备份」；「立即保存」可主动落盘。CE 版的速度、槽位探测、说明与操作日志收在「高级」折叠区，顶栏可「置顶」/「隐藏 (Ctrl+Alt+H)」；独立版将探测与日志放在「诊断」分页，并支持系统托盘、紧凑模式与浅色/深色主题。
5. 两个版本均支持简体中文 / English：顶栏语言按钮显示当前语言（`简体中文` / `English`），点击即可切换；界面文案、货币名、场景名、提示、弹窗与操作日志即时刷新，选择自动记忆（CE 版存 `lang` 设置，独立版存 `QSettings` 的 `language`）；首次启动跟随系统语言（非中文系统默认 English）。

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

独立版通过注入 `mono_bridge.dll` 在游戏进程内调用 Mono 嵌入 API，以命名管道与宿主通信，等价替代 CE 的 `MonoDataCollector`；不含 CE Speedhack 倍率功能，其余货币、场景显隐、增加/设为、行内实时值、Cry 只读探测与存档按钮均同源。界面采用表格模型 + 主界面/诊断分页、单行状态条、系统托盘、可切换主题与设置持久化。详见 [`standalone/README.md`](standalone/README.md)。

所有写入均为**单次写入**（非冻结/锁定），带上限保护、NaN/∞ 拒绝和写后回读校验。

两个版本启动时都会读取存档 `savedGames.gd` 中的 `saveVersion` 与适配版本 `52_46` 比对：不一致时弹窗提示，仍可继续使用；未读到版本时跳过校验。
