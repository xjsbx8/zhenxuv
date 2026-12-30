@echo off
setlocal
call "%~dp0Run.cmd" local-install
set "status=%errorlevel%"
pause
exit /b %status%
