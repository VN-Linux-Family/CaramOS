"""Who changes Cinnamon's files on which machine (caramos_ota_update.cinnamon_patches and .seed, design 4.4).

caramos-ota makes seven changes to files of Mint's cinnamon-common and nemo-data again after each update of them. On a
1.x machine that has not been handed over it keeps doing so. It makes none of them once caramos-settings-cinnamon
diverts any of those files, nor on a machine that runs on packages: there the user may have removed that package, and
Mint's files must stay as Mint made them.
"""

from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import tempfile
import unittest
from collections.abc import Iterable, Iterator
from pathlib import Path
from unittest import mock

from caramos_ota_update import cinnamon_patches, seed
from caramos_ota_update.cinnamon_patches import SETTINGS_CINNAMON, TARGETS
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.ledger import MIGRATION_LEDGER_FILE

LEDGER = "var/lib/caramos-ota/migrations.json"
DIVERSIONS = "var/lib/dpkg/diversions"
MARKER = "var/lib/caramos/handover-done"

CHANGES = (
    cinnamon_patches.TASKBAR_MIGRATION,
    cinnamon_patches.WALLPAPER_MIGRATION,
    cinnamon_patches.LUNAR_MIGRATION,
    cinnamon_patches.PASSWORD_MIGRATION,
    cinnamon_patches.TRAY_ORDER_MIGRATION,
    cinnamon_patches.NEMO_SPACES_MIGRATION,
    cinnamon_patches.TASKBAR_ROOM_MIGRATION,
)
NOW = "2026-12-22T10:00:00+07:00"
# A 1.x machine that ran the seven migrations, and a system built from packages (seed.seed_ledger).
RAN = {
    "schema": 1,
    "applied_migrations": [{"id": name, "applied_at": NOW, "source": "timestamp"} for name in CHANGES],
}
SEEDED = {
    "schema": 1,
    "applied_migrations": [{"id": name, "applied_at": NOW, "source": seed.SEED_SOURCE} for name in CHANGES],
    "seeded": {"at": NOW, "by": "caramos-settings-common", "version": "1.7.0"},
}

APP_GROUP = "/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js"
ALL_BUT_APP_GROUP = tuple(path for path in TARGETS if path != APP_GROUP)
# caramos-settings-cinnamon hides more files than the seven changes touch.
OTHER_FILE = "/usr/share/cinnamon-background-properties/linuxmint.xml"


def missing_cinnamon_files(gone: Path) -> list[tuple[object, dict[str, Path]]]:
    """Every path of Cinnamon that the six Cinnamon changes read, moved under `gone`, where none of them is."""

    names = {
        cinnamon_patches.TASKBAR_MIGRATION: ("APP_GROUP", "SYSTRAY_TARGET"),
        cinnamon_patches.WALLPAPER_MIGRATION: ("CINNAMON_BACKGROUNDS_MODULE",),
        cinnamon_patches.LUNAR_MIGRATION: ("CALENDAR_DIR",),
        cinnamon_patches.PASSWORD_MIGRATION: ("INPUT_METHOD_JS",),
        cinnamon_patches.TRAY_ORDER_MIGRATION: ("SYSTRAY_JS",),
        cinnamon_patches.TASKBAR_ROOM_MIGRATION: ("PANEL_JS",),
    }
    moved = []
    for migration, constants in names.items():
        module = cinnamon_patches._migration(migration)
        moved.append((module, {name: gone / str(getattr(module, name)).lstrip("/") for name in constants}))
    return moved


