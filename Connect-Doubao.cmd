@echo off
setlocal
call "%~dp0Run.cmd" doubao
set "status=%errorlevel%"
pause
exit /b %status%
