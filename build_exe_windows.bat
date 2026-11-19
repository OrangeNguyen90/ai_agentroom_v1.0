@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup_windows.bat first.
  exit /b 1
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name AI-Agent-Room --add-data "alembic.ini;." --add-data "app\database\migrations;app\database\migrations" main.py
exit /b %errorlevel%

