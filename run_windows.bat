@echo off
setlocal
cd /d "%~dp0" || goto failed
if not exist ".venv\Scripts\python.exe" (
  echo Creating Python 3.12 virtual environment...
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" scripts\install_runtime.py
if errorlevel 1 goto failed
echo 1. Create a household/admin (first setup)
echo 2. Start the local app
choice /c 12 /n /m "Choose: "
if errorlevel 3 goto failed
if errorlevel 2 goto serve
if not errorlevel 1 goto failed
".venv\Scripts\python.exe" -m babycare setup
if errorlevel 1 goto failed
:serve
echo Open http://127.0.0.1:8000/ in your browser.
".venv\Scripts\python.exe" -m babycare serve
if errorlevel 1 goto failed
exit /b 0
:failed
echo Startup failed. Check the error above. Python 3.12 is required; existing family data is not deleted.
pause
exit /b 1
