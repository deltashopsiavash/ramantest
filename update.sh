#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root (sudo -i)."; exit 1; }
repo=deltashopsiavash/ramantest
rev=$(curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 10 --max-time 30 \
  -H 'Cache-Control: no-cache' "https://api.github.com/repos/$repo/commits/main?fresh=$(date +%s%N)" | \
  /usr/bin/python3 -c 'import json,sys; print(json.load(sys.stdin)["sha"])')
[[ "$rev" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid release commit"; exit 1; }
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
curl --proto '=https' --tlsv1.2 -fsSL --retry 3 --connect-timeout 10 --max-time 60 "https://raw.githubusercontent.com/$repo/$rev/install.sh" -o "$tmp"
RAMAN_REV="$rev" bash "$tmp" update
