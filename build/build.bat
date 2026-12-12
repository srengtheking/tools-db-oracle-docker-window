@echo off
setlocal enabledelayedexpansion

echo ===================================================
echo     Oracle Docker DB Tool - Build Single EXE
echo ===================================================
echo.

cd /d "%~dp0\.."

:: Check if Python is available
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not found in PATH!
    echo Please ensure Python 3.8+ is installed and added to your system PATH.
    pause
    exit /b 1
)

echo [1/4] Installing / Verifying requirements...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install requirements.
    pause
    exit /b 1
)

echo.
echo [2/4] Generating application icon if missing...
if not exist "assets\icon.ico" (
    python assets\generate_icon.py
)

echo.
echo [3/4] Running PyInstaller build...
pyinstaller --clean build\OracleDBTool.spec
if %errorlevel% neq 0 (
    echo [WARNING] Spec build failed. Falling back to direct CLI command...
    pyinstaller --onefile --windowed --name OracleDBTool --icon=assets\image\TUFU-DB-Tools-app.ico --add-data "config\default_config.json;config" --add-data "assets\icon.ico;assets" --add-data "assets\image\TUFU-DB-Tools-app.ico;assets\image" --add-data "assets\image\TUFU-DB-Tools-64.png;assets\image" main.py
)

if %errorlevel% neq 0 (
    echo [ERROR] PyInstaller build failed!
    pause
    exit /b 1
)

echo.
echo [4/4] Copying default config template next to EXE...
if not exist "dist\config" mkdir "dist\config"
copy /y "config\default_config.json" "dist\config\" >nul
if not exist "dist\config.json" copy /y "config.json" "dist\" >nul

echo.
echo ===================================================
echo  BUILD SUCCESSFUL!
echo  Executable created: dist\OracleDBTool.exe
echo ===================================================
echo.
pause
