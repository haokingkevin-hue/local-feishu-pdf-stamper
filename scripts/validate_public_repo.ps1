[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$errors = [System.Collections.Generic.List[string]]::new()

$required = @(
    "README.md",
    "SECURITY.md",
    "config\companies.example.json",
    "config\templates.example.json",
    "config\feishu.example.json",
    "skills\manage-feishu-stamp-service\SKILL.md",
    ".github\workflows\tests.yml"
)
foreach ($relative in $required) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $relative))) {
        $errors.Add("Missing required public file: $relative")
    }
}

$forbiddenExact = @(
    "config\companies.json",
    "config\templates.json",
    "config\feishu.json"
)
foreach ($relative in $forbiddenExact) {
    if (Test-Path -LiteralPath (Join-Path $root $relative)) {
        $errors.Add("Private configuration must not be committed: $relative")
    }
}

$excludedDirectoryNames = @(".git", ".venv", "__pycache__", "build", "dist", "data", "vendor")
$files = @(Get-ChildItem -LiteralPath $root -Recurse -Force -File | Where-Object {
    $relative = $_.FullName.Substring($root.Length).TrimStart('\')
    $parts = $relative -split '\\'
    @($parts | Where-Object { $excludedDirectoryNames -contains $_ }).Count -eq 0
})

foreach ($file in $files) {
    $relative = $file.FullName.Substring($root.Length).TrimStart('\')
    if ($file.Extension.ToLowerInvariant() -in @(".pdf", ".log", ".db", ".sqlite", ".jsonl", ".exe", ".png")) {
        $errors.Add("Forbidden artifact type: $relative")
    }
}

$textExtensions = @(".py", ".ps1", ".bat", ".vbs", ".md", ".txt", ".json", ".yaml", ".yml", ".gitignore", ".gitattributes")
$patterns = [ordered]@{
    "Non-placeholder Feishu App ID" = 'cli_(?!(x{8,}|REPLACE_ME|test)\b)[A-Za-z0-9_-]{8,}'
    "Non-test Feishu open_id" = 'ou_(?!(test_|xxx|user\b|admin\b))[A-Za-z0-9_-]{8,}'
    "Assigned App Secret" = '(?i)"app_secret"\s*:\s*"(?!(REPLACE|test-only-secret|secret|your|你的 App Secret))[^"]{8,}"'
    "Private key" = '-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----'
}

foreach ($file in $files) {
    if ($file.Extension.ToLowerInvariant() -notin $textExtensions) { continue }
    $lineNumber = 0
    foreach ($line in [IO.File]::ReadLines($file.FullName)) {
        $lineNumber++
        foreach ($entry in $patterns.GetEnumerator()) {
            if ($line -match $entry.Value) {
                $relative = $file.FullName.Substring($root.Length).TrimStart('\')
                $errors.Add("$($entry.Key): $relative line $lineNumber")
            }
        }
    }
}

foreach ($jsonFile in Get-ChildItem -LiteralPath (Join-Path $root "config") -Filter "*.example.json" -File) {
    try {
        $null = ([IO.File]::ReadAllText($jsonFile.FullName, [Text.UTF8Encoding]::new($false)) | ConvertFrom-Json -ErrorAction Stop)
    }
    catch {
        $errors.Add("Invalid example JSON: $($jsonFile.Name)")
    }
}

if ($errors.Count -gt 0) {
    Write-Host "Public repository validation FAILED:" -ForegroundColor Red
    $errors | ForEach-Object { Write-Host ("- " + $_) }
    exit 1
}

Write-Host "Public repository validation PASSED." -ForegroundColor Green
Write-Host ("Files checked: {0}" -f $files.Count)
Write-Host "No configured credentials, seals, PDFs, executables, logs, or databases were found."
