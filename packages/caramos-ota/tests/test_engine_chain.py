"""The whole daily check, end to end (tests/engine_world.py): caramos-ota's own update, the packages of the CaramOS PPA
and the rollout gate between them, against a made-up apt and a made-up CaramOS site (tests/fake_landing.py).

Each part has its own tests; these show that the parts fit. The cases TC-ROL-* and TC-OTA-* are those of
docs/caramos-1.7-packages/qa.md, which also run on virtual machines before a release."""

from __future__ import annotations

import builtins
import contextlib
import io
import os
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import fake_landing
from caramos_ota import auto_update, rollout
from caramos_ota.constants import EXIT_APT, EXIT_OK
from computer_1x import on_noble as setUpModule  # noqa: F401
from engine_world import DESKTOP, ENGINE, LIBRARY, Installed, Offer, World, deb

R1, R2, R3, R4 = "1.7.0.1", "1.7.0.2", "1.7.0.3", "1.7.0.4"
FCITX = {R1: "5.1.7-1build3+caramos1", R2: "5.1.7-1build3+caramos2", R3: "5.1.7-1build3+caramos3",
         R4: "5.1.7-1build3+caramos4"}
RESTART = ("restart", "--check", "--skip-self-update")


class WorldTests(unittest.TestCase):
    """The made-up computer itself, before anything is concluded from it."""

    def test_nothing_leaves_this_computer(self) -> None:
        # 192.0.2.1 is an address for documentation, which nobody has: should the made-up computer ever let it
        # through, nobody is asked either.
        with World() as world:
            with socket.socket() as sock:
                self.assertRaises(PermissionError, sock.connect, ("192.0.2.1", 443))
                self.assertRaises(PermissionError, sock.connect_ex, ("192.0.2.1", 443))
            with socket.socket(socket.AF_UNIX) as sock:
                self.assertRaises(PermissionError, sock.connect, "/run/dbus/system_bus_socket")
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                self.assertRaises(PermissionError, sock.sendto, b"", ("192.0.2.1", 53))
                self.assertRaises(PermissionError, sock.sendmsg, [b""], [], 0, ("192.0.2.1", 53))
            self.assertRaises(PermissionError, socket.getaddrinfo, "caramos.example", 443)
            self.assertRaises(PermissionError, socket.gethostbyaddr, "192.0.2.1")
            self.assertRaises(PermissionError, subprocess.run, ["true"])
            self.assertRaises(PermissionError, os.system, "true")
            self.assertRaises(PermissionError, os.posix_spawn, "/bin/true", ["true"], {})
            direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            self.assertRaises(OSError, direct.open, "http://192.0.2.1/api/active", timeout=1)
            self.assertEqual(11, len(world.leaks))
            self.assertRaisesRegex(AssertionError, "wanted to leave this computer", world.check)
            self.assertEqual(EXIT_OK, world.check())
            self.assertEqual(1, len(world.landing.reports))
            self.assertRaisesRegex(AssertionError, "one made-up computer", World().__enter__)
            # caramos-ota goes on when it cannot ask. The test does not: whoever moves an address must hear of it.
            for name, release in (("CARAMOS_OTA_STATS_URL", R2), (rollout.URL_ENV, R3)):
                with self.subTest(name), mock.patch.dict(os.environ, {name: "http://192.0.2.1/"}):
                    world.release(release)
                    world.days(1)
                    self.assertRaisesRegex(AssertionError, "wanted to leave this computer", world.check)

    def test_the_made_up_apt_refuses(self) -> None:
        """What the real one refuses (each seen on Ubuntu 24.04, also with -s), and what caramos-ota must never ask it:
        something with an unknown flag, or a question to whoever sits there."""

        install = ["apt-get", "install", "--yes"]
        with World(packages={"fcitx5": FCITX[R1]}, installed=("fcitx5",)) as world:
            for wrong in ([*install, "--no-removes", "--", "fcitx5"], ["apt-get", "install", "--", "fcitx5"]):
                self.assertRaises(NotImplementedError, world.apt.run, wrong)
            self.assertRaisesRegex(AssertionError, "the made-up apt could not answer", world.check)
            world.publish("fcitx5", FCITX[R2])
            world.apt.read_repositories()
            has, theirs = Installed(FCITX[R1]), Installed("1.0", (f"fcitx5 (= {FCITX[R1]})",))
            for packages, flags, words in (
                    ({"fcitx5": has, "theirs": theirs}, ["--no-remove"], "remove is disabled"),
                    ({"fcitx5": has, "theirs": theirs._replace(state="hi")}, [], "Unmet dependencies"),
                    ({"fcitx5": has._replace(state="hi")}, [], "Held packages were changed"),
                    ({"fcitx5": Installed(FCITX[R3])}, [], "were downgraded")):
                for simulated in ([], ["-s"]):
                    with self.subTest(words, simulated=simulated):
                        world.apt.dpkg = dict(packages)
                        refused = world.apt.run([*install, *flags, *simulated, "--", f"fcitx5={FCITX[R2]}"],
                                                capture=True, allow_fail=True)
                        self.assertEqual(100, refused.returncode)
                        self.assertIn(words, refused.stderr)
                        self.assertEqual(packages, world.apt.dpkg)
            world.apt.dpkg = {"fcitx5": has, "theirs": theirs}
            world.apt.run([*install, "--", "fcitx5"])
            self.assertEqual({"fcitx5": Installed(FCITX[R2])}, world.apt.dpkg)

    def test_the_world_hides_the_host(self) -> None:
        """The same check on a computer that has none of the files: the result is the same, and nothing was looked
        for outside the made-up computer."""

        def results() -> list:
            with World(packages={"fcitx5": FCITX[R1]}, installed=("fcitx5", *DESKTOP)) as world:
                world.release(R2, {"fcitx5": FCITX[R2]})
                world.landing.rows[R2] = 5
                found = []
                for percent in (5, 100):
                    world.landing.rows[R2] = percent
                    with hidden_host(world.root) if hide else contextlib.nullcontext([]) as looked:
                        found.append((world.check(), world.did, world.asked, rollout.waiting(),
                                      {name: have.version for name, have in world.apt.dpkg.items()}))
                    self.assertEqual([], looked)
                    world.days(1)
                return found

        hide = False
        first = results()
        hide = True
        self.assertEqual(first, results())
        self.assertEqual(deb(R2), first[1][-1][ENGINE])


