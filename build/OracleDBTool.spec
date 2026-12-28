# -*- mode: python ; coding: utf-8 -*-

import os
from pathlib import Path

block_cipher = None
base_dir = Path(os.path.abspath(SPECPATH)).parent

datas = [
    (str(base_dir / 'config' / 'default_config.json'), 'config'),
    (str(base_dir / 'assets' / 'icon.ico'), 'assets'),
    (str(base_dir / 'assets' / 'image' / 'TUFU-DB-Tools-app.ico'), 'assets/image'),
    (str(base_dir / 'assets' / 'image' / 'TUFU-DB-Tools-64.png'), 'assets/image'),
]

a = Analysis(
    [str(base_dir / 'main.py')],
    pathex=[str(base_dir)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='OracleDBTool',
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
    icon=str(base_dir / 'assets' / 'image' / 'TUFU-DB-Tools-app.ico'),
)