class MachineTestCase(unittest.TestCase):
    def machine(self, *, ledger: dict | str | None = None, diverted: Iterable[str] = (),
                by: str = SETTINGS_CINNAMON, marker: bool = False, cinnamon: bool = True) -> Path:
        """A root with this ledger (a str is written as it is), these paths diverted by `by`, the done marker, and
        Cinnamon's code folder unless cinnamon is False (an Xfce computer)."""

        tmp = tempfile.TemporaryDirectory(prefix="caramos-cinnamon-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        files = {DIVERSIONS: "/usr/share/other\n/usr/share/other.real\nother-package\n"
                 + "".join(f"{path}\n{path}.real\n{by}\n" for path in diverted)}
        if ledger is not None:
            files[LEDGER] = ledger if isinstance(ledger, str) else json.dumps(ledger)
        if marker:
            files[MARKER] = ""
        for name, content in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(content, encoding="utf-8")
        if cinnamon:
            (root / cinnamon_patches.CINNAMON_CODE).mkdir(parents=True)
        return root

    @contextlib.contextmanager
    def changes(self) -> Iterator[list[str]]:
        """The changes made inside, by migration: the function that makes each one only notes that it was called."""

        made: list[str] = []
        with contextlib.ExitStack() as stack:
            for name in CHANGES:
                owner, function = {
                    cinnamon_patches.TASKBAR_MIGRATION: (cinnamon_patches, "restore_taskbar"),
                    cinnamon_patches.WALLPAPER_MIGRATION: (cinnamon_patches, "restore_wallpaper_collection_name"),
                }.get(name) or (cinnamon_patches._migration(name), "restore")
                stack.enter_context(mock.patch.object(
                    owner, function, side_effect=lambda _context, name=name: made.append(name)))
            yield made

    def main(self, root: Path) -> tuple[list[str], str]:
        """What `python3 -IB -m caramos_ota_update.cinnamon_patches` changes on this machine, and what it prints."""

        with self.changes() as made, \
                mock.patch.object(cinnamon_patches.os, "geteuid", return_value=0), \
                mock.patch.object(cinnamon_patches, "init_log"), \
                mock.patch("caramos_ota_update.context.log_info"), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(0, cinnamon_patches.main(root))
        return made, output.getvalue()