class Chain(unittest.TestCase):
    def computer(self, release: str = R1, packages: dict[str, str] | None = None, *, bucket: int | None = 50,
                 installed: tuple[str, ...] = ("fcitx5",)) -> World:
        """A computer that has a release and fcitx5 of it, and no captdriver."""

        return World(release, packages or packages_of(release), bucket=bucket, installed=installed)

    def check(self, world: World, engine: str, fcitx: str | None = None, *, waits: tuple[str, str] | None = None,
              asked: tuple[str, ...] = ()) -> None:
        """One check, and what is there after it: the releases of caramos-ota and of fcitx5 (the same one, when only one
        is given), what caramos-ota waits for, and the releases the site was asked about. A check that waits is as good
        as any: it ends with 0, and at its end, not where caramos-ota's own update waits."""

        self.assertEqual(EXIT_OK, world.check(), world.log)
        self.assertEqual(1, len(world.lines("Finished caramos-ota action=check")), world.log)
        self.assertEqual((deb(engine), FCITX[fcitx or engine]), (world.version(ENGINE), world.version("fcitx5")),
                         world.log)
        self.assertEqual(waits, rollout.waiting(), world.log)
        self.assertEqual(list(asked), world.asked, world.log)


def packages_of(release: str) -> dict[str, str]:
    """Two packages that a release lists: one is on the computers here, a printer's driver is on none."""

    return {"fcitx5": FCITX[release], "printer-driver-captdriver": f"0.2.{release[-1]}-0caramos1"}


