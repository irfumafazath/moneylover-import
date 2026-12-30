@echo off
rem Double-click this file, or drop an Excel file on it.
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set "FILE=%~f1"
cd /d "%~dp0"

rem Also catches a first run that was closed halfway.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import openpyxl" >nul 2>&1
  if not errorlevel 1 goto run
)

set "PY=py -3"
%PY% --version >nul 2>&1
if not errorlevel 1 goto setup
set "PY=python"
%PY% --version >nul 2>&1
if not errorlevel 1 goto setup
echo Python is not on this PC yet. Install it from https://www.python.org/downloads/
echo Then open this file again.
goto end

:setup
echo Getting ready. This happens only the first time.
%PY% -m venv --clear .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed

:run
if "%~1"=="" (
  ".venv\Scripts\python.exe" src\import_transactions.py
) else (
  ".venv\Scripts\python.exe" src\import_transactions.py "%FILE%"
)
goto end

:failed
rmdir /s /q .venv 2>nul
echo.
echo The setup did not finish. Check the internet connection and open this file again.

:end
echo.
pause
