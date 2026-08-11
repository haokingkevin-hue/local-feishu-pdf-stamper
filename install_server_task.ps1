$ErrorActionPreference = "Stop"

$taskName = "LocalStampFeishuService"
$appDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$serviceExe = Join-Path $appDir "飞书盖章服务.exe"

if (-not (Test-Path -LiteralPath $serviceExe -PathType Leaf)) {
    throw "Service executable not found: $serviceExe"
}

$action = New-ScheduledTaskAction -Execute $serviceExe -WorkingDirectory $appDir
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RestartCount 10 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew

$task = New-ScheduledTask `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description "Local PDF stamping service connected to Feishu by WebSocket."

Register-ScheduledTask -TaskName $taskName -InputObject $task -Force | Out-Null
Start-ScheduledTask -TaskName $taskName

Write-Host "Installed and started scheduled task: $taskName"
Write-Host "Application directory: $appDir"
Write-Host "The task runs as SYSTEM at Windows startup, before user sign-in."
