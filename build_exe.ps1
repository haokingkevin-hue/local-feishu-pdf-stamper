$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectDir
$Python = ".\.venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Run install.ps1 first."
}

& $Python -m pip install -r requirements-build.txt
& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name "LocalStampAssistant" `
    app.py

$DistDir = Join-Path $ProjectDir "dist\LocalStampAssistant"
Copy-Item -LiteralPath (Join-Path $ProjectDir "config") -Destination $DistDir -Recurse -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "README.md") -Destination $DistDir -Force
New-Item -ItemType Directory -Path (Join-Path $DistDir "stamps") -Force | Out-Null

Write-Host "EXE created at dist\LocalStampAssistant\LocalStampAssistant.exe" -ForegroundColor Green
