---
name: manage-feishu-stamp-service
description: Configure, validate, deploy, migrate, operate, and diagnose the portable Windows Feishu PDF stamping service. Use when Codex needs to locate “本地自动盖章软件”, add or remove companies and seal PNGs, refresh SHA256 values, repair portable JSON paths, manage exact Feishu open_id allowlists, inspect service processes and logs without exposing credentials, install or remove the boot-time scheduled task, move the service to another Windows PC, or troubleshoot startup and Feishu long-connection failures.
---

# Manage Feishu Stamp Service

Operate the portable service deterministically. Keep seals, credentials, PDFs, logs, and databases outside this skill.

## Select the workflow

1. Locate the application root dynamically. Require `飞书盖章服务.exe`, `_internal/`, `config/`, and `stamps/`. Do not assume a drive letter or username.
2. For company or seal changes, read [references/config-schema.md](references/config-schema.md) and use `scripts/configure_companies.ps1`.
3. For migration or server-task installation, read [references/migration-checklist.md](references/migration-checklist.md) and use `scripts/migrate_feishu_stamp_server.ps1`.
4. For Feishu user authorization, read [references/operations.md](references/operations.md) and use `scripts/manage_allowed_users.ps1`.
5. For service, startup, connection, or log diagnosis, use `scripts/diagnose_feishu_service.ps1`.

## Validate before changing anything

Run both validation commands:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/configure_companies.ps1 -AppRoot "<app-root>" -ValidateOnly
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/migrate_feishu_stamp_server.ps1 -AppRoot "<app-root>" -Action Validate
```

Report only company names, seal basenames, hash status, allowlist count, non-secret mode flags, process/task state, and validation failures. Never print raw `feishu.json`, `app_secret`, WebSocket URLs, access keys, tickets, or unredacted logs.

## Change companies or seals

1. Build a mapping from `assets/company-mapping.example.json` using exact legal names and exact aliases.
2. Tell the user that `config/companies.json` will be replaced and a timestamped backup will be created.
3. Run:

   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/configure_companies.ps1 -AppRoot "<app-root>" -MappingPath "<mapping.json>"`

4. Preserve PNG bytes. Use forward-slash relative paths such as `stamps/company.png`; never write absolute drive paths.
5. Reject missing files, duplicate IDs or names, path traversal, ambiguous aliases, and SHA256 mismatches.

## Manage authorized Feishu users

- Validate/list masked IDs:

  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/manage_allowed_users.ps1 -AppRoot "<app-root>" -Action List`

- Add an exact ID:

  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/manage_allowed_users.ps1 -AppRoot "<app-root>" -Action Add -OpenId "ou_xxx"`

- Remove an exact ID only after confirming the target:

  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/manage_allowed_users.ps1 -AppRoot "<app-root>" -Action Remove -OpenId "ou_xxx"`

Keep `allow_all_senders` false in production. Ensure the same user or department is also in the Feishu application's availability scope. Restart the service after a successful change.

## Diagnose and migrate

- Diagnose without starting or stopping anything:

  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/diagnose_feishu_service.ps1 -AppRoot "<app-root>"`

- Add `-TestNetwork` only when external network testing is authorized.
- Install the boot-time task only after validation succeeds and the user authorizes an administrator-level system change:

  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/migrate_feishu_stamp_server.ps1 -AppRoot "<app-root>" -Action Install`

- Test one harmless PDF on the new host. Disable the old host only after success. Never keep two hosts active for the same Feishu app because deduplication databases are local.

## Safety boundaries

- Treat `config/feishu.json`, `stamps/`, output PDFs, audit logs, and databases as confidential.
- Never request an App Secret in chat. Ask the administrator to enter or rotate it locally or through a secure secret mechanism.
- Do not modify, optimize, re-export, or disclose seal PNGs.
- Do not upload configured deployment packages to GitHub. Publish only source, example configuration, synthetic tests, and this skill.
- Do not delete audit data or legacy folders unless the user explicitly approves exact targets after a read-only inventory.
- Do not promise uninterrupted availability; power, sleep settings, Windows health, system time, and outbound Feishu HTTPS/WSS access still matter.