class CinnamonChangesTests(MachineTestCase):
    def test_who_changes_cinnamon(self) -> None:
        machines = (
            # (machine, its ledger, diverted by caramos-settings-cinnamon, handover's done marker, changes)
            ("1.x, not handed over", RAN, (), False, 7),
            ("1.x, the package hides only another file", RAN, (OTHER_FILE,), False, 7),
            ("handover cut before its marker", RAN, TARGETS, False, 0),
            ("handed over", RAN, TARGETS, True, 0),
            ("handed over, one change now an applet of CaramOS's own", RAN, ALL_BUT_APP_GROUP, True, 0),
            ("handed over, the settings package removed", RAN, (), True, 0),
            ("built from packages", SEEDED, TARGETS, False, 0),
            ("built from packages, one change now an applet", SEEDED, ALL_BUT_APP_GROUP, False, 0),
            ("built from packages, the settings package removed", SEEDED, (), False, 0),
        )
        self.assertEqual(len(TARGETS) - 1, len(ALL_BUT_APP_GROUP))
        for name, ledger, diverted, marker, count in machines:
            with self.subTest(machine=name):
                made, output = self.main(self.machine(ledger=ledger, diverted=diverted, marker=marker))
                self.assertEqual(list(CHANGES) if count else [], made)
                self.assertEqual(count, len(made))
                self.assertEqual(0 if count else 1, len(output.splitlines()), output)

    def test_without_cinnamon_only_nemo_and_not_a_word(self) -> None:
        """An Xfce computer (M3 of the first Xfce trial of 1.7.0): no Cinnamon file is looked at, so nothing is said of
        them; Nemo's menu item still gets its space."""

        made, output = self.main(self.machine(ledger=RAN, cinnamon=False))
        self.assertEqual([cinnamon_patches.NEMO_SPACES_MIGRATION], made)
        self.assertEqual("", output)
        for name, ledger, diverted, marker in (("no ledger", None, (), False), ("handed over", RAN, (), True),
                                               ("built from packages", SEEDED, (), False)):
            with self.subTest(machine=name):
                machine = self.machine(ledger=ledger, diverted=diverted, marker=marker, cinnamon=False)
                self.assertEqual(([], ""), self.main(machine))
                self.assertEqual(1, len(self.main(self.machine(ledger=ledger, marker=marker))[1].splitlines()))

    def test_without_cinnamon_the_real_changes_say_nothing(self) -> None:
        """The seven changes run for real where Cinnamon's files are missing: on an Xfce computer not one line, on a
        Cinnamon computer that lost its files every warning as before."""

        for cinnamon, lines in ((False, 0), (True, 7)):
            with self.subTest(cinnamon=cinnamon):
                root = self.machine(ledger=RAN, cinnamon=cinnamon)
                with tempfile.TemporaryDirectory(prefix="caramos-gone-") as gone, \
                        mock.patch.object(cinnamon_patches.os, "geteuid", return_value=0), \
                        mock.patch.object(cinnamon_patches, "init_log"), \
                        mock.patch.object(cinnamon_patches, "diverted_by", return_value=None), \
                        mock.patch("caramos_ota_update.context.log_info"), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    with contextlib.ExitStack() as stack:
                        for module, names in missing_cinnamon_files(Path(gone)):
                            for name, path in names.items():
                                stack.enter_context(mock.patch.object(module, name, path))
                        stack.enter_context(mock.patch.object(
                            cinnamon_patches._migration(cinnamon_patches.NEMO_SPACES_MIGRATION), "restore"))
                        self.assertEqual(0, cinnamon_patches.main(root))
                printed = [line for line in output.getvalue().splitlines() if "cinnamon" in line.lower()]
                self.assertEqual(lines, len(printed), output.getvalue())

    def test_a_1x_machine_gets_only_the_changes_of_its_ledger(self) -> None:
        ledger = {"schema": 1, "applied_migrations": RAN["applied_migrations"][:2]}
        self.assertEqual(list(CHANGES[:2]), self.main(self.machine(ledger=ledger))[0])
        self.assertEqual([], self.main(self.machine())[0])

    def test_without_a_root_it_reads_this_machine(self) -> None:
        """The postinst and the trigger give no root: the ledger is the one the runner writes."""

        with mock.patch.object(cinnamon_patches, "load_ledger", return_value=None) as load, \
                mock.patch.object(cinnamon_patches.os, "geteuid", return_value=0), \
                mock.patch.object(cinnamon_patches, "init_log"), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, cinnamon_patches.main())
        load.assert_called_once_with(MIGRATION_LEDGER_FILE)

    def test_one_change_that_fails_does_not_stop_the_others(self) -> None:
        """A new Cinnamon that one change no longer knows: before, the lunar calendar, the typing in password fields and
        the rest stayed away with it."""

        broken = cinnamon_patches._migration(cinnamon_patches.LUNAR_MIGRATION)
        others = [cinnamon_patches._migration(name) for name in (
            cinnamon_patches.PASSWORD_MIGRATION, cinnamon_patches.TRAY_ORDER_MIGRATION,
            cinnamon_patches.NEMO_SPACES_MIGRATION, cinnamon_patches.TASKBAR_ROOM_MIGRATION)]
        after = [self.enterContext(mock.patch.object(module, "restore")) for module in others]
        self.enterContext(mock.patch.object(cinnamon_patches, "restore_taskbar", side_effect=OSError("disk")))
        named = self.enterContext(mock.patch.object(cinnamon_patches, "restore_wallpaper_collection_name"))
        self.enterContext(mock.patch.object(broken, "restore", side_effect=RuntimeError("no such line")))
        with self.assertRaises(RuntimeError) as raised:
            cinnamon_patches.restore(MigrationContext(), root=self.machine())
        for made in (named, *after):
            made.assert_called_once()
        for word in (cinnamon_patches.TASKBAR_MIGRATION, "disk", cinnamon_patches.LUNAR_MIGRATION, "no such line"):
            self.assertIn(word, str(raised.exception))

    def test_a_restore_without_a_list_stops_too(self) -> None:
        """Migration 20261018120000 calls restore(context), for all seven, whatever the ledger says."""

        for path in TARGETS:
            with self.subTest(diverted=path), self.changes() as made:
                context = MigrationContext()
                with mock.patch.object(context, "log") as log:
                    cinnamon_patches.restore(context, root=self.machine(diverted=(path,)))
                self.assertEqual([], made)
                log.assert_called_once()
                self.assertIn(SETTINGS_CINNAMON, log.call_args.args[0])
        with self.changes() as made:
            cinnamon_patches.restore(MigrationContext(), root=self.machine())
        self.assertEqual(list(CHANGES), made)

    def test_another_packages_diversion_does_not_count(self) -> None:
        for by in ("another-package", ":"):   # ":" is an administrator's own diversion
            with self.subTest(by=by):
                self.assertEqual(list(CHANGES), self.main(self.machine(ledger=RAN, diverted=TARGETS, by=by))[0])

    def test_every_target_is_the_one_a_migration_changes(self) -> None:
        """The seven changes, run for real on files none of them knows, read the files of TARGETS and no other."""

        read: set[str] = set()

        def unknown_file(path: Path, *_args: object, **_kwargs: object) -> str:
            read.add(str(path))
            return "distro update"

        context = MigrationContext()
        with mock.patch.object(cinnamon_patches, "diverted_by", return_value=None), \
                mock.patch.object(context, "log"), \
                mock.patch.object(Path, "is_symlink", return_value=False), \
                mock.patch.object(Path, "is_file", return_value=True), \
                mock.patch.object(Path, "read_text", autospec=True, side_effect=unknown_file):
            cinnamon_patches.restore(context)
        self.assertEqual(read, set(TARGETS))
        self.assertEqual(len(read), len(TARGETS))
        self.assertIn(APP_GROUP, TARGETS)


