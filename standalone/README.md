# 独立修改器（无 Cheat Engine 依赖）

适配游戏版本：`52_46`。

## 架构

| 文件 | 职责 |
|---|---|
| `mono_bridge.c` | 注入游戏进程内的 Mono 桥接 DLL，通过命名管道 `\\.\pipe\CST_MonoBridge_<pid>` 提供反射与方法调用 |
| `bridge_client.py` | Win32 进程附加、DLL 注入、管道客户端 |
| `trainer_core.py` | 与 `trainer.lua` 同源的业务逻辑：符号解析、场景判定、11 项货币写入、结构化行当前值 / 槽位探测 / 监视 |
| `trainer_app.py` | PyQt5 界面：表格模型、主界面/诊断分页、单行状态条、系统托盘、全局热键、主题与设置持久化 |
| `i18n.py` | 简体中文 / English 文案与语言切换（`tr(zh, en, **kw)`、系统语言探测、当前语言状态） |
| `build.py` | 编译 DLL + PyInstaller 打包单文件 exe |

与 CE 版的区别：不依赖 Cheat Engine 及其 `MonoDataCollector.dll`；CE Speedhack 倍率功能不可用（其余功能等价）。

## 构建

```bash
python standalone/test_bridge.py
python standalone/test_core.py
QT_QPA_PLATFORM=offscreen python standalone/test_gui.py
python standalone/build.py
```

产物输出到 `dist/`：
- `CellToSingularity_Trainer.CT`
- `CellToSingularity_Trainer.exe`（约 18MB；`build.py` 生成的 spec 会裁掉未使用的软件 OpenGL、ANGLE、QML/Quick、Network/DBus/Svg、翻译文件、多余插件与 OpenSSL，原始 PyQt5 打包约 37MB）

## 界面说明

- **顶栏**：连接状态点与文字（未连接 / 连接中… / 已连接 · PID xxxx）、当前场景；右侧「置顶」「紧凑」「浅色/深色」「隐藏」。重连期间按钮显示「连接中…」。
- **主界面表格**：固定 12 行 × 5 列（货币 / 当前值 / 输入 / 操作 / 热键），切换场景不改变窗口高度。当前值每 1.5 秒刷新并直接显示在行内；当前场景不可用的行置灰并在当前值列提示可用场景；未连接时输入框、行操作、立即保存、深度备份与探测均禁用。
- **输入体验**：输入框回车执行；聚焦自动全选；右键「快捷填充」支持 `×10`、`设为 1e6`、`设为 1e9`、`恢复默认`。诱变剂 / 暗物质在「设为」模式下显示「仅增加」并禁用。
- **热键**：不设默认值。点击热键单元格后按下组合键设置（Esc 取消），再次点击可修改；右键可「清除该热键」，底部「清除热键」一键清空；隐藏 / 显示窗口固定为 `Ctrl+Alt+H`。组合键冲突、被占用或注册失败会在状态条给出红色提示。
- **诊断分页**：8 个 Cry 槽位只读探测结果以 4 列表格展示（槽位 / 名称 / 当前值 / 含义），附探测摘要、`导出日志`（追加到 `probe_log.txt`）与完整操作日志。
- **状态条**：底部单行显示最近一条操作结果，成功为绿色、失败为红色；点击状态条展开诊断页并定位到操作日志。
- **托盘与窗口**：关闭窗口即彻底退出（避免误以为已关闭却仍有残留进程占用 exe）；需要临时隐藏到托盘请使用顶栏「隐藏」按钮或 `Ctrl+Alt+H`，双击托盘图标或托盘菜单「显示 / 隐藏」恢复，托盘菜单「退出」也可彻底结束。
- **持久化**：热键、各行输入值、增加/设为模式、当前分页、置顶、紧凑、主题、语言与窗口位置自动保存到 `QSettings`。
- **多语言**：顶栏语言按钮显示当前语言（`简体中文` / `English`），点击即可切换；表头、货币名、场景名、按钮、Tooltip、托盘菜单、弹窗与操作日志即时刷新，无需重启；首次启动跟随系统语言（非中文系统默认 English）。
- **版本校验**：启动时读取存档 `savedGames.gd` 中的 `saveVersion` 与适配版本 `52_46` 比对；不一致时弹窗提示，仍可继续使用，结果显示在状态条与操作日志中。
- **主题与可访问性**：默认跟随系统浅色/深色，可手动切换；支持高 DPI 缩放；已设置 Tab 顺序，并为禁用项与热键按钮提供说明 Tooltip。

## 运行

1. 启动游戏并进入主界面（确保 Mono 已加载）。
2. 双击 `dist/CellToSingularity_Trainer.exe`，顶栏状态点变绿并显示「已连接 · PID …」与当前场景。
3. 表格按当前场景启用对应货币，其余行置灰并提示；输入数值后点行内按钮、按回车或使用已设置的热键；热键不设默认值，点击热键列自行设置。
4. 修改前先点「深度备份」，「立即保存」可主动落盘；槽位只读探测与操作日志在「诊断」分页。

若连接失败，检查 `trainer_error.log` 与游戏进程位数（当前仅支持 64 位游戏 + 64 位 Python 构建）。

### 常见启动报错

- **`Could not create temporary directory!`**：单文件 exe 需要解压到 `%TEMP%`，若 exe 所在目录被标记为「低完整性级别」（Low Mandatory Level，常见于从浏览器/沙箱解压出的 `E:\MOD` 等目录），Windows 会禁止其写入 `%TEMP%`。修复：把 exe 移到普通目录，或对该目录执行
  `icacls "E:\MOD\CellToSingularity-Trainer" /setintegritylevel "(OI)(CI)Medium"`，然后重新运行 exe。
