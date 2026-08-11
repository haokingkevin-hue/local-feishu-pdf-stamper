@echo off
cd /d "%~dp0"
set "SERVICE_EXE="
for %%F in (*.exe) do if /I not "%%~nxF"=="LocalStampAssistant.exe" set "SERVICE_EXE=%%~fF"
if not defined SERVICE_EXE (
  echo Feishu service executable was not found.
  pause
  exit /b 1
)
"%SERVICE_EXE%"
echo.
echo Service exited. See data\feishu\service.log for details.
pause
