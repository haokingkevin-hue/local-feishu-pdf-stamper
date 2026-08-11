[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$AppRoot,

    [string]$MappingPath,

    [switch]$ValidateOnly
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

function Read-JsonFile {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "JSON file not found: $Path"
    }
    try {
        return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    catch {
        throw "Invalid JSON: $Path`n$($_.Exception.Message)`nIf a path contains single backslashes, replace it with a relative forward-slash path such as stamps/company-seal.png."
    }
}

function Require-Text {
    param(
        [Parameter(Mandatory = $true)]$Value,
        [Parameter(Mandatory = $true)][string]$Field,
        [Parameter(Mandatory = $true)][int]$Index
    )

    $text = [string]$Value
    if ([string]::IsNullOrWhiteSpace($text)) {
        throw "Company entry $Index has an empty $Field field."
    }
    return $text.Trim()
}

if ($ValidateOnly -and -not [string]::IsNullOrWhiteSpace($MappingPath)) {
    throw "Do not use -ValidateOnly and -MappingPath together."
}
if (-not (Test-Path -LiteralPath $AppRoot -PathType Container)) {
    throw "App folder not found: $AppRoot"
}

$resolvedRoot = (Resolve-Path -LiteralPath $AppRoot).Path
$configDir = Join-Path $resolvedRoot "config"
$configPath = Join-Path $configDir "companies.json"
$templatePath = Join-Path $configDir "templates.json"
$stampsDir = Join-Path $resolvedRoot "stamps"
$internalDir = Join-Path $resolvedRoot "_internal"
$executables = @(Get-ChildItem -LiteralPath $resolvedRoot -Filter "*.exe" -File -ErrorAction SilentlyContinue)

if (-not (Test-Path -LiteralPath $configDir -PathType Container)) {
    throw "Missing config folder: $configDir"
}
if (-not (Test-Path -LiteralPath $stampsDir -PathType Container)) {
    throw "Missing stamps folder: $stampsDir"
}
if (-not (Test-Path -LiteralPath $internalDir -PathType Container)) {
    throw "Missing _internal folder. Copy the complete application folder."
}
if ($executables.Count -eq 0) {
    throw "No EXE was found in the app root. Check the -AppRoot value."
}

if (-not [string]::IsNullOrWhiteSpace($MappingPath)) {
    $resolvedMapping = (Resolve-Path -LiteralPath $MappingPath).Path
    $mapping = Read-JsonFile -Path $resolvedMapping
    $mappingCompanies = @($mapping.companies)
    if ($mappingCompanies.Count -eq 0) {
        throw "The mapping must contain at least one company."
    }

    $seenIds = @{}
    $seenNames = @{}
    $generatedCompanies = @()
    for ($index = 0; $index -lt $mappingCompanies.Count; $index++) {
        $number = $index + 1
        $entry = $mappingCompanies[$index]
        $id = Require-Text -Value $entry.id -Field "id" -Index $number
        $name = Require-Text -Value $entry.name -Field "name" -Index $number
        $stampFile = Require-Text -Value $entry.stamp_file -Field "stamp_file" -Index $number

        if ($id -notmatch '^[a-z0-9][a-z0-9-]*$') {
            throw "Company entry $number has an invalid id. Use lowercase letters, numbers, and hyphens only: $id"
        }
        if ($seenIds.ContainsKey($id)) {
            throw "Duplicate company id: $id"
        }
        if ($seenNames.ContainsKey($name)) {
            throw "Duplicate company name: $name"
        }
        if (
            [System.IO.Path]::GetFileName($stampFile) -ne $stampFile -or
            $stampFile.Contains('/') -or
            $stampFile.Contains('\')
        ) {
            throw "stamp_file must be a PNG basename from the stamps folder: $stampFile"
        }
        if ([System.IO.Path]::GetExtension($stampFile) -ine ".png") {
            throw "The seal file must be a PNG: $stampFile"
        }

        $stampFilePath = Join-Path $stampsDir $stampFile
        if (-not (Test-Path -LiteralPath $stampFilePath -PathType Leaf)) {
            throw "Seal file not found: $stampFilePath"
        }
        $aliases = @()
        if ($null -ne $entry.aliases) {
            $aliases = @($entry.aliases | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ })
        }
        $hash = (Get-FileHash -LiteralPath $stampFilePath -Algorithm SHA256).Hash.ToUpperInvariant()
        $generatedCompanies += [pscustomobject][ordered]@{
            id = $id
            name = $name
            aliases = $aliases
            stamp_path = "stamps/$stampFile"
            stamp_sha256 = $hash
        }
        $seenIds[$id] = $true
        $seenNames[$name] = $true
    }

    if (Test-Path -LiteralPath $configPath -PathType Leaf) {
        $backupDir = Join-Path $resolvedRoot "data\config-backups"
        New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
        $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backupPath = Join-Path $backupDir "companies-$timestamp.json"
        Copy-Item -LiteralPath $configPath -Destination $backupPath -Force
        Write-Host "Existing configuration backed up to: $backupPath" -ForegroundColor Yellow
    }

    $output = [pscustomobject][ordered]@{ companies = $generatedCompanies }
    $json = $output | ConvertTo-Json -Depth 6
    Set-Content -LiteralPath $configPath -Value $json -Encoding UTF8
    Write-Host "Portable configuration generated: $configPath" -ForegroundColor Green
}

$config = Read-JsonFile -Path $configPath
$null = Read-JsonFile -Path $templatePath
$companies = @($config.companies)
if ($companies.Count -eq 0) {
    throw "companies.json must contain at least one company."
}

$rootPrefix = $resolvedRoot.TrimEnd('\') + '\'
$validated = @()
$validatedIds = @{}
$validatedNames = @{}
for ($index = 0; $index -lt $companies.Count; $index++) {
    $number = $index + 1
    $company = $companies[$index]
    $id = Require-Text -Value $company.id -Field "id" -Index $number
    $name = Require-Text -Value $company.name -Field "name" -Index $number
    $stampPath = Require-Text -Value $company.stamp_path -Field "stamp_path" -Index $number
    $expectedHash = (Require-Text -Value $company.stamp_sha256 -Field "stamp_sha256" -Index $number).ToUpperInvariant()

    if ($validatedIds.ContainsKey($id)) {
        throw "Duplicate company id: $id"
    }
    if ($validatedNames.ContainsKey($name)) {
        throw "Duplicate company name: $name"
    }
    if ([System.IO.Path]::IsPathRooted($stampPath)) {
        throw "$name uses an absolute seal path. Use stamps/file.png."
    }
    if ($stampPath.Contains('\') -or -not $stampPath.StartsWith("stamps/")) {
        throw "$name must use a forward-slash relative stamp_path such as stamps/file.png."
    }
    if ($expectedHash -notmatch '^[A-F0-9]{64}$') {
        throw "$name has an invalid stamp_sha256 value."
    }

    $relativeWindowsPath = $stampPath.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
    $resolvedStampPath = [System.IO.Path]::GetFullPath((Join-Path $resolvedRoot $relativeWindowsPath))
    if (-not $resolvedStampPath.StartsWith($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "$name has a seal path outside the app folder: $stampPath"
    }
    if (-not (Test-Path -LiteralPath $resolvedStampPath -PathType Leaf)) {
        throw "$name seal file does not exist: $resolvedStampPath"
    }
    $actualHash = (Get-FileHash -LiteralPath $resolvedStampPath -Algorithm SHA256).Hash.ToUpperInvariant()
    if ($actualHash -ne $expectedHash) {
        throw "$name seal hash mismatch. Configured: $expectedHash; actual: $actualHash"
    }

    $validated += [pscustomobject]@{
        Company = $name
        Stamp = [System.IO.Path]::GetFileName($resolvedStampPath)
        SHA256 = $actualHash
        Status = "OK"
    }
    $validatedIds[$id] = $true
    $validatedNames[$name] = $true
}

$validated | Format-Table -AutoSize | Out-Host
Write-Host "Validation passed for $($validated.Count) companies. Paths and seal hashes are valid." -ForegroundColor Green
