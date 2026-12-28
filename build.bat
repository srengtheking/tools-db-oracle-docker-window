@echo off
rem Usage: build.bat [nopause]
call "%~dp0build\build.bat" %*
exit /b %errorlevel%
