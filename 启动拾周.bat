@echo off
setlocal
set TEMP=%~dp0data
set TMP=%TEMP%
if not exist "%TEMP%" mkdir "%TEMP%"
start "" pyw.exe -3.8 -B "%~dp0start.pyw"
