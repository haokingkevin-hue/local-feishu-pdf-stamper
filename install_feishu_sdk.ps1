$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VendorDir = Join-Path $ProjectDir "vendor"
$CacheDir = Join-Path $VendorDir "wheels"
New-Item -ItemType Directory -Path $VendorDir -Force | Out-Null
New-Item -ItemType Directory -Path $CacheDir -Force | Out-Null

$Packages = @(
    @{ Name = "lark-oapi"; Version = "1.7.1"; File = "lark_oapi-1.7.1-py3-none-any.whl" },
    @{ Name = "requests"; Version = "2.32.5"; File = "requests-2.32.5-py3-none-any.whl" },
    @{ Name = "requests-toolbelt"; Version = "1.0.0"; File = "requests_toolbelt-1.0.0-py2.py3-none-any.whl" },
    @{ Name = "pycryptodome"; Version = "3.23.0"; File = "pycryptodome-3.23.0-cp37-abi3-win_amd64.whl" },
    @{ Name = "websockets"; Version = "15.0.1"; File = "websockets-15.0.1-cp312-cp312-win_amd64.whl" },
    @{ Name = "httpx"; Version = "0.28.1"; File = "httpx-0.28.1-py3-none-any.whl" },
    @{ Name = "anyio"; Version = "4.10.0"; File = "anyio-4.10.0-py3-none-any.whl" },
    @{ Name = "certifi"; Version = "2025.8.3"; File = "certifi-2025.8.3-py3-none-any.whl" },
    @{ Name = "charset-normalizer"; Version = "3.4.3"; File = "charset_normalizer-3.4.3-cp312-cp312-win_amd64.whl" },
    @{ Name = "idna"; Version = "3.10"; File = "idna-3.10-py3-none-any.whl" },
    @{ Name = "urllib3"; Version = "2.5.0"; File = "urllib3-2.5.0-py3-none-any.whl" },
    @{ Name = "httpcore"; Version = "1.0.9"; File = "httpcore-1.0.9-py3-none-any.whl" },
    @{ Name = "h11"; Version = "0.16.0"; File = "h11-0.16.0-py3-none-any.whl" },
    @{ Name = "sniffio"; Version = "1.3.1"; File = "sniffio-1.3.1-py3-none-any.whl" },
    @{ Name = "typing-extensions"; Version = "4.14.1"; File = "typing_extensions-4.14.1-py3-none-any.whl" }
)

foreach ($Package in $Packages) {
    $WheelPath = Join-Path $CacheDir $Package.File
    $MetadataUri = "https://pypi.org/pypi/$($Package.Name)/$($Package.Version)/json"
    Write-Host "Preparing $($Package.Name) $($Package.Version)..."
    $Metadata = Invoke-RestMethod -Uri $MetadataUri
    $Release = $Metadata.urls | Where-Object { $_.filename -eq $Package.File } | Select-Object -First 1
    if (-not $Release) {
        throw "Required wheel not found on PyPI: $($Package.File)"
    }
    if (-not (Test-Path -LiteralPath $WheelPath)) {
        Invoke-WebRequest -Uri $Release.url -OutFile $WheelPath
    }
    $ActualHash = (Get-FileHash -LiteralPath $WheelPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $ExpectedHash = $Release.digests.sha256.ToLowerInvariant()
    if ($ActualHash -ne $ExpectedHash) {
        throw "SHA256 verification failed: $($Package.File)"
    }
    tar -xf $WheelPath -C $VendorDir
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to extract wheel: $($Package.File)"
    }
}

# Keep the official WebSocket transport, but avoid importing every generated
# OpenAPI model (20,000+ files) at service startup. REST calls are implemented
# against Feishu's documented endpoints in local_stamp_app/feishu_gateway.py.
$InitPath = Join-Path $VendorDir "lark_oapi\__init__.py"
$LightweightInit = @'
"""Lightweight entry point used by the portable stamping service."""

from . import ws
'@
Set-Content -LiteralPath $InitPath -Value $LightweightInit -Encoding UTF8

$WsClientPath = Join-Path $VendorDir "lark_oapi\ws\client.py"
$WsClient = Get-Content -LiteralPath $WsClientPath -Raw -Encoding UTF8
$WsClient = $WsClient.Replace(
    "from typing import Callable, Dict, Mapping, Optional",
    "from typing import Any, Callable, Dict, Mapping, Optional"
)
$WsClient = $WsClient.Replace(
    "from lark_oapi.event.dispatcher_handler import EventDispatcherHandler`r`n",
    ""
)
$WsClient = $WsClient.Replace(
    "from lark_oapi.event.dispatcher_handler import EventDispatcherHandler`n",
    ""
)
$WsClient = $WsClient.Replace(
    "event_handler: EventDispatcherHandler = None,",
    "event_handler: Any = None,"
)
Set-Content -LiteralPath $WsClientPath -Value $WsClient -Encoding UTF8

Write-Host "Feishu SDK and dependencies installed in $VendorDir" -ForegroundColor Green