def updated(release: str, *packages: str) -> list[tuple]:
    """What a check does that takes a release: caramos-ota, then, in the new one, these packages in one install."""

    return [("update",), ("install", {ENGINE: deb(release)}), RESTART, ("update",),
            ("install", {name: FCITX[release] if name == "fcitx5" else deb(release) for name in packages})]


class RolloutTests(Chain):
    def test_five_percent_holds_everything_then_hundred_takes_it(self) -> None:
        """TC-ROL-09, TC-OTA-10."""

        with self.computer() as world:
            world.apt.dpkg["fcitx5"] = world.apt.dpkg["fcitx5"]._replace(auto=True)
            world.release(R2, packages_of(R2))
            world.publish("fcitx5", FCITX[R2], ("libnew1 (>= 2)",))
            world.apt.ubuntu["libnew1"] = Offer("2.0")
            world.landing.rows[R2] = 5
            self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
            self.assertEqual([("update",)], world.did)
            self.assertEqual("", world.offered, "its changes come with caramos-ota, not before")
            self.assertIn("is not installed yet. This version is being sent out to computers in stages.", world.output)

            world.landing.rows[R2] = 100
            world.days(1)
            self.check(world, R2, asked=(R2, R2))
            self.assertEqual([*updated(R2)[:-1], ("install", {"fcitx5": FCITX[R2], "libnew1": "2.0"})], world.did)
            self.assertNotIn("printer-driver-captdriver", world.apt.dpkg)
            self.assertEqual({"fcitx5", "libnew1"}, {name for name, have in world.apt.dpkg.items() if have.auto})
            self.assertEqual(R2, world.offered)

            world.days(1)
            self.check(world, R2)
            self.assertEqual([("update",)], world.did)

    def test_what_this_release_brings_does_not_wait_for_the_next(self) -> None:
        """caramos-ota waits, and its check goes on: what the installed release lists goes in when the PPA still has
        that version. Its own percentage counts for that, not the one of the release on the PPA."""

        with self.computer() as world:
            world.apt.dpkg["fcitx5"] = world.apt.dpkg["fcitx5"]._replace(version="5.1.7-1build3")
            world.release(R2, packages_of(R2) | {"fcitx5": FCITX[R1]})
            world.landing.rows[R2] = 5
            self.check(world, R1, waits=(R2, "rollout"), asked=(R2, R1))
            self.assertEqual([("update",), ("install", {"fcitx5": FCITX[R1]})], world.did)

    def test_raising_five_to_twenty_five(self) -> None:
        """TC-ROL-04."""

        for bucket, at_five, at_twenty_five in ((3, R2, R2), (10, R1, R2), (50, R1, R1)):
            with self.subTest(bucket=bucket), self.computer(bucket=bucket) as world:
                world.release(R2, packages_of(R2))
                for percent, has in ((5, at_five), (25, at_twenty_five)):
                    before = world.version(ENGINE)
                    world.landing.rows[R2] = percent
                    self.check(world, has, waits=None if has == R2 else (R2, "rollout"),
                               asked=() if before == deb(R2) else (R2, R2) if has == R2 else (R2,))
                    world.days(1)

    def test_a_stop_holds_and_the_next_release_goes(self) -> None:
        """TC-ROL-07: a release at 0% goes to nobody any more, also when the site is gone for weeks after the computer
        heard of it."""

        with self.computer() as world:
            world.release(R2, packages_of(R2))
            for percent in (5, 0):
                world.landing.rows[R2] = percent
                self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
                world.days(1)
            world.site_answers = False
            for _five_days in range(12):
                self.check(world, R1, waits=(R2, "rollout"))
                self.assertEqual(["Rollout 1.7.0.2: waits (rollout): no usable answer, and by the last one the release "
                                  "is stopped (0%)"], world.lines("Rollout 1.7.0.2: waits"))
                world.days(5)
            world.site_answers = True
            world.release(R3, packages_of(R3))
            world.landing.rows[R3] = 25
            self.check(world, R1, waits=(R3, "rollout"), asked=(R3,))
            world.landing.rows[R3] = 100
            world.days(1)
            self.check(world, R3, asked=(R3, R3))

    def test_a_stop_changes_nothing_where_the_release_is(self) -> None:
        """TC-ROL-07: a computer that has the stopped release keeps it, and takes the next one in its turn."""

        with self.computer(bucket=3) as world:
            world.release(R2, packages_of(R2))
            world.landing.rows[R2] = 5
            self.check(world, R2, asked=(R2, R2))
            world.landing.rows[R2] = 0
            world.days(1)
            self.check(world, R2)
            world.release(R3, packages_of(R3))
            world.landing.rows[R3] = 5
            world.days(1)
            self.check(world, R3, asked=(R3, R3))

    def test_a_broken_state_file_updates_the_engine_only(self) -> None:
        """TC-ROL-11: the gate cannot read what it remembers. The next caramos-ota may bring the fix, so it goes in;
        the packages are not needed for that."""

        with self.subTest("a stop (TC-ROL-07)"), self.computer() as world:
            world.release(R2, packages_of(R2))
            world.landing.rows[R2] = 0
            rollout.STATE_FILE.write_text("{ garbage", encoding="utf-8")
            self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
        with self.computer() as world:
            world.release(R2, packages_of(R2))
            world.landing.rows[R2] = 5
            rollout.STATE_FILE.write_text("{ garbage", encoding="utf-8")
            self.check(world, R2, R1, asked=(R2, R2))
            self.assertEqual(["Rollout 1.7.0.2: goes: looking up its turn failed on this computer (rollout.json is "
                              "damaged), and caramos-ota's own update may bring the fix"],
                             world.lines("Rollout 1.7.0.2: goes"))
            self.assertEqual(1, len(world.lines("CaramOS packages wait: rollout ")))
            world.landing.rows[R2] = 51
            world.days(1)
            self.check(world, R2, asked=(R2,))

    def test_hundred_ignores_a_broken_bucket(self) -> None:
        """TC-ROL-12: no machine-id and no network card, so the computer has no group. 99% shows that it is broken."""

        for percent, fcitx in ((99, R1), (100, R2)):
            with self.subTest(percent=percent), self.computer(bucket=None) as world:
                world.release(R2, packages_of(R2))
                world.landing.rows[R2] = percent
                self.check(world, R2, fcitx, asked=(R2, R2))
                self.assertEqual(2 if percent == 100 else 0, len(world.lines("this computer's group is not looked at")))

    def test_a_dependency_does_not_pull_the_engine(self) -> None:
        """TC-ROL-13: caramos-settings-common of a release needs its caramos-ota. One percentage for both."""

        pair = DESKTOP[:2]
        for bucket in (10, 50):
            with self.subTest(bucket=bucket), self.computer(bucket=bucket, installed=("fcitx5", *pair)) as world:
                world.release(R2, packages_of(R2))
                for percent in (5, 25):
                    goes = bucket < percent
                    world.landing.rows[R2] = percent
                    self.check(world, R2 if goes else R1, waits=None if goes else (R2, "rollout"),
                               asked=(R2, R2) if goes else (R2,))
                    self.assertEqual({deb(R2 if goes else R1)}, world.versions(*pair))
                    self.assertEqual(updated(R2, "fcitx5", *pair) if goes else [("update",)], world.did)
                    world.days(1)

    def test_a_package_without_a_release_waits_for_one(self) -> None:
        """TC-ROL-15: a new caramos-business alone on the PPA is not taken; a hotfix that lists it brings it along."""

        business = "caramos-business"
        with self.computer(packages={**packages_of(R1), business: "0.5.0"}, installed=("fcitx5", business)) as world:
            world.publish(business, "0.5.1")
            self.check(world, R1)
            self.assertEqual("0.5.0", world.version(business))
            self.assertEqual([("update",)], world.did)
            self.assertEqual(["caramos-business 0.5.1 is on the PPA, but this caramos-ota does not list it: not updated "
                              "(0.5.0)"], world.lines("is on the PPA"))
            world.release(R2, {**packages_of(R2), business: "0.5.1"})
            world.days(1)
            self.check(world, R2, asked=(R2, R2))
            self.assertEqual("0.5.1", world.version(business))

    def test_what_someone_decided_stays(self) -> None:
        """A held package is not updated, and neither is one whose update would remove a package that the release does
        not name for that. The others go in."""

        driver, theirs = "printer-driver-captdriver", Installed("1.0", (f"fcitx5 (= {FCITX[R1]})",))
        for state, others, refused in (("hi", {}, 0), ("ii", {"theirs": theirs}, 1)):
            with self.subTest(state), self.computer(installed=("fcitx5", driver)) as world:
                world.apt.dpkg |= {"fcitx5": world.apt.dpkg["fcitx5"]._replace(state=state)} | others
                world.release(R2, packages_of(R2))
                self.check(world, R2, R1, asked=(R2, R2))
                self.assertEqual(packages_of(R2)[driver], world.version(driver))
                self.assertEqual({"theirs": theirs} if others else {},
                                 {name: have for name, have in world.apt.dpkg.items() if name == "theirs"})
                self.assertEqual(refused, len(world.lines("CaramOS package not updated: fcitx5")))
        with self.subTest("caramos-ota"), self.computer() as world:
            world.apt.dpkg[ENGINE] = world.apt.dpkg[ENGINE]._replace(state="hi")
            world.release(R2, packages_of(R2))
            self.check(world, R1, waits=(R2, auto_update.HELD), asked=(R2,))
            self.assertEqual({deb(R1)}, world.versions(ENGINE))
            self.assertEqual(1, len(world.lines("caramos-ota is on hold")))

    def test_no_row_is_hundred(self) -> None:
        """TC-ROL-17: a hotfix that nobody made a row for."""

        with self.computer(bucket=90) as world:
            world.release(R2, packages_of(R2))
            self.check(world, R2, asked=(R2, R2))
            self.assertEqual(["Rollout 1.7.0.2: 100%"] * 2, world.lines("Rollout 1.7.0.2: 1"))
            self.assertNotIn("rollout-unreachable", world.log)

    def test_the_day_its_turn_comes(self) -> None:
        """The daily count is sent before the gate is asked: the report of a day says what held the day before."""

        with self.computer(bucket=10) as world:
            world.release(R2, packages_of(R2))
            for percent, has, asked, wait in ((5, R1, (R2,), None), (25, R2, (R2, R2), "rollout"), (25, R2, (), None)):
                world.landing.rows[R2] = percent
                self.check(world, has, waits=None if has == R2 else (R2, "rollout"), asked=asked)
                self.assertEqual(wait, world.landing.reports[-1].get("wait"))
                world.days(1)
            self.assertEqual(3, len(world.landing.reports))

    def test_not_connected_is_as_before(self) -> None:
        """Without an address (rollout.URL) nobody is asked, and everything goes in."""

        with self.computer(bucket=90) as world:
            world.not_connected()
            world.release(R2, packages_of(R2))
            world.landing.rows[R2] = 0
            self.check(world, R2)
            self.assertFalse(rollout.STATE_FILE.exists())


