# Operations reference

## User authorization

Two independent controls apply:

1. The Feishu app availability scope controls who can see and open the bot.
2. `config/feishu.json` `allowed_open_ids` controls who can submit stamping work.

Keep `allow_all_senders` false. An unauthorized user can message the bot to receive their own `open_id`; an administrator can then add the exact value. Restart the service after configuration changes.

## Startup modes

- A user Startup shortcut runs only after that Windows user signs in.
- The scheduled task `LocalStampFeishuService` runs as `SYSTEM` at Windows startup and is preferred for an always-on server.
- Install only one startup mode on a host.

## Service restart

Identify processes by executable path, not only by display name. A PyInstaller one-file executable normally creates two same-name processes for one service instance. Stop only processes whose executable path is inside the confirmed application root, then start the configured launcher or scheduled task.

## Diagnosis order

1. Validate companies, relative paths, and seal hashes.
2. Validate Feishu JSON without printing credentials.
3. Confirm one startup mechanism and one service instance.
4. Check errors after the most recent start, not stale historical errors.
5. Check direct TCP 443 access to `open.feishu.cn` only with authorization.
6. Ask the user to send one harmless PDF for end-to-end confirmation.

## Security

- Prefer `FEISHU_APP_ID` and `FEISHU_APP_SECRET` environment variables on managed servers.
- Restrict NTFS access to the application root.
- Rotate a credential immediately if it enters chat, logs, Git, screenshots, or an unapproved transfer channel.
- A PNG overlay is not a certificate-authority digital signature.
