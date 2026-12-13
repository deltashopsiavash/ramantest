#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo "Run as root (sudo -i)."; exit 1; }
MODE=install
if [[ $# -gt 0 ]]; then MODE="$1"; fi
[[ "$MODE" == install || "$MODE" == update ]] || exit 2
APP=/opt/ramantest
DATA=/var/lib/ramantest
CONF=/etc/ramantest
REPO=deltashopsiavash/ramantest
REV="${RAMAN_REV:-}"
MIN_VERSION="${RAMAN_MIN_VERSION:-}"
SERVICE=ramantest.service
if [[ "$MODE" == update && ! -s "$CONF/config.json" ]]; then
  echo "Bot is not installed."; exit 1
fi
if ! command -v python3 >/dev/null || ! command -v curl >/dev/null || ! /usr/bin/python3 -c "import cryptography.fernet, requests, qrcode, PIL" >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y python3 curl ca-certificates python3-cryptography python3-requests python3-qrcode python3-pil
fi
command -v systemctl >/dev/null || { echo "systemd is required."; exit 1; }
command -v flock >/dev/null || { echo "flock is required."; exit 1; }
exec 9>/run/ramantest-install.lock
flock -n 9 || { echo "Another install/update is running."; exit 1; }
getent passwd ramantest >/dev/null || useradd --system --user-group --home-dir "$DATA" --shell /usr/sbin/nologin ramantest
install -d -m 0755 -o root -g root "$APP"
install -d -m 0700 -o ramantest -g ramantest "$DATA"
install -d -m 0750 -o root -g ramantest "$CONF"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
if [[ -z "$REV" ]]; then
  REV=$(curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 10 --max-time 30 \
    -H 'Cache-Control: no-cache' "https://api.github.com/repos/$REPO/commits/main?fresh=$(date +%s%N)" | \
    /usr/bin/python3 -c 'import json,sys; print(json.load(sys.stdin)["sha"])')
fi
[[ "$REV" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid release commit"; exit 1; }
BASE="https://raw.githubusercontent.com/$REPO/$REV"
curl --proto '=https' --tlsv1.2 -fsSL --retry 3 --connect-timeout 10 --max-time 60 "$BASE/bot.py" -o "$TMP/bot.py"
VERSION=$(/usr/bin/python3 - "$TMP/bot.py" "$APP/bot.py" "$MIN_VERSION" <<'PY'
import ast,sys,os
def version(path):
    tree=ast.parse(open(path,encoding="utf-8").read())
    for n in tree.body:
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="VERSION" for t in n.targets):
            return ast.literal_eval(n.value)
    raise SystemExit("VERSION not found")
def parts(s):
    return tuple(int(i) for i in s.split("."))
new=version(sys.argv[1])
if os.path.exists(sys.argv[2]) and parts(new)<parts(version(sys.argv[2])):
    raise SystemExit("Refusing to install older bot version")
if sys.argv[3] and parts(new)<parts(sys.argv[3]):
    raise SystemExit("Downloaded version is below requested minimum")
print(new)
PY
)
SHA256=$(sha256sum "$TMP/bot.py" | cut -d' ' -f1)
echo "Release commit: $REV"
echo "Downloaded bot version: $VERSION"
echo "SHA256: $SHA256"
/usr/bin/python3 -m py_compile "$TMP/bot.py"
/usr/bin/python3 -c "import cryptography.fernet, requests, qrcode, PIL"
if [[ ! -s "$CONF/config.json" ]]; then
  python3 - "$TMP/config.json" <<'PY'
import getpass,json,re,sys,urllib.request
token=getpass.getpass("Telegram bot token: ").strip()
if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+",token):
    raise SystemExit("Invalid bot token format.")
with open("/dev/tty") as tty:
    print("Numeric Telegram ADMIN user ID (your own account, not the bot): ",end="",flush=True)
    admin=tty.readline().strip()
if not admin.isascii() or not admin.isdecimal() or not 0<int(admin)<2**63:
    raise SystemExit("Invalid admin ID.")
try:
    with urllib.request.urlopen("https://api.telegram.org/bot"+token+"/getMe",timeout=15) as f:
        r=json.load(f)
    if not r.get("ok"): raise ValueError()
    bot_id=r["result"]["id"]
except Exception:
    raise SystemExit("Telegram token verification failed; check connectivity and token.")
with open(sys.argv[1],"w") as f: json.dump({"token":token,"admin_id":int(admin),"bot_id":bot_id},f)
print("Bot verified. Numeric bot ID:",bot_id)
PY
  install -m 0640 -o root -g ramantest "$TMP/config.json" "$CONF/config.json"
fi
cat > "$TMP/service" <<'UNIT'
[Unit]
Description=Raman trial subscription bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ramantest
Group=ramantest
WorkingDirectory=/opt/ramantest
Environment=RAMAN_CONFIG=/etc/ramantest/config.json
Environment=RAMAN_DATA=/var/lib/ramantest
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/usr/bin/python3 -u /opt/ramantest/bot.py
Restart=always
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/ramantest

[Install]
WantedBy=multi-user.target
UNIT
HAD_OLD=0
if [[ -f "$APP/bot.py" ]]; then
  HAD_OLD=1
  cp -p "$APP/bot.py" "$TMP/old.py"
fi
if [[ -f "/etc/systemd/system/$SERVICE" ]]; then
  cp -p "/etc/systemd/system/$SERVICE" "$TMP/old.service"
fi
rollback() {
  echo "Update failed; restoring previous application if available."
  if [[ "$HAD_OLD" == 1 ]]; then
    install -m 0644 "$TMP/old.py" "$APP/bot.py"
    if [[ -f "$TMP/old.service" ]]; then
      install -m 0644 "$TMP/old.service" "/etc/systemd/system/$SERVICE"
    fi
    systemctl daemon-reload
    systemctl restart "$SERVICE" || true
  fi
}
trap 'rollback; exit 1' ERR
systemctl stop "$SERVICE" 2>/dev/null || true
rm -f "$DATA/running.json" "$DATA/running.json.tmp"
if [[ -f "$DATA/bot.sqlite3" ]]; then
  install -d -m 0700 "$CONF/backups"
  python3 - "$DATA/bot.sqlite3" "$CONF/backups/bot-$(date -u +%Y%m%dT%H%M%SZ).sqlite3" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as source, sqlite3.connect(sys.argv[2]) as target:
    source.backup(target)
PY
fi
install -m 0644 -o root -g root "$TMP/bot.py" "$APP/bot.py"
install -m 0644 -o root -g root "$TMP/service" "/etc/systemd/system/$SERVICE"
systemctl daemon-reload
systemctl enable --now "$SERVICE"
READY=0
for attempt in $(seq 1 30); do
  PID=$(systemctl show -p MainPID --value "$SERVICE")
  if systemctl is-active --quiet "$SERVICE" && /usr/bin/python3 - "$DATA/running.json" "$PID" "$VERSION" "$SHA256" <<'PY'
import json,sys
try:
    r=json.load(open(sys.argv[1]))
    assert int(sys.argv[2])>0 and r["pid"]==int(sys.argv[2])
    assert r["version"]==sys.argv[3] and r["sha256"]==sys.argv[4]
except (OSError,ValueError,KeyError,AssertionError):
    sys.exit(1)
PY
  then READY=1; break; fi
  sleep 1
done
if [[ "$READY" != 1 ]]; then
  echo "New bot did not confirm startup; inspect journalctl -u ramantest."
  false
fi
trap - ERR
echo "Raman test bot $MODE complete."
echo "Verified running version: $VERSION (PID $PID)"
echo "Open your bot in Telegram and send /start."
echo "Status: systemctl status ramantest --no-pager"
echo "Logs: journalctl -u ramantest -n 50 --no-pager"