class WithoutAnAnswerTests(Chain):
    """The site cannot be reached, or what it says cannot be used."""

    def test_the_landing_disappears(self) -> None:
        """TC-ROL-14, cases 1 (it answered before) and 2 (it never did)."""

        for heard, reason in ((True, "rollout"), (False, "rollout-unreachable")):
            with self.subTest(heard=heard), self.computer() as world:
                world.release(R2, packages_of(R2))
                world.landing.rows[R2] = 5
                if heard:
                    self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
                    world.days(1)
                world.site_answers = False
                for wait in (7, 6, 1):
                    self.check(world, R1, waits=(R2, reason))
                    self.assertEqual(1, len(world.lines(f"Rollout 1.7.0.2: waits ({reason})")))
                    self.assertEqual([("update",)], world.did)
                    world.days(wait)
                self.check(world, R2)
                self.assertEqual(updated(R2, "fcitx5"), world.did)

    def test_a_network_that_blocks_only_the_landing(self) -> None:
        """TC-ROL-14, case 4: a company's network lets the PPA through and not the CaramOS site, and a release comes
        every three days. The 14 days are not counted from each one again, or the computer would never update; they
        start again with the first release after an update."""

        with self.computer(installed=("fcitx5", *DESKTOP)) as world:
            world.site_answers = False
            taken = []
            for day in range(61):
                if day % 3 == 0:
                    newest = f"1.7.0.{2 + day // 3}"
                    world.release(newest, packages_of(R1))
                before = world.version(ENGINE)
                self.assertEqual(EXIT_OK, world.check())
                if world.version(ENGINE) != before:
                    taken.append(day)
                    self.assertEqual({deb(newest)}, world.versions(ENGINE, *DESKTOP), "in the same check")
                    self.assertIsNone(rollout.waiting())
                elif before != deb(newest):
                    self.assertEqual((newest, "rollout-unreachable"), rollout.waiting())
                    self.assertEqual({before}, world.versions(*DESKTOP))
                world.days(1)
            self.assertEqual([14, 29, 44, 59], taken)

    def test_broken_answers(self) -> None:
        """TC-ROL-16: an answer that cannot be used never lets a computer go, and never takes back what it heard."""

        for reason in ("rollout-unreachable", "rollout"):
            with self.computer() as world:
                world.release(R2, packages_of(R2))
                world.landing.rows[R2] = 5
                if reason == "rollout":
                    self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
                for mode in fake_landing.MODES[1:]:
                    world.landing.mode = mode
                    # What never answers is waited for less long here; a busy computer that is late with the others
                    # must not look the same.
                    seconds = (0.3, 1) if mode in ("slow", "silent") else (10, 20)
                    with self.subTest(mode, reason=reason), \
                            mock.patch.multiple(rollout, TIMEOUT_SECONDS=seconds[0], TOTAL_SECONDS=seconds[1]):
                        self.check(world, R1, waits=(R2, reason), asked=(R2,))
                        self.assertEqual(1, len(world.lines("Rollout 1.7.0.2: no usable answer (")))
                world.landing.mode = "ok"
                world.landing.rows[R2] = 51
                self.check(world, R2, asked=(R2, R2))

    def test_a_lab_after_the_holidays(self) -> None:
        """TC-ROL-14, case 3: the computers of a lab heard 5%, were off for 20 days, and the release was stopped
        meanwhile. The first request after that fails (the lab's network starts later than they do)."""

        for bucket in (10, 50, 90):
            with self.subTest(bucket=bucket), self.computer(bucket=bucket) as world:
                world.release(R2, packages_of(R2))
                world.landing.rows[R2] = 5
                self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
                world.days(20)
                world.landing.rows[R2] = 0
                world.site_answers = False
                self.check(world, R1, waits=(R2, "rollout"))
                world.days(1)
                world.site_answers = True
                self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
                self.assertEqual(1, len(world.lines("the release is stopped (0%)")))


