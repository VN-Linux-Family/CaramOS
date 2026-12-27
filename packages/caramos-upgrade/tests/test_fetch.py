"""fetch.py: the download with the real apt, from the small servers. The network goes, the power goes, files are damaged; the
computer outside the folder of the view stays as it was, and nothing comes twice."""

from __future__ import annotations

import fcntl
import os
import shutil
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import cuts as killing
from caramos17 import MINT, UBUNTU, Caramos17

from caramos_upgrade import cuts, fetch
from caramos_upgrade.view import UpgradeView

# Before the tests make them short.
WAITS = fetch.WAITS


class FetchCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-fetch-")))
        self.machine = Caramos17(self.tmp)
        self.enterContext(mock.patch.object(fetch.convert_checks, "metered", return_value=False))
        self.enterContext(mock.patch.object(fetch, "WAITS", (0.01, 0.01)))
        self.view, self.names, self.files = self.planned()
        self.before = self.snapshot()
        self.machine.requests()
        self.said: list[tuple[int, int]] = []
        self.more: list[dict] = []

    def planned(self) -> tuple[UpgradeView, list[str], dict]:
        view = self.machine.view()
        view.point_at_target()
        view.update()
        names, _ = view.wanted("cinnamon")
        return view, names, view.files(names)

    def snapshot(self) -> dict:
        found = self.machine.snapshot("var/cache")
        return {name: entry for name, entry in found.items() if not name.startswith("var/cache/caramos-upgrade")}

    def fetch(self, *, metered: bool = False, say: Callable[[int, int], None] | None = None) -> fetch.End:
        end = fetch.run(self.view, self.names, self.files, metered=metered,
                        say=say or (lambda *how, **more: self.said.append(how) or self.more.append(more)))
        self.assertIn(end.code, ("", *fetch.ENDS))
        self.assertEqual(self.snapshot(), self.before, "the computer itself")
        return end

    def came(self) -> list[str]:
        """The package files that were asked for since the last call."""
        return sorted(uri.rpartition("/")[2] for uri in self.machine.requests() if uri.endswith(".deb"))

    def there(self) -> set[str]:
        return {path.name for path in self.view.archives.glob("*.deb")}


