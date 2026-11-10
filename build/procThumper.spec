# procThumper.spec
# Run from project root: pyinstaller build/procThumper.spec
#
# Build on the TARGET platform — PyInstaller does not cross-compile.
#   macOS : bash build/build_macos.sh
#   Windows: build\build_windows.bat
#   Linux  : bash build/build_linux.sh

import sys
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

block_cipher = None

# ---------------------------------------------------------------------------
# Root paths — SPECPATH is the directory containing this .spec file (build/).
# Project root is one level up.
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# ---------------------------------------------------------------------------
# Data files
# ---------------------------------------------------------------------------
datas = []
datas += collect_data_files("pyqtgraph")
datas += collect_data_files("onnxruntime")

# Bundle the ONNX model
model_path = os.path.join(PROJECT_ROOT, "src", "procthumper", "assets", "model", "mobilenetv2.onnx")
if os.path.exists(model_path):
    datas += [(model_path, os.path.join("assets", "model"))]

# ---------------------------------------------------------------------------
# Dynamic libraries
# ---------------------------------------------------------------------------
binaries = []
if sys.platform == "darwin":
    try:
        binaries += collect_dynamic_libs("metalcompute")
    except Exception:
        pass
else:
    try:
        binaries += collect_dynamic_libs("pyopencl")
    except Exception:
        pass

# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------
hiddenimports = [
    "onnxruntime.capi._pybind_state",
    "psutil",
    "psutil._pslinux",
    "psutil._psmacos",
    "psutil._pswindows",
    "pyqtgraph.graphicsItems",
    "numpy",
    "colorsys",
    "plistlib",
]

if sys.platform == "darwin":
    hiddenimports += ["metalcompute"]
elif sys.platform == "win32":
    hiddenimports += ["pyopencl", "pynvml", "wmi"]
else:  # Linux
    hiddenimports += ["pyopencl", "pynvml"]

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------
a = Analysis(
    [os.path.join(PROJECT_ROOT, "src", "procthumper", "main.py")],
    pathex=[PROJECT_ROOT, os.path.join(PROJECT_ROOT, "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "matplotlib", "scipy", "sklearn", "pandas",
        "IPython", "jupyter", "notebook",
        "tkinter", "_tkinter",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# ---------------------------------------------------------------------------
# Platform-specific output
# ---------------------------------------------------------------------------
if sys.platform == "darwin":
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="procThumper",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )

    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=True,
        upx_exclude=[],
        name="procThumper",
    )

    app = BUNDLE(
        coll,
        name="procThumper.app",
        icon=None,
        bundle_identifier="com.procthumper.app",
        info_plist={
            "NSPrincipalClass": "NSApplication",
            "NSAppleScriptEnabled": False,
            "CFBundleDisplayName": "procThumper",
            "CFBundleVersion": "1.0.0",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )

else:
    # Windows and Linux: single-directory build
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="procThumper",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=None,
    )
