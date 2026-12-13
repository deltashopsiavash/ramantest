#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root (sudo -i)."; exit 1; }
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
curl --proto '=https' --tlsv1.2 -fsSL --retry 3 https://raw.githubusercontent.com/deltashopsiavash/ramantest/main/install.sh -o "$tmp"
bash "$tmp" update
