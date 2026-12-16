@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo 1. Create a household/admin (first setup)
echo 2. Start the local app
choice /c 12 /n /m "Choose: "
if errorlevel 2 goto serve
".venv\Scripts\python.exe" -m babycare setup
if errorlevel 1 goto failed
:serve
echo Open http://127.0.0.1:8000/ in your browser.
".venv\Scripts\python.exe" -m babycare serve
exit /b %errorlevel%
:failed
echo Setup failed. Check Python 3.12 and pip output.
pause
exit /b 1
