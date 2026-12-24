@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe goto setup
.venv\Scripts\python.exe -c "import pypdf" 2>nul
if errorlevel 1 goto setup
goto run

:setup
echo First run: setting up local Python environment...
py -3 -m venv .venv || python -m venv .venv || goto failed
.venv\Scripts\python.exe -m pip install -q -r requirements.txt || goto failed

:run
start "" .venv\Scripts\pythonw.exe receipt_renamer.py %*
exit /b 0

:failed
echo.
echo Setup failed. Check that Python 3.11 or newer is installed and on PATH, then try again.
pause
exit /b 1
