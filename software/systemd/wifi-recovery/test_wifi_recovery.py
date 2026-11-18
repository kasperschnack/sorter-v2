#!/usr/bin/python3
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "recovery", Path(__file__).with_name("wifi-recovery.py"))
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)
REAL_RUN = recovery.run
UUID = "00000000-0000-0000-0000-000000000001"


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state = Path(self.directory.name) / "state.json"
        self.commands = []
        self.responses = {
            "radio": (True, "enabled"), "state": (True, "100 (connected)"),
            "active": (True, UUID),
            "routes": (True, '[{"gateway":"192.168.1.1"}]'),
            "arp": (True, ""), "ping": (False, ""), "up": (True, ""),
        }
        mock = patch.object(recovery, "run", side_effect=self.command)
        mock.start()
        self.addCleanup(mock.stop)
        quiet = patch.object(recovery, "log")
        quiet.start()
        self.addCleanup(quiet.stop)

    def command(self, *args, **kwargs):
        self.commands.append(args)
        if args[:3] == ("nmcli", "radio", "wifi"):
            return self.responses["radio"]
        if args[:2] == ("nmcli", "-g"):
            return self.responses["state" if args[2] == "GENERAL.STATE" else "active"]
        if args[0] == "ip":
            return self.responses["routes"]
        if args[0] == "arping":
            return self.responses["arp"]
        if args[0] == "ping":
            return self.responses["ping"]
        if "up" in args:
            return self.responses["up"]
        return True, ""

    def tick(self, now):
        recovery.tick("wlan0", UUID, self.state, now)

    def attempts(self):
        return sum("disconnect" in command for command in self.commands)

    def fail_gateway(self):
        self.responses["arp"] = False, ""

    def test_healthy_arp_does_not_reconnect_or_require_icmp(self):
        for now in (0, 60, 120, 180):
            self.tick(now)
        self.assertEqual(self.attempts(), 0)
        self.assertFalse(any(command[0] == "ping" for command in self.commands))

    def test_icmp_fallback(self):
        self.fail_gateway()
        self.responses["ping"] = True, ""
        for now in (0, 60, 120):
            self.tick(now)
        self.assertEqual(self.attempts(), 0)

    def test_three_failures_and_cooldown_across_invocations(self):
        self.fail_gateway()
        self.tick(0)
        self.tick(60)
        self.assertEqual(self.attempts(), 0)
        self.tick(120)
        self.assertEqual(self.attempts(), 1)
        for now in (180, 240, 300, 719):
            self.tick(now)
        self.assertEqual(self.attempts(), 1)
        self.tick(720)
        self.assertEqual(self.attempts(), 2)

    def test_success_resets_failure_streak(self):
        self.fail_gateway()
        self.tick(0)
        self.tick(60)
        self.responses["arp"] = True, ""
        self.tick(120)
        self.fail_gateway()
        self.tick(180)
        self.tick(240)
        self.assertEqual(self.attempts(), 0)

    def test_disabled_unmanaged_transition_and_other_profile_skip(self):
        for field, response in (
            ("radio", (True, "disabled")),
            ("state", (True, "10 (unmanaged)")),
            ("state", (True, "50 (connecting)")),
            ("active", (True, "another-profile")),
        ):
            with self.subTest(field=field, response=response):
                old = self.responses[field]
                self.responses[field] = response
                self.fail_gateway()
                for now in (0, 60, 120):
                    self.tick(now)
                self.responses[field] = old
                self.assertEqual(self.attempts(), 0)
                self.assertEqual(json.loads(self.state.read_text())["failures"], 0)

    def test_no_gateway_recovers(self):
        self.responses["routes"] = True, "[]"
        for now in (0, 60, 120):
            self.tick(now)
        self.assertEqual(self.attempts(), 1)

    def test_disconnected_device_activates_pinned_profile(self):
        self.responses["state"] = True, "30 (disconnected)"
        self.responses["active"] = True, "--"
        for now in (0, 60, 120):
            self.tick(now)
        self.assertIn(("nmcli", "--wait", "30", "connection", "up", "uuid", UUID,
                       "ifname", "wlan0"), self.commands)

    def test_failed_activation_restores_autoconnect_and_respects_cooldown(self):
        self.fail_gateway()
        self.responses["up"] = False, ""
        for now in (0, 60, 120, 180, 240, 300):
            self.tick(now)
        self.assertEqual(self.attempts(), 1)
        self.assertIn(("nmcli", "device", "set", "wlan0", "autoconnect", "yes"),
                      self.commands)

    def test_query_error_does_not_disconnect(self):
        self.responses["state"] = False, ""
        with self.assertRaises(RuntimeError):
            self.tick(0)
        self.assertEqual(self.attempts(), 0)

    def test_command_timeout_is_a_failed_probe(self):
        with patch.object(recovery.subprocess, "run", side_effect=
                          recovery.subprocess.TimeoutExpired("arping", 12)):
            self.assertEqual(REAL_RUN("arping"), (False, ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
