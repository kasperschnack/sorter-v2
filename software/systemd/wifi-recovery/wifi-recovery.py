#!/usr/bin/python3
"""Check local Wi-Fi connectivity; reconnect after sustained gateway failure."""
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import time


def run(*args, timeout=12):
    try:
        result = subprocess.run(args, text=True, capture_output=True, timeout=timeout,
                                env={**os.environ, "LC_ALL": "C"})
        return result.returncode == 0, result.stdout.strip()
    except subprocess.TimeoutExpired:
        return False, ""


def log(message):
    print(message, flush=True)


def check(interface, uuid):
    ok, radio = run("nmcli", "radio", "wifi")
    if not ok:
        raise RuntimeError("Cannot query NetworkManager; leaving Wi-Fi alone")
    if radio != "enabled":
        return None, "Wi-Fi radio disabled; skipping"
    ok, state = run("nmcli", "-g", "GENERAL.STATE", "device", "show", interface)
    if not ok:
        raise RuntimeError("Cannot query Wi-Fi device; leaving Wi-Fi alone")
    code = state.split()[0] if state else ""
    if code == "10":
        return None, "Device unmanaged; skipping"
    if code in {"40", "50", "60", "70", "80", "90", "110"}:
        return None, "Connection transition in progress; skipping"
    ok, active = run("nmcli", "-g", "GENERAL.CON-UUID", "device", "show", interface)
    if not ok:
        raise RuntimeError("Cannot query active profile; leaving Wi-Fi alone")
    if active and active != "--" and active != uuid:
        return None, "Another connection profile is active; skipping"
    if code != "100":
        return False, f"Wi-Fi not connected (state {state})"
    ok, routes = run("ip", "-j", "-4", "route", "show", "default", "dev", interface)
    if not ok:
        raise RuntimeError("Cannot query routing table; leaving Wi-Fi alone")
    gateways = []
    for route in json.loads(routes):
        gateway = route.get("gateway")
        if gateway:
            gateways.append(str(ipaddress.IPv4Address(gateway)))
    if not gateways:
        return False, "No IPv4 gateway on Wi-Fi"
    for gateway in gateways:
        # ARP works even when the router ignores ICMP echo. Neither needs DNS,
        # internet access, or Tailscale, so WAN outages don't trigger reconnects.
        if run("arping", "-q", "-c", "2", "-w", "4", "-I", interface, gateway)[0]:
            return True, f"Gateway {gateway} reachable via ARP"
        if run("ping", "-n", "-I", interface, "-c", "2", "-W", "2", gateway)[0]:
            return True, f"Gateway {gateway} reachable via ICMP"
    return False, f"No reply from gateway(s): {', '.join(gateways)}"


def tick(interface, uuid, state_file, now):
    try:
        state = json.loads(state_file.read_text())
    except FileNotFoundError:
        state = {"failures": 0, "last_attempt": None}
    healthy, reason = check(interface, uuid)
    previous = state["failures"]
    state["failures"] = previous + 1 if healthy is False else 0
    if healthy is not True or previous:
        log(f"{reason}; consecutive failures={state['failures']}")
    last = state["last_attempt"]
    attempt = state["failures"] >= 3 and (last is None or now - last >= 600)
    if attempt:
        state.update(failures=0, last_attempt=now)
    # Record before recovery so interrupted/failed attempts respect cooldown.
    temporary = state_file.with_suffix(".tmp")
    temporary.write_text(json.dumps(state) + "\n")
    temporary.replace(state_file)
    if not attempt:
        return
    log(f"Recovering {interface}: reconnecting saved profile {uuid}")
    try:
        run("nmcli", "--wait", "10", "device", "disconnect", interface, timeout=15)
        ok, _ = run("nmcli", "--wait", "30", "connection", "up", "uuid", uuid,
                    "ifname", interface, timeout=35)
        log("Wi-Fi activation succeeded; gateway will be checked next minute" if ok else
            "Wi-Fi activation failed; further recovery held for ten minutes")
    finally:
        # nmcli disconnect inhibits autoconnect; restore it even if up failed.
        ok, _ = run("nmcli", "device", "set", interface, "autoconnect", "yes")
        if not ok:
            log("WARNING: could not restore device autoconnect")


if __name__ == "__main__":
    import sys
    try:
        tick(os.environ.get("WIFI_INTERFACE", "wlan0"),
             os.environ["WIFI_CONNECTION_UUID"],
             Path("/run/wifi-recovery/state.json"), time.monotonic())
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        log(f"Check failed without initiating further recovery: {error}")
        sys.exit(1)