class OtherVersionsTests(Chain):
    def test_the_first_check_that_brings_1_7(self) -> None:
        """caramos-ota 1.6 has no gate: its check takes the newest one from the PPA and starts it with
        --skip-self-update. From there on the packages follow the list of 1.7.0 and its percentage."""

        driver = "printer-driver-captdriver"
        for percent, fcitx in ((5, R1), (100, R2)):
            with self.subTest(percent=percent), \
                    self.computer("1.6.0", packages_of(R1), installed=("fcitx5", driver)) as world:
                world.release("1.7.0", packages_of(R1) | {"fcitx5": FCITX[R2]})
                world.publish(driver, "0.3-0caramos1")
                world.landing.rows["1.7.0"] = percent
                world.apt.update([])
                world.apt.run(["apt-get", "install", "--yes", "--", ENGINE])        # what 1.6 does
                self.assertEqual(EXIT_OK, world.check("--skip-self-update"))
                self.assertEqual((deb("1.7.0"), FCITX[fcitx]), (world.version(ENGINE), world.version("fcitx5")))
                self.assertEqual(packages_of(R1)[driver], world.version(driver), "the PPA's is not on the list")
                self.assertEqual(["1.7.0"], world.asked, "about the packages, not about caramos-ota")
                self.assertIsNone(rollout.waiting())
                self.assertEqual("1.7.0", world.offered)

    def test_off_for_three_months(self) -> None:
        """Two releases came and went meanwhile: straight to the newest, and only that one is asked about (once for
        caramos-ota, once for its packages)."""

        with self.computer() as world:
            for release, percent in ((R2, 100), (R3, 0), (R4, 51)):
                world.release(release, packages_of(release))
                world.landing.rows[release] = percent
                world.days(30)
            self.check(world, R4, asked=(R4, R4))
            self.assertEqual(updated(R4, "fcitx5"), world.did)


