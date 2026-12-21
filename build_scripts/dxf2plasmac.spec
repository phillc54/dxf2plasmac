# -*- mode: python -*-
# pyright: reportUndefinedVariable=false

import glob
import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None

raw_version = os.environ.get('APP_VERSION', '0.1.0').lstrip('v')
app_version = raw_version if raw_version and raw_version[0].isdigit() else '0.1.0'

root = os.path.join(os.getcwd(), 'd2p')
main_script = os.path.join(root, 'dxf2plasmac.py')
assets = os.path.join(root, 'assets')
app_icon = os.path.join(assets, 'dxf2plasmac.icns')

qt_api = os.environ.get('QT_API', 'pyqt6').lower()
if qt_api == 'pyqt5':
    qt_pkg = 'PyQt5'
    qt_excludes = ['PyQt6', 'PySide2', 'PySide6', 'tkinter']
else:
    qt_pkg = 'PyQt6'
    qt_excludes = ['PyQt5', 'PySide2', 'PySide6', 'tkinter']

qt_datas, qt_binaries, qt_hiddenimports = collect_all(qt_pkg)

datas = [
    (assets, 'assets'),
    *collect_data_files('ezdxf'),
    *qt_datas,
]

# Prefer conda-forge's OpenSSL libraries (built against an older glibc sysroot)
# over the Ubuntu 24.04 runner's system OpenSSL which requires GLIBC_2.38
conda_lib_dir = os.path.join(sys.prefix, 'lib')
conda_ssl_libs = [
    (lib, '.')
    for pattern in ('libcrypto.so*', 'libssl.so*')
    for lib in glob.glob(os.path.join(conda_lib_dir, pattern))
    if not os.path.islink(lib)
]

binaries = [
    *conda_ssl_libs,
    *qt_binaries,
]

hiddenimports = [
    qt_pkg,
    f'{qt_pkg}.sip',
    *qt_hiddenimports,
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
    excludes=qt_excludes,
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
