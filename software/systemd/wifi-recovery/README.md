# Wi-Fi connectivity recovery

Optional system service for recovering a Wi-Fi connection that stops passing
traffic. It works independently of Tailscale. Installation requires a host
terminal with sudo and NetworkManager managing the Wi-Fi interface.

Install while connected to the intended Wi-Fi network:

```sh
sudo bash software/systemd/wifi-recovery/install.sh
```

The installer pins the currently active Wi-Fi profile UUID on wlan0. It does not
disconnect Wi-Fi during installation. It copies root-owned files to system
directories; the running service does not execute files from this user directory.

Checks start three minutes after boot and recur about once a minute. The watchdog
tests the local IPv4 gateway with ARP, then ICMP. Three successive failures cause a
disconnect and explicit activation of the saved profile. Attempts are limited to
one per ten minutes, including failed attempts. State is kept across service runs
in /run/wifi-recovery and resets on reboot. Each command has a timeout.

Disabled Wi-Fi, unmanaged devices, connection transitions and a different active
profile are left alone. NetworkManager query errors cause a logged error without
recovery. Internet, DNS and Tailscale failures alone do not trigger recovery.
This targets local network connectivity failures; it will not detect every possible
driver fault (for example, one that still answers ARP) or recover a frozen OS.
It never reboots, unloads drivers or restarts NetworkManager globally.

Inspect:

```sh
systemctl status wifi-recovery.timer
journalctl -u wifi-recovery.service --since today
```

Recovery briefly interrupts Wi-Fi. Before intentionally disconnecting Wi-Fi for
maintenance, stop the timer; a disconnected managed device otherwise counts as
failure. To disable recovery permanently:

```sh
sudo systemctl disable --now wifi-recovery.timer
sudo systemctl stop wifi-recovery.service
```

To resume: `sudo systemctl enable --now wifi-recovery.timer`.
Configuration is in /etc/default/wifi-recovery. Wi-Fi power saving is unchanged.

Local verification (uses simulated command responses, never touches networking):

```sh
python3 software/systemd/wifi-recovery/test_wifi_recovery.py
```
