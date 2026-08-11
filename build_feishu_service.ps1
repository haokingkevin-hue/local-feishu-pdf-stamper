$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectDir

$Python = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
$SitePackages = Join-Path $ProjectDir ".venv\Lib\site-packages"
$VendorDir = Join-Path $ProjectDir "vendor"
$ServiceName = -join [char[]](0x98DE, 0x4E66, 0x76D6, 0x7AE0, 0x670D, 0x52A1)
$PortableName = -join [char[]](0x672C, 0x5730, 0x81EA, 0x52A8, 0x76D6, 0x7AE0, 0x8F6F, 0x4EF6, 0x2D, 0x98DE, 0x4E66, 0x7248)
$StartScript = (-join [char[]](0x542F, 0x52A8, 0x98DE, 0x4E66, 0x76D6, 0x7AE0, 0x670D, 0x52A1)) + ".bat"
$CheckScript = (-join [char[]](0x68C0, 0x67E5, 0x98DE, 0x4E66, 0x914D, 0x7F6E)) + ".bat"
$InstallAutoScript = (-join [char[]](0x5B89, 0x88C5, 0x81EA, 0x52A8, 0x540E, 0x53F0, 0x8FD0, 0x884C)) + ".bat"
$RemoveAutoScript = (-join [char[]](0x53D6, 0x6D88, 0x81EA, 0x52A8, 0x540E, 0x53F0, 0x8FD0, 0x884C)) + ".bat"
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Python 3.12 was not found at $Python"
}
if (-not (Test-Path -LiteralPath (Join-Path $VendorDir "lark_oapi"))) {
    throw "Run install_feishu_sdk.ps1 first."
}

$env:PYTHONPATH = "$VendorDir;$SitePackages"
& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --console `
    --paths $VendorDir `
    --hidden-import lark_oapi.ws.client `
    --name $ServiceName `
    feishu_service_entry.py
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed."
}

$SourceDesktop = Join-Path $ProjectDir "dist\LocalStampAssistant"
$RequiredConfigs = @("companies.json", "templates.json", "feishu.json")
foreach ($ConfigName in $RequiredConfigs) {
    $ConfigPath = Join-Path $ProjectDir ("config\" + $ConfigName)
    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        throw "Missing private configuration: config\$ConfigName. Copy and edit the example files before building."
    }
}
if (-not (Test-Path -LiteralPath $SourceDesktop -PathType Container)) {
    throw "Desktop build not found. Run build_exe.ps1 first."
}
$PortableRoot = Join-Path $ProjectDir ("dist-feishu-final\" + $PortableName)
if (Test-Path -LiteralPath $PortableRoot) {
    Remove-Item -LiteralPath $PortableRoot -Recurse -Force
}
Copy-Item -LiteralPath $SourceDesktop -Destination $PortableRoot -Recurse -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir ("dist\" + $ServiceName + ".exe")) -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "config\companies.json") -Destination (Join-Path $PortableRoot "config\companies.json") -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "config\templates.json") -Destination (Join-Path $PortableRoot "config\templates.json") -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "config\feishu.json") -Destination (Join-Path $PortableRoot "config\feishu.json") -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "FEISHU_SETUP.md") -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir $StartScript) -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir $CheckScript) -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "start_feishu_hidden.vbs") -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "install_autostart.ps1") -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "remove_autostart.ps1") -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir $InstallAutoScript) -Destination $PortableRoot -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir $RemoveAutoScript) -Destination $PortableRoot -Force
foreach ($ServerFile in @("install_server_task.ps1", "remove_server_task.ps1", "安装服务器开机运行.bat", "卸载服务器开机运行.bat")) {
    Copy-Item -LiteralPath (Join-Path $ProjectDir $ServerFile) -Destination $PortableRoot -Force
}

Write-Host "Portable package created at $PortableRoot" -ForegroundColor Green
