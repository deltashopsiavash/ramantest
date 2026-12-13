# Raman Test Bot

Independent Persian Telegram bot for issuing free trial accounts on PasarGuard. Python standard library, SQLite, systemd. Ubuntu 22.04/24.04 recommended.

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
