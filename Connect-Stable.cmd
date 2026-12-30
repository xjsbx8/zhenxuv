@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Install the main and AI environments first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -B "%~dp0connect_stable.py" %*
set "status=%errorlevel%"
pause
exit /b %status%
