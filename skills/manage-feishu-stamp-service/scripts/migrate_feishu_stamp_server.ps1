[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$AppRoot,

    [ValidateSet("Validate", "Install", "Status", "Remove")]
    [string]$Action = "Validate"
)

$ErrorActionPreference = "Stop"
$TaskName = "LocalStampFeishuService"

function Read-JsonSecurely {
    param([Parameter(Mandatory = $true)][string]$Path)

    try {
        $utf8 = [System.Text.UTF8Encoding]::new($false)
        $text = [System.IO.File]::ReadAllText($Path, $utf8)
        return $text | ConvertFrom-Json -ErrorAction Stop
    }
    catch {
        throw "Invalid JSON configuration: $Path. The file content was intentionally suppressed because it may contain credentials."
    }
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-ResolvedApp {
    $root = (Resolve-Path -LiteralPath $AppRoot -ErrorAction Stop).Path.TrimEnd('\')
    $required = @("_internal", "config", "stamps", "飞书盖章服务.exe")
    foreach ($name in $required) {
        $candidate = Join-Path $root $name
        if (-not (Test-Path -LiteralPath $candidate)) {
            throw "Application root is incomplete. Missing: $name"
        }
    }
    return $root
}

function Test-StableInstallPath {
    param([Parameter(Mandatory = $true)][string]$Root)

    if ($Root.StartsWith("\\")) {
        throw "Do not install the service from a network share. Copy it to a local disk first."
    }

    $unsafeParts = @("\Desktop\", "\Downloads\", "\AppData\Local\Temp\", "\OneDrive\")
    foreach ($part in $unsafeParts) {
        if (($Root + "\").IndexOf($part, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
            throw "Move the application to a stable local path before installing the task. Current path is unsuitable: $Root"
        }
    }
}

function Invoke-AppValidation {
    param([Parameter(Mandatory = $true)][string]$Root)

    $companiesPath = Join-Path $Root "config\companies.json"
    $feishuPath = Join-Path $Root "config\feishu.json"
    if (-not (Test-Path -LiteralPath $companiesPath -PathType Leaf)) {
        throw "Missing company configuration: $companiesPath"
    }
    if (-not (Test-Path -LiteralPath $feishuPath -PathType Leaf)) {
        throw "Missing Feishu configuration: $feishuPath"
    }

    $companyConfig = Read-JsonSecurely -Path $companiesPath
    $companies = @($companyConfig.companies)
    if ($companies.Count -eq 0) {
        throw "Company configuration contains no companies."
    }

    $rootPrefix = $Root.TrimEnd('\') + "\"
    $rows = @()
    foreach ($company in $companies) {
        $name = [string]$company.name
        $relativePath = [string]$company.stamp_path
        $expectedHash = ([string]$company.stamp_sha256).ToUpperInvariant()

        if ([string]::IsNullOrWhiteSpace($name) -or [string]::IsNullOrWhiteSpace($relativePath) -or [string]::IsNullOrWhiteSpace($expectedHash)) {
            throw "A company entry is missing name, stamp_path, or stamp_sha256."
        }
        if ([IO.Path]::IsPathRooted($relativePath) -or $relativePath.Contains("\") -or $relativePath.Split('/') -contains "..") {
            throw "Company '$name' has a non-portable or unsafe stamp_path. Use a forward-slash relative path."
        }

        $platformRelative = $relativePath.Replace('/', [IO.Path]::DirectorySeparatorChar)
        $stampPath = [IO.Path]::GetFullPath((Join-Path $Root $platformRelative))
        if (-not $stampPath.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Company '$name' resolves outside the application folder."
        }
        if (-not (Test-Path -LiteralPath $stampPath -PathType Leaf)) {
            throw "Company '$name' seal file is missing: $relativePath"
        }

        $actualHash = (Get-FileHash -LiteralPath $stampPath -Algorithm SHA256).Hash.ToUpperInvariant()
        if ($actualHash -ne $expectedHash) {
            throw "Company '$name' seal SHA256 mismatch. Do not use the service until configuration is refreshed."
        }

        $rows += [pscustomobject]@{
            Company = $name
            Seal = [IO.Path]::GetFileName($stampPath)
            SHA256 = "OK"
        }
    }

    $feishu = Read-JsonSecurely -Path $feishuPath
    if ([string]::IsNullOrWhiteSpace([string]$feishu.app_id)) {
        throw "Feishu app_id is missing."
    }
    $secret = [string]$feishu.app_secret
    if ([string]::IsNullOrWhiteSpace($secret) -or $secret -match "replace|placeholder|your[_-]?secret") {
        throw "Feishu App Secret is missing or still a placeholder. Enter it locally; never paste it into chat."
    }

    $rows | Format-Table -AutoSize
    Write-Host ""
    Write-Host ("Company/seal validation: PASS ({0} companies)" -f $companies.Count)
    Write-Host ("Authorized open_id count: {0}" -f @($feishu.allowed_open_ids).Count)
    Write-Host ("Allow all senders: {0}" -f ([bool]$feishu.allow_all_senders))
    Write-Host ("Auto process files: {0}" -f ([bool]$feishu.auto_process_on_file))
    Write-Host ("Require confirmation: {0}" -f ([bool]$feishu.require_confirmation))
    Write-Host "Feishu credential presence: PASS (value suppressed)"

    if ([bool]$feishu.allow_all_senders) {
        Write-Warning "allow_all_senders is true. Keep it false for production use."
    }
    if (@($feishu.allowed_open_ids).Count -eq 0 -and -not [bool]$feishu.allow_all_senders) {
        Write-Warning "No sender is authorized. The bot will reject every stamping request."
    }
}

function Show-TaskStatus {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -eq $task) {
        Write-Host "Scheduled task: NOT INSTALLED"
        return
    }

    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    Write-Host ("Scheduled task: {0}" -f $task.State)
    Write-Host ("Last result: {0}" -f $info.LastTaskResult)
    Write-Host ("Last run: {0}" -f $info.LastRunTime)
    Write-Host ("Next run: {0}" -f $info.NextRunTime)
}

$resolvedRoot = Get-ResolvedApp

switch ($Action) {
    "Validate" {
        Invoke-AppValidation -Root $resolvedRoot
        Show-TaskStatus
    }
    "Status" {
        Show-TaskStatus
    }
    "Install" {
        Invoke-AppValidation -Root $resolvedRoot
        Test-StableInstallPath -Root $resolvedRoot
        if (-not (Test-IsAdministrator)) {
            throw "Administrator privileges are required to install the boot-time scheduled task."
        }

        $serviceExe = Join-Path $resolvedRoot "飞书盖章服务.exe"
        $running = @(Get-CimInstance Win32_Process -Filter "Name='飞书盖章服务.exe'" -ErrorAction SilentlyContinue | Where-Object {
            $_.ExecutablePath -and ([IO.Path]::GetFullPath($_.ExecutablePath) -eq [IO.Path]::GetFullPath($serviceExe))
        })
        if ($running.Count -gt 0) {
            throw "The service is already running manually from this folder. Close it before installing the scheduled task."
        }

        $taskAction = New-ScheduledTaskAction -Execute $serviceExe -WorkingDirectory $resolvedRoot
        $trigger = New-ScheduledTaskTrigger -AtStartup
        $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
        $task = New-ScheduledTask -Action $taskAction -Trigger $trigger -Principal $principal -Settings $settings -Description "Feishu PDF stamping service"
        Register-ScheduledTask -TaskName $TaskName -InputObject $task -Force | Out-Null
        Start-ScheduledTask -TaskName $TaskName
        Write-Host "Scheduled task installed and started."
        Show-TaskStatus
    }
    "Remove" {
        if (-not (Test-IsAdministrator)) {
            throw "Administrator privileges are required to remove the scheduled task."
        }
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($null -eq $task) {
            Write-Host "Scheduled task is not installed."
            break
        }
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Scheduled task removed."
    }
}
