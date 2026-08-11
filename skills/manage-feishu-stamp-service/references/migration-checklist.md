# Migration checklist

## Before copying

- Identify the application root and confirm the source service works.
- Back up the complete folder through a company-approved encrypted channel.
- Do not send `config/feishu.json`, App Secret, or seal PNGs through public chat or an unapproved cloud drive.
- Record whether historical `data/` logs and output files must be retained.

## New computer

1. Use Windows 10/11 or Windows Server 2019 or later.
2. Copy the entire folder to a stable local directory, preferably `C:\LocalStampFeishuService`.
3. Ensure the computer has correct time, reliable power and network, no automatic sleep, and outbound HTTPS/WSS access to Feishu.
4. Run the skill validation script. Fix all path, JSON, file, and hash failures before starting the service.
5. If the App Secret was exposed or rotated, enter the new value locally and do not paste it into Codex chat.
6. Install the scheduled task as administrator. It runs as `SYSTEM` at Windows startup and retries after failures.
7. Send one non-sensitive test PDF to the bot and inspect the returned stamped PDF.

## Cutover

1. Confirm the new server handled the test successfully.
2. Disable autostart and stop the old service.
3. Send one more test PDF and confirm only one result is returned.
4. Retain the old folder offline for rollback until the new server has operated reliably.

## Shared users

- Add users or departments to the Feishu application's availability scope and publish changes when required by the platform.
- Have each unapproved user message the bot to obtain their `open_id` rejection hint.
- Add exact IDs to `allowed_open_ids`; do not enable `allow_all_senders` in production.
- Restart the scheduled task after editing configuration.

## Rollback

1. Remove or stop the new server task.
2. Restore the previous known-good folder/configuration on the old host.
3. Start only the old service and test once.
4. Never keep both hosts active during rollback.
