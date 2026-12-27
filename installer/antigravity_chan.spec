# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

# Exclude unused build-time / temp files from bundled models
EXCLUDE_NAMES = {"body_clean.png", "tail_extracted.png", "_mmd_smoke_test"}

datas = [
    (str(ROOT / "app" / "web"), "app/web"),
    (str(ROOT / "hooks" / "antigravity_stop_hook.py"), "hooks"),
    (str(ROOT / "install_hook.py"), "."),
]

# Bundle assets/meshy_live2d/*.png
halo_dir = ROOT / "assets" / "meshy_live2d"
if halo_dir.exists():
    for p in halo_dir.glob("*.png"):
        datas.append((str(p), "assets/meshy_live2d"))

# Bundle raw master icon PNG if present (used for tray icon fallback)
master_png = halo_dir / "raw" / "00_master.png"
if master_png.exists():
    datas.append((str(master_png), "assets/meshy_live2d/raw"))

# Bundle models/ preserving exact folder tree, skipping temporary extraction artifacts
models_dir = ROOT / "models"
for p in models_dir.rglob("*"):
    if not p.is_file():
        continue
    if any(part in EXCLUDE_NAMES for part in p.relative_to(models_dir).parts):
        continue
    rel_parent = p.relative_to(ROOT).parent.as_posix()
    datas.append((str(p), rel_parent))

a = Analysis(
    [str(ROOT / "app" / "mascot_app.py")],
    pathex=[str(ROOT), str(ROOT / "app"), str(ROOT / "hooks")],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "control_panel",
        "notification_watcher",
        "updater",
        "version",
        "antigravity_stop_hook",
        "install_hook",
        "winreg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "rembg",
        "onnxruntime",
        "numba",
        "llvmlite",
        "scipy",
        "pymatting",
        "matplotlib",
        "tkinter",
        "unittest",
        "pytest",
        "PIL",
        "numpy",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Antigravity-chan",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "installer" / "app_icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Antigravity-chan",
)
