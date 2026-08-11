[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$AppRoot,

    [switch]$TestNetwork
)

$ErrorActionPreference = "Stop"
$TaskName = "LocalStampFeishuService"
$root = (Resolve-Path -LiteralPath $AppRoot -ErrorAction Stop).Path.TrimEnd('\')
$serviceExe = Join-Path $root "飞书盖章服务.exe"
$configPath = Join-Path $root "config\feishu.json"

foreach ($required in @($serviceExe, $configPath, (Join-Path $root "config\companies.json"), (Join-Path $root "stamps"))) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Missing required path: $required" }
}

try {
    $utf8 = [Text.UTF8Encoding]::new($false)
    $config = ([IO.File]::ReadAllText($configPath, $utf8) | ConvertFrom-Json -ErrorAction Stop)
}
catch {
    throw "Invalid Feishu JSON. Raw content was suppressed."
}

[pscustomobject]@{
    AppIdConfigured = -not [string]::IsNullOrWhiteSpace([string]$config.app_id)
    AppSecretConfigured = -not [string]::IsNullOrWhiteSpace([string]$config.app_secret)
    AuthorizedOpenIds = @($config.allowed_open_ids).Count
    AllowAllSenders = [bool]$config.allow_all_senders
    AutoProcessOnFile = [bool]$config.auto_process_on_file
    RequireConfirmation = [bool]$config.require_confirmation
} | Format-List

$processes = @()
foreach ($process in Get-Process -ErrorAction SilentlyContinue) {
    $path = $null
    try { $path = $process.Path } catch {}
    if ($path -and $path.StartsWith($root, [StringComparison]::OrdinalIgnoreCase) -and $process.ProcessName -eq "飞书盖章服务") {
        $processes += $process
    }
}
Write-Host ("Service process count: {0}" -f $processes.Count)
foreach ($process in $processes) {
    Write-Host ("- PID {0}, started {1}" -f $process.Id, $process.StartTime)
}

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $task) {
    Write-Host "Scheduled task: NOT INSTALLED"
}
else {
    $taskInfo = Get-ScheduledTaskInfo -TaskName $TaskName
    Write-Host ("Scheduled task: {0}; last result: {1}" -f $task.State, $taskInfo.LastTaskResult)
}

$startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\LocalStampFeishuService.lnk"
Write-Host ("User Startup shortcut: {0}" -f (Test-Path -LiteralPath $startup))

$logPath = Join-Path $root "data\feishu\service.log"
if (Test-Path -LiteralPath $logPath -PathType Leaf) {
    $stream = [IO.File]::Open($logPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try {
        $reader = [IO.StreamReader]::new($stream, [Text.UTF8Encoding]::new($false), $true)
        try { $logText = $reader.ReadToEnd() } finally { $reader.Dispose() }
    }
    finally { $stream.Dispose() }

    $sensitivePatterns = ([regex]::Matches($logText, '(?i)wss://|access[_-]?key|app[_-]?secret|ticket=')).Count
    $errors = ([regex]::Matches($logText, '(?m)\b(ERROR|CRITICAL)\b')).Count
    $warnings = ([regex]::Matches($logText, '(?m)\bWARNING\b')).Count
    Write-Host ("Log size: {0} bytes; errors: {1}; warnings: {2}; sensitive-pattern hits: {3}" -f (Get-Item $logPath).Length, $errors, $warnings, $sensitivePatterns)
}
else {
    Write-Host "Service log: NOT CREATED"
}

if ($TestNetwork) {
    $tcp = Test-NetConnection -ComputerName open.feishu.cn -Port 443 -InformationLevel Quiet -WarningAction SilentlyContinue
    Write-Host ("Direct TCP 443 to open.feishu.cn: {0}" -f $tcp)
}

Write-Host "Credential values and raw log lines were suppressed."
