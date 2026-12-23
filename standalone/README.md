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
- `CellToSingularity_Trainer.exe`（约 18MB；`build.py` 生成的 spec 会裁掉未使用的软件 OpenGL、ANGLE、QML/Quick、Network/DBus/Svg、翻译文件、多余插件与 OpenSSL，原始 PyQt5 打包约 37MB）

## 运行

1. 启动游戏并进入主界面（确保 Mono 已加载）。
2. 双击 `dist/CellToSingularity_Trainer.exe`，状态栏显示「已连接（PID …），Mono 已就绪」。
3. 面板按当前场景显示可用货币；热键不设默认值，点击热键列自行按下组合键设置（再次点击可修改），也可用「清除热键」重置；隐藏窗口固定为 Ctrl+Alt+H。
4. 修改前点「深度备份」。

若连接失败，检查 `trainer_error.log` 与游戏进程位数（当前仅支持 64 位游戏 + 64 位 Python 构建）。

### 常见启动报错

- **`Could not create temporary directory!`**：单文件 exe 需要解压到 `%TEMP%`，若 exe 所在目录被标记为「低完整性级别」（Low Mandatory Level，常见于从浏览器/沙箱解压出的 `E:\MOD` 等目录），Windows 会禁止其写入 `%TEMP%`。修复：把 exe 移到普通目录，或对该目录执行
  `icacls "E:\MOD\CellToSingularity-Trainer" /setintegritylevel "(OI)(CI)Medium"`，然后重新运行 exe。
