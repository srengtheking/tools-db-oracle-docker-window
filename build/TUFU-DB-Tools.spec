# -*- mode: python ; coding: utf-8 -*-
# Used by build.bat (Windows) and scripts/build-macos.sh. Results on Windows:
#   dist\TUFU-DB-Tools.exe   one portable file. Windows unpacks and scans it at every start, which takes several seconds
#   dist\TUFU-DB-Tools\      the same program as a folder. Starts quickly; the installers use it
# On macOS: dist/TUFU DB Tools.app, for the processor of the Mac that builds it, with an ad-hoc signature

import os
import platform
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

base = Path(os.path.abspath(SPECPATH)).parent
sys.path.insert(0, str(base))
from app import APP_NAME, APP_SUBTITLE, BRAND, __version__

numbers = tuple((list(map(int, re.findall(r"\d+", __version__))) + [0] * 4)[:4])
mac = sys.platform == "darwin"
version = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    version = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", BRAND), StringStruct("FileDescription", f"{APP_NAME} - {APP_SUBTITLE}"),
            StringStruct("FileVersion", __version__), StringStruct("ProductName", APP_NAME), StringStruct("ProductVersion", __version__),
            StringStruct("InternalName", "TUFU-DB-Tools"), StringStruct("OriginalFilename", "TUFU-DB-Tools.exe")])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])])])

# Python 3.15: extension modules such as cryptography use python3t.dll, which PyInstaller 6.22 does not collect
stub = Path(sys.base_prefix) / "abi3t-compat" / "python3t.dll"      # exists only on Windows

images = base / "assets" / "image"
a = Analysis(
    [str(base / "main.py")],
    pathex=[str(base)],
    binaries=[(str(stub), ".")] if stub.exists() else [],
    datas=[(str(base / "config" / "default_config.json"), "config"), (str(base / "guide"), "guide")]
          + [(str(f), "assets/image") for f in [images / "TUFU-DB-Tools-app.ico", images / "TUFU-DB-Tools-64.png", *images.glob("ui-*.svg")]],
    # python-oracledb is compiled: PyInstaller cannot see what it imports. List measured from sys.modules after a connection.
    hiddenimports=["array", "asyncio", "base64", "copy", "datetime", "decimal", "getpass", "hashlib", "hmac", "inspect", "ipaddress", "json", "pickle",
                   "platform", "queue", "random", "re", "secrets", "select", "socket", "ssl", "string", "struct", "threading", "time", "token", "typing",
                   "urllib.parse", "uuid", "warnings"]
                  + collect_submodules("oracledb", filter=lambda n: "plugins" not in n) + collect_submodules("cryptography.hazmat.primitives")
                  + collect_submodules("cryptography.hazmat.decrepit"),
    # Not used by the application; they would only make the file bigger. The classic Tk interface runs from source.
    excludes=["tkinter", "app.gui", "numpy", "pandas", "PIL", "matplotlib", "IPython", "pytest", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtPdf", "PySide6.QtVirtualKeyboard", "PySide6.QtDBus"],
)
# Software OpenGL and translations of Qt's own dialogs are not needed by a widget application
a.binaries = [b for b in a.binaries if not re.search(r"opengl32sw|Qt6(Quick|Qml|Pdf|VirtualKeyboard|Network|OpenGL)", b[0], re.I)]
a.datas = [d for d in a.datas if "translations" not in d[0].replace("\\", "/")]
pyz = PYZ(a.pure)
icon = str(images / ("TUFU-DB-Tools.icns" if mac else "TUFU-DB-Tools-app.ico"))
common = dict(name="TUFU-DB-Tools", console=False, upx=False, version=version, icon=icon)
if not mac:
    portable = EXE(pyz, a.scripts, a.binaries, a.datas, [], **common)
folder = COLLECT(EXE(pyz, a.scripts, [], exclude_binaries=True, **common), a.binaries, a.datas, name="TUFU-DB-Tools", upx=False)
if mac:
    BUNDLE(folder, name=f"{APP_NAME}.app", icon=icon, bundle_identifier="com.tufu-dev.db-tools", version=".".join(map(str, numbers[:3])), info_plist={
        "CFBundleDisplayName": APP_NAME, "CFBundleVersion": ".".join(map(str, numbers)), "TUFUVersion": __version__,
        "LSMinimumSystemVersion": "14.0" if platform.machine() == "arm64" else "15.0", "LSApplicationCategoryType": "public.app-category.developer-tools",
        "NSHighResolutionCapable": True, "NSRequiresAquaSystemAppearance": False, "NSHumanReadableCopyright": BRAND,
        "NSLocalNetworkUsageDescription": "To reach Oracle databases on your network."})
