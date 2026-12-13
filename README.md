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

## v1.1.3 — server management and group permissions

The full groups endpoint requires groups.read. If denied or unavailable, the bot tries the official groups.read_simple endpoint, which returns only the account's authorized groups; the administrator must choose an active group with inbounds. If neither endpoint is available, grant the panel account appropriate group read permissions and allowed group scope. Issuing users also requires users.create and users.read. No permission bypass is performed.

Management → Server settings → Registered servers → select a server: change IPv4:port, subscription domain, login username/password, enable/disable, or delete. IP/login/password changes are validated before replacing previous settings; changed certificates require independent fingerprint confirmation. IP changes are blocked while a claim is pending to avoid sending it to the wrong panel. If moving to a different panel, ensure existing plan group IDs are valid there. Domain updates affect new links only. Disable hides the server's plans and stops issuance without deleting them; enable restores availability. Delete removes the server from the UI, clears stored login credentials and deactivates its plans, while retaining historical records and leaving remote subscriptions untouched. Old databases and backups are migrated automatically.

## v1.1.4 — group picker

When creating a plan, select one or more authorized groups using Telegram inline buttons. Selections are shown with a check mark and persist across pages; Select all, Clear and Confirm controls are available. No manual group ID entry is required. Old or unauthorized callbacks cannot change the active selection.

## v1.1.6 — subscription delivery

Absolute subscription URLs from the panel are preserved verbatim (scheme, hostname, port, path, signed token and query). The configured subscription domain and optional port are used only for relative API links. PasarGuard can generate a different signed token for the same user at different times, so a later dashboard link need not be byte-for-byte identical. The bot generates a PNG QR code locally from the exact delivered URL, sends it as a Telegram photo with subscription information and a native copy-text button (Telegram limit 256 characters). Longer links remain copyable as code text. If photo delivery fails, the text and copy button are sent instead. Legacy completed claims are refreshed from the panel on re-request after verifying the account identity, without creating an additional trial or consuming quota; refreshed links are saved. The installer automatically installs qrcode and Pillow.

## v1.1.7 — durable admin reports

New-user, new-trial and error reports remain enabled for all current admins. Reports use a dedicated priority delivery pool, separate from broadcasts. Failed report deliveries remain in SQLite and retry with capped backoff instead of being silently discarded. Management → Admin reports shows this admin's pending count, last successful send, last error, test report and retry controls. Admin /start also requeues that admin's pending reports. Deleted historical reports cannot be reconstructed automatically; existing pending reports are migrated. Reopening an already-issued subscription is not a new trial and does not send another issuance report.

## v1.1.8 — clean menus and quota warnings

Navigation edits the clicked Telegram text menu in place, including the administrator's interactive setup prompts. A replacement menu is sent only when the old message cannot be edited or no menu is available. Actual subscription QR photos, private messages, reports and backup files remain independent deliveries. Built-in and dynamic inline buttons have icons; user-supplied emoji are preserved. User management now has separate, idempotent Block and Unblock actions. When the per-plan quota is exhausted, no prior link or QR is resent and no new panel request or claim is created. The user sees a Telegram alert with the configurable warning (Management → Buttons → Edit quota warning; up to 200 UTF-16 units). If the alert is unavailable, the warning is displayed in the current menu. Existing quota rules, admin resets and custom allowances remain intact.
