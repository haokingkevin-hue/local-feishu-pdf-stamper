$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectDir

$PythonCommand = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $PythonCommand = @("py", "-3.12")
}
elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonCommand = @("python")
}
else {
    $LocalPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
    if (Test-Path -LiteralPath $LocalPython) {
        $PythonCommand = @($LocalPython)
    }
}

if (-not $PythonCommand) {
    throw "Python was not found. Install Python 3.12 first."
}

if ($PythonCommand.Count -eq 2) {
    & $PythonCommand[0] $PythonCommand[1] -m venv .venv
}
else {
    & $PythonCommand[0] -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

Write-Host ""
Write-Host "Installation complete. Run run.ps1 to start the app." -ForegroundColor Green
