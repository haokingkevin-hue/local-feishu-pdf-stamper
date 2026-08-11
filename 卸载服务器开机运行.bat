@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0remove_server_task.ps1"
if errorlevel 1 (
  echo.
  echo Removal failed. Please right-click this file and choose Run as administrator.
)
pause