class BrokenPackagesTests(Chain):
    @contextlib.contextmanager
    def cut(self, **where: str) -> Iterator[World]:
        """A computer whose caramos-ota has just updated to R2, and whose power went while it updated caramos-desktop.
        R2 is at 5% since, and the computer's group is 50."""

        with self.computer(installed=("fcitx5", *DESKTOP)) as world:
            world.release(R2, packages_of(R1))
            world.cut_power(**where)
            self.assertIsNone(world.check())
            self.assertEqual(deb(R2), world.version(ENGINE))
            self.assertNotEqual({deb(R2)}, world.versions(*DESKTOP))
            world.landing.rows[R2] = 5
            world.days(1)
            yield world

    def test_a_power_cut_in_the_middle(self) -> None:
        """TC-OTA-12. The computer had begun with R2, so nobody is asked before it is whole again. What only the next
        release can repair goes in with it, before the computer's turn, but not against a stop."""

        repaired = ("install", mock.ANY)
        for where in ({"while_unpacking": DESKTOP[1]}, {"after": DESKTOP[1]}):
            with self.subTest("with the files", **where), self.cut(**where) as world:
                self.check(world, R2, R1)
                self.assertEqual({deb(R2)}, world.versions(*DESKTOP))
                self.assertEqual([("configure",), repaired, ("update",)], world.did, "before the network is asked")
            with self.subTest("without network", **where), self.cut(**where) as world:
                world.apt.ppa_answers = world.site_answers = False
                self.assertEqual(EXIT_APT, world.check())
                self.assertEqual({deb(R2)}, world.versions(*DESKTOP))
            with self.subTest("without the files", **where), self.cut(**where) as world:
                world.apt.files.clear()
                self.check(world, R2, R1)
                self.assertEqual({deb(R2)}, world.versions(*DESKTOP))
                self.assertEqual([("configure",), ("update",), repaired], world.did)
            with self.subTest("the next release, with the files", **where), self.cut(**where) as world:
                world.release(R3, packages_of(R1))
                world.landing.rows[R3] = 5
                self.check(world, R2, R1, waits=(R3, "rollout"), asked=(R3,))
                self.assertEqual({deb(R2)}, world.versions(*DESKTOP), "whole, so it waits for its turn as any other")
            for stopped in (False, True):
                with self.subTest("the next release, without the files", stopped=stopped, **where), \
                        self.cut(**where) as world:
                    world.apt.files.clear()
                    world.release(R3, packages_of(R1))
                    if stopped:
                        world.landing.rows[R3] = 0
                        self.check(world, R2, R1, waits=(R3, "rollout"), asked=(R3,))
                        self.assertEqual([("configure",), ("update",)], world.did)
                        self.assertEqual(["Rollout 1.7.0.3: waits (rollout): the release is stopped (0%)"],
                                         world.lines("Rollout 1.7.0.3: waits"))
                        self.assertTrue(world.lines("CaramOS packages are broken ("), world.log)
                        world.days(1)
                    world.landing.rows[R3] = 5
                    self.check(world, R3, R1, asked=(R3,))
                    self.assertEqual({deb(R3)}, world.versions(*DESKTOP))
                    self.assertEqual([("configure",), ("update",),
                                      ("install", {name: deb(R3) for name in (ENGINE, *DESKTOP)}), RESTART,
                                      ("update",)], world.did)

    def test_a_package_alone_cut_in_the_middle(self) -> None:
        """fcitx5 depends on nothing of the PPA here. apt says nothing is wrong, though half of its files are new."""

        with self.computer() as world:
            world.release(R2, packages_of(R2))
            world.cut_power(while_unpacking="fcitx5")
            self.assertIsNone(world.check())
            self.assertEqual("iHR", world.apt.dpkg["fcitx5"].state)
            world.landing.rows[R2] = 0
            world.days(1)
            self.check(world, R2)
            self.assertEqual([("configure",), ("install", {"fcitx5": FCITX[R2]}), ("update",)], world.did)

    def test_apt_refuses_everything(self) -> None:
        """A driver of someone else needs a version that is nowhere, so apt refuses every install. caramos-ota's next
        version goes in with dpkg alone, in its turn; the check goes on in it."""

        with self.computer() as world:
            world.apt.dpkg["nvidia-driver-470"] = Installed("470.256", ("nvidia-dkms-470 (= 470.256)",))
            world.apt.dpkg["nvidia-dkms-470"] = Installed("470.239")
            world.release(R2, packages_of(R2))
            world.landing.rows[R2] = 5
            self.check(world, R1, waits=(R2, "rollout"), asked=(R2,))
            self.assertEqual([("update",)], world.did)
            world.landing.rows[R2] = 100
            world.days(1)
            self.check(world, R2, R1, asked=(R2, R2))
            self.assertEqual([("update",), ("download", {ENGINE: deb(R2)}), ("dpkg alone", {ENGINE: deb(R2)}), RESTART,
                              ("update",)], world.did)
            self.assertEqual(R2, world.offered)
            self.assertEqual(1, len(world.lines("went in with dpkg alone")))


