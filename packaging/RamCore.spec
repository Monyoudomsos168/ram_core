# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for RamCore.

Build from the project root:

    python packaging/make_icon.py
    pyinstaller packaging/RamCore.spec --noconfirm

Produces dist/RamCore/RamCore.exe (one-dir).

Why one-dir and not one-file
----------------------------
RamCore spawns one process per CPU worker — often 16 or more. A one-file build
re-runs the bootloader for every child; even though PyInstaller lets children
share the parent's unpacked directory, startup is measurably slower and the
failure modes are worse. One-dir starts fast and is far easier to debug when a
user reports a problem. Zip dist/RamCore for distribution, or set ONEFILE=1 to
build a single .exe anyway.
"""

import os
import sys
from pathlib import Path

sys.setrecursionlimit(5000)

ROOT = Path(SPECPATH).parent
ONEFILE = os.environ.get("ONEFILE") == "1"
ICON = str(ROOT / "packaging" / "ramcore.ico")


def _glfw_binaries():
    """glfw loads glfw3.dll through ctypes, which PyInstaller cannot trace.

    Without this the 3D load and the OpenGL half of the System report fail on
    every machine that runs the packaged build. glfw looks for the DLL beside
    its own __file__, so the destination must be the 'glfw' package directory.
    msvcr120.dll goes with it: glfw loads that first and gives up on the pair
    if it is missing.
    """
    try:
        import glfw
    except ImportError:
        print("WARNING: glfw is not installed - the 3D load will be unavailable.")
        return []

    package = Path(glfw.__file__).parent
    found = []
    for name in ("glfw3.dll", "msvcr120.dll"):
        dll = package / name
        if dll.is_file():
            found.append((str(dll), "glfw"))
        elif name == "glfw3.dll":
            print(f"WARNING: {dll} not found - the 3D load will be unavailable.")
    return found


a = Analysis(
    [str(ROOT / "run_gui.py")],
    pathex=[str(ROOT)],
    binaries=_glfw_binaries(),
    datas=[],
    # Loads import their heavy dependencies lazily inside the worker process,
    # so PyInstaller's static analysis cannot see them from the entry point.
    # Anything missing at runtime is reported as a skipped load, not a crash.
    hiddenimports=[
        "pyopencl",
        "OpenGL",
        "OpenGL.GL",
        "OpenGL.platform.win32",
        "OpenGL.arrays.ctypesarrays",
        "OpenGL.arrays.numpymodule",
        "OpenGL.arrays.lists",
        "OpenGL.arrays.numbers",
        "OpenGL.arrays.strings",
        "glfw",
        "numpy",
        "psutil",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Trimmed to keep the download small; none of these are used.
    excludes=[
        "tkinter", "matplotlib", "pandas", "scipy", "IPython", "pytest",
        "PIL", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore",
        "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization",
        "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql",
        "PySide6.QtTest", "PySide6.QtDesigner",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name="RamCore",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        runtime_tmpdir=None,
        console=False,          # windowed: workers must never touch stdout
        disable_windowed_traceback=False,
        icon=ICON,
        version=str(ROOT / "packaging" / "version_info.txt"),
    )
else:
    exe = EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name="RamCore",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=ICON,
        version=str(ROOT / "packaging" / "version_info.txt"),
    )
    coll = COLLECT(
        exe, a.binaries, a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="RamCore",
    )
