$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ProjectDir ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    Write-Host "Environment not installed. Run install.ps1 first." -ForegroundColor Yellow
    exit 1
}

& $Python (Join-Path $ProjectDir "app.py")
