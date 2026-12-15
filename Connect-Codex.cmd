@echo off
call "%~dp0Run.cmd" connect
if errorlevel 1 echo Check the error above.
pause
