@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
set "PYEXE=python"
if exist ".venv\Scripts\python.exe" set "PYEXE=.venv\Scripts\python.exe"
"%PYEXE%" -X utf8 -m pip install --disable-pip-version-check -r requirements-build.txt
if errorlevel 1 goto :failed
"%PYEXE%" -B -X utf8 -m devtools.windows_release
if errorlevel 1 goto :failed
if not defined CI pause
exit /b 0
:failed
echo Windows release build failed.
if not defined CI pause
exit /b 1
