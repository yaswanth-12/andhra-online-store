@echo off
rem Double-click to start the store on Windows.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\run.ps1" %*
pause
