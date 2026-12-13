# Raman Test Bot

Independent Persian Telegram bot for issuing free trial accounts on PasarGuard. Python, cryptography, SQLite, systemd. Ubuntu 22.04/24.04 recommended.

## Install

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/deltashopsiavash/ramantest/main/install.sh)
```

Enter the bot token and your own numeric Telegram admin user ID. The bot's numeric ID is discovered through getMe. Send /start, then مدیریت → تنظیمات سرور → افزودن سرور → افزودن پلن. A configured active PasarGuard group with inbound(s) is required. The panel address is IPv4:port; the dashboard suffix is handled separately from the API root. HTTP is intentionally supported; use a trusted private network or encrypted tunnel because credentials travel in cleartext over HTTP. Subscription domain must serve HTTPS and the actual panel subscription path.

## Update

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/deltashopsiavash/ramantest/main/update.sh)
```

Settings: /etc/ramantest/config.json. Data: /var/lib/ramantest/bot.sqlite3. SQLite backups before update: /etc/ramantest/backups. Backups and database contain secrets; do not share. Service: ramantest.service.

Limits are per plan per user. Decimal units: 0.1 GB = 100,000,000 bytes. Reset restores eligibility, not remote traffic usage, and never deletes previously issued subscriptions. Editing plans affects new claims only. Custom buttons display text. Broadcast supports text and queues delivery; blocked users are excluded. API group selection is required. Panel credentials are stored locally with restricted filesystem permissions. No webhook or public HTTP server is needed.

## Checks

```bash
systemctl status ramantest --no-pager
journalctl -u ramantest -n 50 --no-pager
```

Live verification requires a valid Telegram token, reachable PasarGuard panel and actual subscription domain. No live credentials are included in this repository.

## v1.1.0

- Management → Backup: configure minutes (120 = two hours, 0 = off), send a manual backup immediately, or upload a .raman file after selecting Restore. Scheduled files are sent to every administrator who has started the bot.
- Backups are authenticated and encrypted with a key derived from the current bot token. Keep the token securely; restoring with a different token is not supported. The snapshot contains the entire local SQLite database (including panel login credentials, user and trial records, buttons, welcome text, extra admins and backup schedule). It does not include the bot token, server OS, or remote panel database. Restore preserves the current Telegram polling offset, drops old queued messages to prevent replay, and saves a private local pre-restore snapshot. Restoring an older backup can restore earlier quota and admin settings; remote panel accounts remain unchanged. The Bot API download limit restricts the encrypted file to 19 MiB; source SQLite file limit is 13 MiB. Keep backup files private.
- Management → Buttons → Edit start text. The new welcome applies to all users.
- Management → Admin: add/remove by numeric Telegram user ID; every added admin has full management rights and receives reports. The installation owner cannot be removed, to prevent lockout. Only appoint trusted admins. Each admin has a separate input session.
- New remarks are random five-digit numbers from 10000 through 99999, with collision checks against existing local and remote accounts. Existing accounts keep their names. There are only 90,000 possible globally reserved local numeric remarks.
- Update installs the cryptography dependency automatically. Existing data are migrated by creating the new admins table without deleting old data.

## v1.1.2 — panel transport

Enter IPv4:port as before. Registration probes HTTPS first without transmitting credentials. If the certificate validates normally, HTTPS is used automatically. If it is self-signed or does not match the IP, the admin must independently verify the SHA-256 fingerprint on the panel host and enter the same fingerprint. All later requests verify that exact certificate before sending credentials or bearer tokens. If the certificate changes, the connection is refused. Plain HTTP remains supported for HTTP-only panels; it is not encrypted. The API root is tried before the dashboard-prefixed route. Existing databases and older backup snapshots are migrated to add the nullable TLS fingerprint field.
