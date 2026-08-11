[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$AppRoot,

    [ValidateSet("List", "Add", "Remove", "Validate")]
    [string]$Action = "List",

    [string]$OpenId,

    [switch]$ShowFullIds
)

$ErrorActionPreference = "Stop"

function Read-FeishuConfig {
    param([string]$Path)
    try {
        $utf8 = [Text.UTF8Encoding]::new($false)
        return ([IO.File]::ReadAllText($Path, $utf8) | ConvertFrom-Json -ErrorAction Stop)
    }
    catch {
        throw "Invalid Feishu JSON. File content was suppressed because it may contain credentials: $Path"
    }
}

function Format-OpenId {
    param([string]$Value)
    if ($ShowFullIds) { return $Value }
    if ($Value.Length -le 12) { return "[MASKED]" }
    return $Value.Substring(0, 6) + "..." + $Value.Substring($Value.Length - 4)
}

$root = (Resolve-Path -LiteralPath $AppRoot -ErrorAction Stop).Path
$configPath = Join-Path $root "config\feishu.json"
if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
    throw "Missing Feishu configuration: $configPath"
}

$config = Read-FeishuConfig -Path $configPath
$ids = @($config.allowed_open_ids | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ })

if ([bool]$config.allow_all_senders) {
    Write-Warning "allow_all_senders is true. Set it to false for production."
}

if ($Action -in @("Add", "Remove")) {
    if ([string]::IsNullOrWhiteSpace($OpenId) -or $OpenId -notmatch '^ou_[A-Za-z0-9_-]{8,}$') {
        throw "Provide one exact Feishu open_id beginning with ou_."
    }

    if ($Action -eq "Add") {
        if ($ids -contains $OpenId) {
            Write-Host ("Already authorized: " + (Format-OpenId $OpenId))
            exit 0
        }
        $ids += $OpenId
    }
    else {
        if ($ids -notcontains $OpenId) {
            throw "The requested open_id is not present. Nothing was changed."
        }
        $ids = @($ids | Where-Object { $_ -ne $OpenId })
    }

    $backupDir = Join-Path $root "data\config-backups"
    New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
    $backupPath = Join-Path $backupDir ("feishu-{0}.json" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
    Copy-Item -LiteralPath $configPath -Destination $backupPath -Force

    if ($config.PSObject.Properties.Name -contains "allowed_open_ids") {
        $config.allowed_open_ids = @($ids)
    }
    else {
        $config | Add-Member -NotePropertyName allowed_open_ids -NotePropertyValue @($ids)
    }

    $json = $config | ConvertTo-Json -Depth 20
    $tempPath = $configPath + ".tmp"
    [IO.File]::WriteAllText($tempPath, $json + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    try {
        $null = Read-FeishuConfig -Path $tempPath
        Move-Item -LiteralPath $tempPath -Destination $configPath -Force
    }
    finally {
        if (Test-Path -LiteralPath $tempPath) { Remove-Item -LiteralPath $tempPath -Force }
    }

    Write-Host ("Action completed: {0} {1}" -f $Action, (Format-OpenId $OpenId))
    Write-Host ("Authorized open_id count: {0}" -f $ids.Count)
    Write-Host ("Backup: {0}" -f $backupPath)
    Write-Host "Restart the service before testing."
    exit 0
}

Write-Host ("Authorized open_id count: {0}" -f $ids.Count)
foreach ($id in $ids) { Write-Host ("- " + (Format-OpenId $id)) }
Write-Host ("Allow all senders: {0}" -f ([bool]$config.allow_all_senders))
Write-Host ("Auto process files: {0}" -f ([bool]$config.auto_process_on_file))
Write-Host ("Require confirmation: {0}" -f ([bool]$config.require_confirmation))
Write-Host "Credential values: SUPPRESSED"
