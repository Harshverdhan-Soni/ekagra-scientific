@echo off
cd /d "%~dp0"
rem Start ekagra + ekagra. Scientific without the Desktop shortcut.
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" launcher.py
) else (
  start "" pythonw launcher.py
)
