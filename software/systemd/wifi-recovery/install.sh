#!/bin/bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then
    echo 'Run this installer with sudo from a normal terminal.' >&2
    exit 1
fi
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
for tool in python3 nmcli ip ping arping systemctl; do
    command -v "$tool" >/dev/null || { echo "Missing dependency: $tool" >&2; exit 1; }
done
interface=${WIFI_INTERFACE:-wlan0}
uuid=${WIFI_CONNECTION_UUID:-$(nmcli -g GENERAL.CON-UUID device show "$interface")}
if [[ ! $interface =~ ^[a-zA-Z0-9_.-]+$ || ! $uuid =~ ^[a-fA-F0-9-]{36}$ ]]; then
    echo 'Connect Wi-Fi first, or supply WIFI_INTERFACE and WIFI_CONNECTION_UUID.' >&2
    exit 1
fi
profile_type=$(nmcli -g connection.type connection show uuid "$uuid")
[[ $profile_type == 802-11-wireless ]] || { echo 'Selected profile is not Wi-Fi.' >&2; exit 1; }
# Preserve the original configuration on a repeat install.
if [[ -f /etc/default/wifi-recovery && ! -f /etc/default/wifi-recovery.before-install ]]; then
    cp -a /etc/default/wifi-recovery /etc/default/wifi-recovery.before-install
fi
install -o root -g root -m 0755 wifi-recovery.py /usr/local/sbin/wifi-recovery.py
install -o root -g root -m 0644 wifi-recovery.service wifi-recovery.timer /etc/systemd/system/
printf 'WIFI_INTERFACE=%s\nWIFI_CONNECTION_UUID=%s\n' "$interface" "$uuid" > /etc/default/wifi-recovery
chmod 0644 /etc/default/wifi-recovery
systemctl daemon-reload
systemctl enable --now wifi-recovery.timer
systemctl status wifi-recovery.timer --no-pager
echo 'Installed. Wi-Fi has not been disconnected. Checks begin via the timer.'
