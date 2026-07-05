@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=%CD%\backend\src
set AI_DUBBING_GUI=qt

if exist "%CD%\runtime\python\python.exe" (
  "%CD%\runtime\python\python.exe" -m ai_dubbing_worker.gui
) else if exist "%CD%\.venv\Scripts\python.exe" (
  "%CD%\.venv\Scripts\python.exe" -m ai_dubbing_worker.gui
) else (
  python -m ai_dubbing_worker.gui
)

pause
