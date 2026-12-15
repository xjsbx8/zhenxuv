@echo off
call "%~dp0Run.cmd" disconnect
if errorlevel 1 echo Check the error above.
pause
