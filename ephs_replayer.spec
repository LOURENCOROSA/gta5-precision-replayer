# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

dxcam_datas, dxcam_bins, dxcam_hidden = collect_all("dxcam")
comtypes_datas, comtypes_bins, comtypes_hidden = collect_all("comtypes")
mss_datas, mss_bins, mss_hidden = collect_all("mss")

datas = [
    ("assets/ephs_icon.ico", "assets"),
    *dxcam_datas,
    *comtypes_datas,
    *mss_datas,
]

binaries = [
    *dxcam_bins,
    *comtypes_bins,
    *mss_bins,
]

hiddenimports = [
    "PIL._tkinter_finder",
    "tkinter",
    "tkinter.ttk",
    "tkinter.messagebox",
    *dxcam_hidden,
    *comtypes_hidden,
    *mss_hidden,
]

a = Analysis(
    ["main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "unittest"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="EPHS-GTA5-Replayer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/ephs_icon.ico",
)
