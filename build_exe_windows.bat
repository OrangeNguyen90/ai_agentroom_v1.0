@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if errorlevel 1 exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Run setup_windows.bat first.
  exit /b 1
)
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 or newer is required. Check .venv or run setup_windows.bat.
  exit /b 1
)
echo Building Windows application with bundled database migrations...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name AI-Agent-Room --add-data "alembic.ini;." --add-data "app\database\migrations;app\database\migrations" main.py
set "build_exit=%errorlevel%"
if not "%build_exit%"=="0" (
  echo Build failed. Check the error above and rerun setup_windows.bat if dependencies are missing.
  exit /b %build_exit%
)
echo Build complete: "%~dp0dist\AI-Agent-Room\AI-Agent-Room.exe"
echo Distribute the entire dist\AI-Agent-Room folder, including its _internal folder.
exit /b 0

