@echo off
setlocal

echo ===================================================
echo     TUFU DB Tools - Build Single EXE
echo ===================================================
echo.

cd /d "%~dp0\.."

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not found in PATH. Install Python 3.10 or newer.
    goto :failed
)

echo [1/4] Installing / verifying requirements...
python -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :failed

echo.
echo [2/4] Running the unit tests...
python -m unittest discover -s tests
if errorlevel 1 goto :failed

echo.
echo [3/4] Running PyInstaller...
python -m PyInstaller --noconfirm --clean --log-level WARN "build\TUFU-DB-Tools.spec"
if errorlevel 1 goto :failed

echo.
echo [4/4] Checking the EXE (opens every page without a window)...
set "TUFU_DATA_DIR=%TEMP%\tufu-build-check"
set "TUFU_MEMORY_CREDENTIALS=1"
if not exist "%TUFU_DATA_DIR%" mkdir "%TUFU_DATA_DIR%"
if exist "%TUFU_DATA_DIR%\report.txt" del "%TUFU_DATA_DIR%\report.txt"
start "" /wait "dist\TUFU-DB-Tools.exe" --self-test "%TUFU_DATA_DIR%\report.txt"
set "RESULT=%errorlevel%"
if exist "%TUFU_DATA_DIR%\report.txt" type "%TUFU_DATA_DIR%\report.txt"
echo.
if not "%RESULT%"=="0" goto :failed

echo.
echo ===================================================
echo  BUILD SUCCESSFUL
echo    dist\TUFU-DB-Tools.exe    portable, one file
echo    dist\TUFU-DB-Tools\       starts faster, used by installer\install.ps1
echo  Settings are not copied: they stay in
echo  %%LOCALAPPDATA%%\TUFU-DEV\TUFU DB Tools
echo ===================================================
if /i not "%~1"=="nopause" pause
exit /b 0

:failed
echo.
echo [ERROR] The build failed. See the messages above.
if /i not "%~1"=="nopause" pause
exit /b 1
