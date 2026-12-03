@echo off
setlocal
cd /d "%~dp0"
title ekagra. Scientific - install
echo.
echo  Installing ekagra. Scientific ...
echo.

set "PY=python"
where py >nul 2>nul && set "PY=py -3"

if not exist ".venv\Scripts\python.exe" (
  echo  Creating a virtual environment ...
  %PY% -m venv .venv || goto :nopython
)

echo  Installing packages (this can take a few minutes) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :failed

if not exist ".env" copy ".env.example" ".env" >nul

powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\make-shortcut.ps1" -AppDir "%CD%"

echo.
echo  Done. Open "ekagra. Scientific" from your Desktop or Start Menu.
echo  First run: open Settings (gear icon) and add a free Gemini key.
echo.
pause
exit /b 0

:nopython
echo  Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH") and run this again.
pause
exit /b 1

:failed
echo  Package installation failed. Check your internet connection and run this again.
pause
exit /b 1