@contextlib.contextmanager
def hidden_host(root: Path) -> Iterator[list[str]]:
    """This computer has no file outside `root`, but Python's own and those of this package; what was looked for."""

    ours = (root, Path(tempfile.gettempdir()), LIBRARY, Path(__file__).parent, Path(os.devnull),
            *(Path(folder) for folder in {sys.prefix, sys.base_prefix} | set(sys.path) if folder not in ("", "/usr")),
            Path(os.__file__).parent)
    looked: list[str] = []

    def guarded(real, paths):
        def call(path, *args, **options):
            for one in (path, *args[:paths - 1]):
                if not isinstance(one, int):
                    where = Path(os.path.abspath(os.fsdecode(one)))
                    if not any(folder == where or folder in where.parents for folder in ours):
                        looked.append(str(where))
                        raise FileNotFoundError(2, "No such file or directory", str(where))
            return real(path, *args, **options)
        return call

    with contextlib.ExitStack() as stack:
        for module, name in ((builtins, "open"), (io, "open"), *((os, name) for name in (
                "stat", "lstat", "open", "listdir", "scandir", "access", "readlink", "mkdir", "unlink", "chmod",
                "rmdir", "rename", "replace"))):
            paths = 2 if name in ("rename", "replace") else 1
            stack.enter_context(mock.patch.object(module, name, guarded(getattr(module, name), paths)))
        yield looked


if __name__ == "__main__":
    unittest.main()
