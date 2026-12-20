# -*- mode: python -*-
# import os
#
# from PyInstaller.utils.hooks import (
#     collect_data_files,
#     collect_submodules,
# )
#
# raw_version = os.environ.get('APP_VERSION', '0.1.0').lstrip('v')
# # Fallback if triggered manually from a branch name like 'main'
# app_version = raw_version if raw_version[0].isdigit() else '0.1.0'
#
# block_cipher = None
#
# root = os.path.join(os.getcwd(), 'd2p')
# main_script = os.path.join(root, 'dxf2plasmac.py')
# assets = os.path.join(root, 'assets')
# app_icon = os.path.join(assets, 'dxf2plasmac.icns')
#
# datas = [
#     (assets, 'assets'),
#     *collect_data_files('ezdxf'),  # Ensures text2path fonts/resources are bundled
# ]
#
# hiddenimports = [
#     'PyQt6',
#     'PyQt6.sip',
#     'PyQt6.QtCore',
#     'PyQt6.QtGui',
#     'PyQt6.QtWidgets',
#     *collect_submodules('qtpy'),
# ]
#
# a = Analysis(
#     [main_script],
#     pathex=[root],
#     binaries=[],
#     datas=datas,
#     hiddenimports=hiddenimports,
#     hookspath=[],
#     hooksconfig={},
#     runtime_hooks=[],
#     # Prevent qtpy from pulling in other Qt wrappers if present
#     excludes=['PyQt5', 'PySide2', 'PySide6', 'tkinter'],
#     win_no_prefer_redirects=False,
#     win_private_assemblies=False,
#     cipher=block_cipher,
#     noarchive=False,
# )

import os
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None

raw_version = os.environ.get('APP_VERSION', '0.1.0').lstrip('v')
app_version = raw_version if raw_version and raw_version[0].isdigit() else '0.1.0'

root = os.path.join(os.getcwd(), 'd2p')
main_script = os.path.join(root, 'dxf2plasmac.py')
assets = os.path.join(root, 'assets')
app_icon = os.path.join(assets, 'dxf2plasmac.icns')

pyqt6_datas, pyqt6_binaries, pyqt6_hiddenimports = collect_all('PyQt6')

datas = [
    (assets, 'assets'),
    *collect_data_files('ezdxf'),
    *pyqt6_datas,
]

binaries = [
    *pyqt6_binaries,
]

hiddenimports = [
    'PyQt6',
    'PyQt6.sip',
    *pyqt6_hiddenimports,
    *collect_submodules('qtpy'),
]

a = Analysis(
    [main_script],
    pathex=[root],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt5', 'PySide2', 'PySide6', 'tkinter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='dxf2plasmac',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False, # Set to True if you want a command prompt to show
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
    name='dxf2plasmac',
)

icon = app_icon if os.path.exists(app_icon) else None

app = BUNDLE(
    coll,
    name='dxf2plasmac.app',
    icon=icon,
    bundle_identifier='com.local.dxf2plasmac',
    info_plist={
        'NSPrincipalClass': 'NSApplication',
        'NSAppleScriptEnabled': False,
        'CFBundleShortVersionString': app_version,
        'CFBundleVersion': app_version,
    },
)
