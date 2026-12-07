@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Display.ps1" %*
set "result=%errorlevel%"
if not "%result%"=="0" echo Installation stopped. Check the message above.
pause
exit /b %result%
