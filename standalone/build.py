"""Build the standalone trainer: compile mono_bridge.dll and package a single exe."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = ROOT / "dist"
BUILD = HERE / "build"

# 只保留 QtWidgets 运行所需组件：去掉软件 OpenGL、ANGLE、QML/Quick、Network、DBus、Svg、
# 翻译文件、多余平台/图片插件，以及未使用的 OpenSSL，单文件 exe 约 37MB -> 约 17MB。
SPEC_TEMPLATE = r'''# -*- mode: python ; coding: utf-8 -*-
# 由 standalone/build.py 生成，请勿手改。

APP = {app!r}
DLL = {dll!r}

DROP_DLLS = {{
    "opengl32sw.dll", "d3dcompiler_47.dll", "libegl.dll", "libglesv2.dll",
    "qt5quick.dll", "qt5qml.dll", "qt5qmlmodels.dll", "qt5websockets.dll",
    "qt5network.dll", "qt5dbus.dll", "qt5svg.dll", "libcrypto-3-x64.dll",
}}


def keep_entry(name):
    low = name.replace("/", "\\").lower()
    base = low.rsplit("\\", 1)[-1]
    if base in DROP_DLLS:
        return False
    if low.startswith("pyqt5\\qt5\\translations\\"):
        return False
    if low.startswith("pyqt5\\qt5\\plugins\\"):
        if low.startswith("pyqt5\\qt5\\plugins\\platforms\\"):
            return base == "qwindows.dll"
        if low.startswith("pyqt5\\qt5\\plugins\\styles\\"):
            return base == "qwindowsvistastyle.dll"
        return False
    return True


a = Analysis(
    [APP],
    datas=[(DLL, ".")],
    excludes=["ssl", "_ssl"],
    noarchive=False,
)
a.binaries = [b for b in a.binaries if keep_entry(b[0])]
a.datas = [d for d in a.datas if keep_entry(d[0])]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CellToSingularity_Trainer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
'''


def run(cmd, cwd=HERE):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.check_call([str(c) for c in cmd], cwd=str(cwd))


def main():
    gxx = shutil.which("g++")
    if not gxx:
        raise SystemExit("找不到 MinGW-w64 g++，请先安装并加入 PATH。")
    try:
        run([gxx, "-shared", "-Os", "-s", "-Wall", "-Wextra",
             "-o", HERE / "mono_bridge.dll", HERE / "mono_bridge.c"])
    except subprocess.CalledProcessError as e:
        raise SystemExit(
            "编译 mono_bridge.dll 失败：若提示 Permission denied，说明游戏进程仍占用该 DLL，"
            "请先关闭游戏再重新运行 build.py。"
        ) from e

    BUILD.mkdir(parents=True, exist_ok=True)
    spec = BUILD / "CellToSingularity_Trainer.spec"
    spec.write_text(
        SPEC_TEMPLATE.format(app=str(HERE / "trainer_app.py"), dll=str(HERE / "mono_bridge.dll")),
        encoding="utf-8",
    )
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--distpath", DIST, "--workpath", BUILD, spec])

    exe = DIST / "CellToSingularity_Trainer.exe"
    ct = DIST / "CellToSingularity_Trainer.CT"
    assert exe.is_file(), f"missing {exe}"
    assert ct.is_file(), f"missing {ct}"
    print(f"BUILD_OK exe={exe.stat().st_size} bytes ({exe.stat().st_size / 1048576:.1f} MB), "
          f"ct={ct.stat().st_size} bytes")


if __name__ == "__main__":
    main()
