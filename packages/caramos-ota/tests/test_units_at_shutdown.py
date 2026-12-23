"""The units that run dpkg, and the computer going off in the middle of it: no script that dpkg runs may wait for the unit.

Many maintainer scripts call `invoke-rc.d dbus force-reload` (bluez, network-manager, avahi-daemon, ...) and wait for it.
Ubuntu's dbus.service comes after sysinit.target and basic.target, and at a shutdown everything stops in the reverse order
of a start: a unit with systemd's default dependencies, or after a service that has them, keeps those targets up until dpkg
has ended, and dpkg waits for the reload. 15 minutes of logo, then dpkg is killed. test_system_update.py has the same for
the background system update alone."""

from __future__ import annotations

import unittest
from pathlib import Path

UNITS = Path(__file__).resolve().parents[1] / "lib/systemd/system"
SERVICES = ("check", "auto-update", "boot-update", "system-update")
TIMERS = ("check", "system-update")
# What may stand in After=: file systems, and units that stop nothing and that nothing of a shutdown waits for.
MOUNTS = {"boot.mount", "boot-efi.mount", "home.mount"}

EMERGENCY = {"emergency.service", "emergency.target"}


def values(name: str, key: str) -> list[str]:
    lines = (UNITS / f"caramos-ota-{name}").read_text(encoding="utf-8").splitlines()
    return [line.split("=", 1)[1].strip() for line in lines if line.startswith(f"{key}=")]


def words(name: str, key: str) -> set[str]:
    return set(" ".join(values(name, key)).split())


class ShutdownTests(unittest.TestCase):
    def test_every_unit_that_runs_dpkg_is_here(self) -> None:
        self.assertEqual({f"caramos-ota-{name}.service" for name in SERVICES}, {path.name for path in UNITS.glob("*.service")})
        self.assertEqual({f"caramos-ota-{name}.timer" for name in TIMERS}, {path.name for path in UNITS.glob("*.timer")})

    def test_the_shutdown_goes_on_beside_them(self) -> None:
        for name in (*(f"{name}.service" for name in SERVICES), *(f"{name}.timer" for name in TIMERS)):
            with self.subTest(name):
                self.assertEqual(["no"], values(name, "DefaultDependencies"))
                # What is left of the default ones: the shutdown asks the unit to stop, and ends after it.
                self.assertEqual({"shutdown.target"}, words(name, "Conflicts") - EMERGENCY)
                self.assertIn("shutdown.target", words(name, "Before"))
                self.assertLessEqual(words(name, "After"), MOUNTS | {"caramos-ota-check.service"})
                for key in ("Requires", "BindsTo", "PartOf", "Requisite"):
                    self.assertEqual([], values(name, key), key)

    def test_nothing_of_a_start_goes_on_in_emergency_mode(self) -> None:
        """A drive that cannot be mounted ends in the emergency shell, which stops sysinit.target and all that requires it,
        as the default dependencies do. A start brings these three (WantedBy=); the other services come through a timer."""

        brought = {name for name in (*(f"{name}.service" for name in SERVICES), *(f"{name}.timer" for name in TIMERS))
                   if values(name, "WantedBy")}
        self.assertEqual({"boot-update.service", "check.timer", "system-update.timer"}, brought)
        for name in brought:
            self.assertLessEqual(EMERGENCY, words(name, "Conflicts"), name)

    def test_the_automatic_update_still_comes_after_the_check(self) -> None:
        self.assertIn("caramos-ota-check.service", words("auto-update.service", "After"))

    def test_the_drives_stay_until_dpkg_has_ended(self) -> None:
        for name in SERVICES:
            with self.subTest(name):
                paths = words(f"{name}.service", "RequiresMountsFor")
                self.assertLessEqual({"/usr", "/etc", "/var/lib/dpkg", "/var/cache/apt/archives", "/var/log", "/tmp"}, paths)
                # One that is broken, or `noauto`, must not keep the updates away: only an order.
                self.assertFalse([path for path in paths if path.startswith(("/boot", "/home"))])
                self.assertLessEqual({"boot.mount", "boot-efi.mount"}, words(f"{name}.service", "After"))
        for name in ("auto-update", "boot-update"):     # these run migrations, which write into the home folders
            self.assertIn("home.mount", words(f"{name}.service", "After"))
        # Its conditions look at files there, and it has no order after local-fs.target.
        self.assertIn("/var/lib/caramos-ota", words("boot-update.service", "RequiresMountsFor"))

    def test_they_wait_for_what_they_need_when_they_start(self) -> None:
        for name in ("check", "auto-update", "system-update"):
            with self.subTest(name):
                self.assertEqual(["-/usr/bin/systemctl start network-online.target"],
                                 values(f"{name}.service", "ExecStartPre"))
                self.assertEqual([], values(f"{name}.service", "Wants"))
        # The 90 seconds of systemd would end the wait as a failure; the other two have hours.
        self.assertEqual(["5min"], values("auto-update.service", "TimeoutStartSec"))
        # Not the network's connection: a start without a network would stand there for a minute.
        self.assertEqual(["-/usr/bin/systemctl start sysinit.target basic.target dbus.service NetworkManager.service"],
                         values("boot-update.service", "ExecStartPre"))


if __name__ == "__main__":
    unittest.main()
