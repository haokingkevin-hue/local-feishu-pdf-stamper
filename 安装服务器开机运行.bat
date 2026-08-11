@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_server_task.ps1"
if errorlevel 1 (
  echo.
  echo Installation failed. Please right-click this file and choose Run as administrator.
)
pause