class FetchTests(FetchCase):
    def test_everything_comes_once(self) -> None:
        self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual({(file.kind, len(file.digest)) for file in self.files.values()}, {("sha256", 64)})
        self.assertEqual(self.came(), sorted(self.files))
        self.assertEqual(self.there(), set(self.files))
        whole = sum(file.size for file in self.files.values())
        self.assertEqual(self.said[-1], (whole, whole))
        self.assertEqual([done for done, _ in self.said], sorted(done for done, _ in self.said))
        self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(self.came(), [])

    def test_a_source_on_a_disk_of_this_computer(self) -> None:
        """It can be away at the start without a session, and so its packages come into the cache too."""
        self.machine.on_a_disk("tool")
        self.view, self.names, self.files = self.planned()
        self.before = self.snapshot()
        self.assertIn("tool", self.view.plan(self.names).upgrades)
        self.assertEqual(self.fetch(), fetch.End())
        self.assertIn("tool_2_all.deb", self.there())

    def test_another_program_may_install_meanwhile(self) -> None:
        """Half an hour of download: nobody else's apt has to wait for it, and it waits for nobody's."""
        with (self.machine.root / "var/lib/dpkg/lock-frontend").open("r+") as frontend, \
                (self.machine.root / "var/lib/dpkg/lock").open("r+") as lock:
            fcntl.lockf(frontend, fcntl.LOCK_EX)
            fcntl.lockf(lock, fcntl.LOCK_EX)
            self.assertEqual(self.fetch(), fetch.End())

    def test_the_plan_is_the_same_afterwards(self) -> None:
        """The marks of apt too: nothing that came by itself counts as wanted by the person."""
        plan = self.view.plan(self.names)
        self.assertGreater(plan.download_bytes, 0)
        self.fetch()
        again = self.view.plan(self.names)
        self.assertEqual((again.upgrades, again.installs, again.download_bytes), (plan.upgrades, plan.installs, 0))
        self.assertEqual(self.view.files(self.names), self.files)
        self.assertEqual(self.snapshot(), self.before)

    def test_the_network_goes_and_comes_back(self) -> None:
        away, server = self.tmp / "away", self.machine.net / MINT.partition("://")[2]
        server.rename(away)
        waited = []

        def wait(*_: object) -> None:
            waited.append(self.there())
            away.rename(server)

        with mock.patch.object(fetch, "_wait", wait):
            self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(len(waited), 1)
        self.assertTrue(waited[0] and waited[0] < set(self.files), "a part of the files had come")
        came = [name for name in self.came() if name in waited[0]]
        self.assertEqual(sorted(waited[0]), came, "each of them once")

    def test_the_network_stays_away(self) -> None:
        server = self.machine.net / MINT.partition("://")[2]
        server.rename(self.tmp / "away")
        self.assertEqual(self.fetch(), fetch.End("fetch-offline"))
        kept = self.there()
        self.assertTrue(kept)
        (self.tmp / "away").rename(server)
        self.came()
        self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(set(self.came()), set(self.files) - kept)

    def test_an_apt_that_stands_still_makes_way_for_another(self) -> None:
        """The network was gone for a while and is back, and the apt that runs does not notice: no byte came for nine minutes. One that
        brings something, however little, goes on."""
        bring, clock, tries = UpgradeView.bring, [0.0], []

        def still(view: UpgradeView, names: list[str], total: int, progress: Callable[[int, int], None]) -> None:
            tries.append(names)
            if len(tries) > 1:
                return bring(view, names, total, progress)
            for done in range(1, 6):
                clock[0] += fetch.STILL - 1
                progress(done, total)
            while clock[0] < 100 * fetch.STILL:
                clock[0] += 1
                progress(5, total)
            raise AssertionError("it was waited for")

        with (mock.patch.object(UpgradeView, "bring", still),
              mock.patch.object(fetch.time, "monotonic", lambda: clock[0]), mock.patch.object(fetch, "_wait") as wait):
            self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(len(tries), 2)
        self.assertLessEqual(clock[0], 6 * fetch.STILL)
        wait.assert_called_once()

    def test_nothing_comes_and_the_person_hears_of_it(self) -> None:
        """The cable was out, and the window said "0 KB/s" for nine and a half minutes. After a minute it is told, during the tries
        and between them, and no more as soon as a byte has come."""
        bring, clock, tries = UpgradeView.bring, [0.0], []

        def still(view: UpgradeView, names: list[str], total: int, progress: Callable[[int, int], None]) -> None:
            tries.append(names)
            if len(tries) > 3:
                return bring(view, names, total, progress)
            for second in range(80):
                clock[0] += 1
                progress(1 if len(tries) == 1 and second > 0 else 0, total)
            raise fetch.ViewError("E: Failed to fetch http://a.example.org/x.deb Connection timed out")

        def wait(seconds: float, tick: Callable[[], None]) -> None:
            clock[0] += 5
            tick()

        times: list[tuple[float, dict]] = []
        with (mock.patch.object(UpgradeView, "bring", still), mock.patch.object(fetch.time, "monotonic", lambda: clock[0]),
              mock.patch.object(fetch, "_wait", wait), mock.patch.object(fetch, "WAITS", (5,) * 5)):
            self.assertEqual(self.fetch(say=lambda *_, **more: times.append((clock[0], more))), fetch.End())
        quiet = [more for now, more in times if now < 2 + fetch.SILENT]
        self.assertTrue(quiet and not any(quiet))
        while_away = [more for now, more in times if 2 + fetch.SILENT <= now < clock[0]]
        self.assertTrue(while_away)
        self.assertEqual({more.get("still") for more in while_away}, {True})
        self.assertEqual(times[-1][1], {}, "it comes again")

    def test_it_waits_long_enough_for_the_network(self) -> None:
        """The person was told that it goes on by itself: not only for the first four minutes."""
        self.assertGreaterEqual(sum(WAITS), 3600)
        self.assertLessEqual(max(WAITS), 60)

    def test_a_damaged_file_comes_again(self) -> None:
        """After a power cut a file can have its size and nothing in it. apt would take it."""
        self.fetch()
        self.came()
        zeros, short = sorted(self.files)[:2]
        (self.view.archives / zeros).write_bytes(bytes(self.files[zeros].size))
        (self.view.archives / short).write_bytes(b"x")
        self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(self.came(), [zeros, short])
        self.assertEqual(self.view.not_here(self.files), [])

    def test_damaged_each_time(self) -> None:
        """Such as by a disk that is at its end."""
        name = sorted(self.files)[0]
        bring = UpgradeView.bring

        def spoiled(view: UpgradeView, *how: object) -> None:
            bring(view, *how)
            (view.archives / name).write_bytes(bytes(self.files[name].size))

        with mock.patch.object(UpgradeView, "bring", spoiled):
            self.assertEqual(self.fetch(), fetch.End("fetch-damaged", name))

    def test_a_file_that_is_not_what_the_list_says(self) -> None:
        """A server that somebody has broken into, or that is just being renewed: apt refuses it."""
        name = next(name for name in self.files if name.startswith("cinnamon_"))
        pool = self.machine.new[MINT].folder / "pool" / name
        pool.write_bytes(bytes(pool.stat().st_size))
        self.assertEqual(self.fetch().code, "fetch-renewed")
        self.assertNotIn(name, self.there())

    def test_a_file_that_is_gone(self) -> None:
        name = next(name for name in self.files if name.startswith("linux-generic-hwe-26.04-edge_"))
        (self.machine.new[UBUNTU].folder / "pool" / name).unlink()
        self.assertEqual(self.fetch().code, "fetch-renewed")
        self.assertEqual(self.there(), set(self.files) - {name})

    def test_old_versions_go(self) -> None:
        self.fetch()
        old = next(name for name in self.files if name.startswith("cinnamon_"))
        self.machine.new[MINT].add("cinnamon", "28")
        self.machine.publish()
        (self.view.archives / "partial/gone_1_all.deb").write_bytes(b"x")
        self.came()
        self.view, self.names, self.files = self.planned()
        self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(self.came(), ["cinnamon_28_all.deb"])
        self.assertNotIn(old, self.there())
        self.assertEqual(list((self.view.archives / "partial").iterdir()), [])

    def test_metered(self) -> None:
        with mock.patch.object(fetch.convert_checks, "metered", return_value=True):
            self.assertEqual(self.fetch(), fetch.End("fetch-metered"))
            self.assertEqual(self.came(), [])
            self.assertEqual(self.fetch(metered=True), fetch.End())
            self.assertEqual(self.fetch(), fetch.End(), "nothing is to come any more")

    def test_the_disk_gets_full(self) -> None:
        with mock.patch.object(shutil, "disk_usage", return_value=mock.Mock(free=fetch.LEAST_FREE - 1)):
            self.assertEqual(self.fetch(), fetch.End("fetch-room"))
        with mock.patch.object(UpgradeView, "bring", side_effect=fetch.ViewError("E: write (28: No space left on device)")):
            self.assertEqual(self.fetch(), fetch.End("fetch-room"))

    def test_anything_else(self) -> None:
        with mock.patch.object(UpgradeView, "bring", side_effect=fetch.ViewError("E: strange")):
            self.assertEqual(self.fetch(), fetch.End("fetch-failed", "E: strange"))

    def test_the_person_stops(self) -> None:
        def stop(*_: object) -> None:
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.fetch(say=stop)
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(self.fetch(), fetch.End())


class CutTests(FetchCase):
    """The power goes. The computer is as it was, and the next try needs only the rest."""

    def test_at_every_point(self) -> None:
        for point in ("fetch-tidy", "fetch", "fetch-sync"):
            with self.subTest(point=point):
                self.assertIn(point, cuts.POINTS)
                self.assertTrue(killing.killed(point, self.fetch))
                self.assertEqual(self.snapshot(), self.before)
        self.came()
        self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(self.came(), [], "all had come before the last cut")

    def test_in_the_middle_of_it(self) -> None:
        def cut_at(number: int) -> Callable[[int, int], None]:
            left = [number]

            def say(*_: object) -> None:
                left[0] -= 1
                if not left[0]:
                    os.kill(os.getpid(), 9)
            return say

        for number in (1, 2):
            with self.subTest(number=number):
                self.assertTrue(killing.killed("", lambda number=number: self.fetch(say=cut_at(number))))
                self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(self.fetch(), fetch.End())
        self.assertEqual(self.view.not_here(self.files), [])


if __name__ == "__main__":
    unittest.main()
