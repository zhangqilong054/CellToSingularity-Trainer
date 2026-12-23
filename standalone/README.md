# 独立修改器（无 Cheat Engine 依赖）

## 架构

| 文件 | 职责 |
|---|---|
| `mono_bridge.c` | 注入游戏进程内的 Mono 桥接 DLL，通过命名管道 `\\.\pipe\CST_MonoBridge_<pid>` 提供反射与方法调用 |
| `bridge_client.py` | Win32 进程附加、DLL 注入、管道客户端 |
| `trainer_core.py` | 与 `trainer.lua` 同源的业务逻辑：符号解析、场景判定、11 项货币写入、监视与只读探测 |
| `trainer_app.py` | PyQt5 界面、全局热键、定时器 |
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
- `CellToSingularity_Trainer.exe`

## 运行

1. 启动游戏并进入主界面（确保 Mono 已加载）。
2. 双击 `dist/CellToSingularity_Trainer.exe`，状态栏显示「已连接（PID …），Mono 已就绪」。
3. 面板按当前场景只显示对应货币；默认热键 Ctrl+Alt+F1–F11 对应 `trainer.lua` 的行顺序，Ctrl+Alt+H 隐藏窗口。
4. 修改前点「深度备份」。

若连接失败，检查 `trainer_error.log` 与游戏进程位数（当前仅支持 64 位游戏 + 64 位 Python 构建）。