class RunsOnPackagesTests(MachineTestCase):
    def test_runs_on_packages(self) -> None:
        cases = (
            ("seeded", SEEDED, False, True),
            ("handed over", RAN, True, True),
            ("neither", RAN, False, False),
            ("no ledger", None, False, False),
            ("no ledger, handed over", None, True, True),
            ("a broken ledger", "{", False, False),
            ("a broken ledger, handed over", "{", True, True),
        )
        for name, ledger, marker, expected in cases:
            with self.subTest(machine=name):
                root = self.machine(ledger=ledger, marker=marker)
                self.assertIs(expected, seed.runs_on_packages(root=root))
                if isinstance(ledger, dict):
                    self.assertIs(expected, seed.runs_on_packages(ledger, root))

    def test_a_ledger_given_is_not_read_again(self) -> None:
        self.assertIs(True, seed.runs_on_packages(SEEDED, self.machine(ledger=RAN)))
        self.assertIs(False, seed.runs_on_packages(RAN, self.machine(ledger=SEEDED)))

    def test_folders_a_normal_user_cannot_enter(self) -> None:
        """The Update Center asks as the user: what they may not look at counts as not there, and never raises."""

        root = self.machine(ledger=SEEDED, marker=True)
        real_stat, real_read = os.stat, Path.read_text
        for name, denied, expected in (("the ledger's", (LEDGER,), True), ("both", (LEDGER, MARKER), False)):
            hidden = {str(root / path) for path in denied}

            def stat(path: object, *args: object, hidden: set[str] = hidden, **kwargs: object) -> os.stat_result:
                if str(path) in hidden:
                    raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
                return real_stat(path, *args, **kwargs)

            def read(path: Path, *args: object, **kwargs: object) -> str:
                os.stat(path)
                return real_read(path, *args, **kwargs)

            with self.subTest(folders=name), mock.patch.object(os, "stat", side_effect=stat), \
                    mock.patch.object(Path, "read_text", autospec=True, side_effect=read):
                self.assertIs(expected, seed.runs_on_packages(root=root))

    def test_the_settings_package_is_not_the_test(self) -> None:
        """A handover cut before its marker has the packages, and still has steps to run (design 4.5, step 1)."""

        self.assertIs(False, seed.runs_on_packages(root=self.machine(ledger=RAN, diverted=TARGETS)))

    def test_the_marker_is_the_one_the_handover_writes(self) -> None:
        self.assertEqual(Path(MARKER), seed.HANDOVER_DONE)


if __name__ == "__main__":
    unittest.main()
