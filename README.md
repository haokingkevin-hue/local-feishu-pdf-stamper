# Local Feishu PDF Stamper

A Windows application for applying authorized company-seal PNG overlays to fixed-template PDF contracts and invoices. It uses deterministic PDF text and layout rules—no large language model or AI API is required.

The project includes:

- A local desktop application for selecting and processing multiple PDFs.
- A Feishu enterprise bot service using the official long-connection SDK.
- Exact company-name matching in configured seller and buyer regions.
- Per-seal SHA256 verification and output audit records.
- Sender allowlists, message deduplication, file-size limits, and optional confirmation.
- Windows startup scripts for desktop and always-on server deployments.
- A shareable Codex skill for configuration, migration, allowlist management, and diagnosis.

## Important limitation

The output contains a PNG image overlay. It is not a certificate-authority digital signature. Use this software only for documents and seals you are authorized to process.

## Requirements

- Windows 10/11 or Windows Server 2019+
- Python 3.12
- Fixed PDF templates with extractable text
- Transparent PNG seal images you are authorized to use
- For bot mode: a Feishu enterprise self-built application

## Local setup

Clone the repository and create private configuration files from the examples:

```powershell
Copy-Item .\config\companies.example.json .\config\companies.json
Copy-Item .\config\templates.example.json .\config\templates.json
Copy-Item .\config\feishu.example.json .\config\feishu.json
```

Place seal PNGs under `stamps/`, update `config/companies.json`, and calculate each seal hash:

```powershell
Get-FileHash ".\stamps\example_seller.png" -Algorithm SHA256
```

Use forward-slash relative paths such as `stamps/example_seller.png`. Do not use absolute drive paths if the application needs to remain portable.

Install and run the desktop application:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

## Feishu bot mode

Follow [FEISHU_SETUP.md](FEISHU_SETUP.md) to configure application permissions, long-connection events, availability scope, credentials, and exact user allowlists.

Install the pinned Feishu SDK bundle, validate configuration, and start the service:

```powershell
powershell -ExecutionPolicy Bypass -File .\install_feishu_sdk.ps1
.\.venv\Scripts\python.exe .\feishu_service_entry.py --check-config
.\.venv\Scripts\python.exe .\feishu_service_entry.py
```

For an always-on Windows server, use `install_server_task.ps1` from an elevated PowerShell session after the application folder has been moved to a stable local path.

## Codex skill

The repository includes `skills/manage-feishu-stamp-service`. The skill contains only operational instructions, deterministic PowerShell helpers, references, and example configuration. It contains no executable, real seal, company configuration, credential, PDF, log, or database.

Install it for the current Windows user:

```powershell
Copy-Item -Recurse -Force `
  .\skills\manage-feishu-stamp-service `
  "$env:USERPROFILE\.codex\skills\manage-feishu-stamp-service"
```

Restart Codex and ask:

```text
Use $manage-feishu-stamp-service to validate and deploy C:\LocalStampFeishuService
```

## Tests

The test suite creates synthetic companies, seals, PDFs, and configuration in temporary directories. It does not require real seals or credentials.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-feishu.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\validate_public_repo.ps1
```

## Build

Build the desktop executable first, then build the Feishu service:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
powershell -ExecutionPolicy Bypass -File .\install_feishu_sdk.ps1
powershell -ExecutionPolicy Bypass -File .\build_feishu_service.ps1
```

Generated executables, build folders, real configuration, seals, PDFs, logs, and databases are excluded by `.gitignore` and must not be committed.

Commit source and example files to GitHub. Publish Windows binaries as sanitized GitHub Release assets rather than committing them to Git. A configured internal deployment package must remain outside GitHub.

## Security

- Prefer environment variables `FEISHU_APP_ID` and `FEISHU_APP_SECRET` on managed servers.
- Keep `allow_all_senders` set to `false` in production and authorize exact `open_id` values.
- Restrict filesystem access to configuration, seals, audit logs, and generated documents.
- Never commit `config/feishu.json`, `config/companies.json`, seal PNGs, customer PDFs, logs, or databases.
- If a credential is committed, rotate it immediately; deleting the file in a later commit is insufficient.

See [SECURITY.md](SECURITY.md) for reporting guidance.
