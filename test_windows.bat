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
".venv\Scripts\python.exe" -m pytest -q %*
set "test_exit=%errorlevel%"
if not "%test_exit%"=="0" echo Tests did not pass. Review the output above before building or accepting this release.
exit /b %test_exit%

