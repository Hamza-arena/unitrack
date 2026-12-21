@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" portal.py %*
) else (
    python portal.py %*
)
if errorlevel 1 pause
