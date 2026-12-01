@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if errorlevel 1 exit /b 1
if exist ".venv\Scripts\python.exe" goto check_python

py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 goto try_python
echo [1/3] Creating .venv with the Python launcher...
py -3 -m venv ".venv"
if errorlevel 1 goto venv_failed
goto check_python

:try_python
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 goto python_missing
echo [1/3] Creating .venv with Python from PATH...
python -m venv ".venv"
if errorlevel 1 goto venv_failed

:check_python
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 goto unsupported_venv
echo [2/3] Updating pip in .venv...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto install_failed
echo [3/3] Installing application, test and build dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto install_failed
echo Setup complete. Configure PostgreSQL, then run run_windows.bat.
exit /b 0

:python_missing
echo Python 3.11 or newer was not found. Install 64-bit Python and enable its launcher or add it to PATH.
exit /b 1

:unsupported_venv
echo The existing .venv does not provide a working Python 3.11 or newer.
echo Rename .venv to keep a backup, then run setup_windows.bat again.
exit /b 1

:venv_failed
echo Could not create .venv. Check the Python installation and folder permissions, then retry.
exit /b 1

:install_failed
echo Dependency installation failed. Check the error above and your network, then retry setup_windows.bat.
exit /b 1

