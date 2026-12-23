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


def run(cmd, cwd=HERE):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.check_call([str(c) for c in cmd], cwd=str(cwd))


def main():
    gxx = shutil.which("g++")
    if not gxx:
        raise SystemExit("找不到 MinGW-w64 g++，请先安装并加入 PATH。")
    run([gxx, "-shared", "-Os", "-s", "-Wall", "-Wextra",
         "-o", HERE / "mono_bridge.dll", HERE / "mono_bridge.c"])

    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--onefile", "--windowed", "--name", "CellToSingularity_Trainer",
         "--distpath", DIST, "--workpath", BUILD, "--specpath", BUILD,
         "--add-data", f"{HERE / 'mono_bridge.dll'};.",
         HERE / "trainer_app.py"])

    exe = DIST / "CellToSingularity_Trainer.exe"
    ct = DIST / "CellToSingularity_Trainer.CT"
    assert exe.is_file(), f"missing {exe}"
    assert ct.is_file(), f"missing {ct}"
    print(f"BUILD_OK exe={exe.stat().st_size} bytes, ct={ct.stat().st_size} bytes")


if __name__ == "__main__":
    main()
