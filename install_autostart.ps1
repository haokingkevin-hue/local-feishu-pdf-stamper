$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Launcher = Join-Path $AppDir "start_feishu_hidden.vbs"
$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "LocalStampFeishuService.lnk"

if (-not (Test-Path -LiteralPath $Launcher)) {
    throw "Hidden launcher was not found: $Launcher"
}

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = Join-Path $env:WINDIR "System32\wscript.exe"
$Shortcut.Arguments = '"' + $Launcher + '"'
$Shortcut.WorkingDirectory = $AppDir
$ServiceExe = Get-ChildItem -LiteralPath $AppDir -Filter "*.exe" | Where-Object { $_.Name -ne "LocalStampAssistant.exe" } | Select-Object -First 1
if ($ServiceExe) {
    $Shortcut.IconLocation = $ServiceExe.FullName
}
$Shortcut.Save()

Start-Process -FilePath (Join-Path $env:WINDIR "System32\wscript.exe") -ArgumentList ('"' + $Launcher + '"') -WindowStyle Hidden
Write-Host "Automatic background startup is enabled." -ForegroundColor Green
Write-Host "Shortcut: $ShortcutPath"
