"""The handover to the packages the whole way (plan 4b Task 12, design 4.5): the daily check, the automatic update after
it, the starts of the computer, the step, the done marker and the report of the next day, against the made-up computer
of tests/engine_world.py and the made-up CaramOS site of tests/fake_landing.py.

Every line of caramos-ota is the real one, from `caramos-ota --check` down to the step and back: the rollout gate, the
self-update, auto_update.run() and boot_run(), `caramos-ota --upgrade` (with --offline at a start), caramos-ota-update
and its runner, handover.check(), the download, the install, the old files, accounts.json and the marker. Made up are
apt and dpkg (ChainApt below, on top of engine_world.Apt), the clock, the network, the battery, who is logged in, and
the migrations: the step is a migration folder that these tests write into a registry of their own, beside made-up
migrations that only note that they ran. The real registry stays without the step (Task 14 adds it).

What each part does by itself is tested next to it (test_handover.py, test_handover_download.py, test_boot_update.py,
test_auto_update.py, test_handover_step.py); the real apt and dpkg are packages/caramos-desktop/tests/test_handover_apt.py
(Task 13). These tests show that the parts fit. The cases TC-HO-* and TC-ROL-* are those of
docs/caramos-1.7-packages/qa.md, which also run on virtual machines before a release.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple
from unittest import mock

from caramos_ota import auto_update, diskspace, handover, handover_download, rollout
from caramos_ota import state as ota_state
from caramos_ota.apt import deb_file_name
from caramos_ota.constants import EXIT_OK, EXIT_PENDING
from caramos_ota_notifier import auto_update as notifier
from caramos_ota_notifier.auto_update import LOGIN_SILENT, LOGIN_WINDOW
from caramos_ota_update import accounts_file, deferred, handover_step, ledger, registry, runner, seed
from computer_1x import on_noble as setUpModule  # noqa: F401
from engine_world import DESKTOP, ENGINE, PPA_ADDRESS, Apt, Installed, Offer, World, compare_releases, deb

R1, R2, R3, R4, R5 = "1.7.0.1", "1.7.0.2", "1.7.0.3", "1.7.0.4", "1.7.0.5"
ARTWORK, ARTWORK_VERSION = "caramos-artwork", "0.1"
BRANDING, COMMON, SETTINGS, META = DESKTOP
MINT_INFO = "mint-info-cinnamon"
STEP_TIME = "20270105100000"
# A migration that every computer here has run, so that the registry is never empty.
BEFORE = "20261201100000_made_up_before"

# What CaramOS 1.x wrote and no package takes over; caramos-settings-common lists it and knows its content.
OLD_ENTRY = "etc/xdg/autostart/caramos-old.desktop"
OLD_CONTENT = b"[Desktop Entry]\nExec=caramos-old\n"
ADOPTION = "usr/share/caramos/adoption"
LEFTOVERS = f"# list: 10-login\n# when: always\n/{OLD_ENTRY}  # the login entry of CaramOS 1.x\n"
TABLE = f"/{OLD_ENTRY}\t{hashlib.sha256(OLD_CONTENT).hexdigest()}\tiso:1.5.4-cinnamon\n"
# The files of each package; a package without an entry has none that matters here.
# A migration after the step whose change caramos-settings-common makes (TC-HO-19), and the steps for the accounts that
# caramos-settings-common has for BEFORE and for it.
LATER = f"{STEP_TIME[:8]}110000_made_up_superseded"
STEPS = accounts_file.STEPS.as_posix()
CONTENTS = {COMMON: {f"{ADOPTION}/leftovers.txt": LEFTOVERS.encode(), f"{ADOPTION}/known-checksums.tsv": TABLE.encode(),
                     f"{STEPS}/0001-all-before.py": f"# migration: {BEFORE}\n".encode(),
                     f"{STEPS}/0002-all-later.py": f"# migration: {LATER}\n".encode()},
            ARTWORK: {"usr/share/icons/caramos/index.theme": b"[Icon Theme]\nName=CaramOS\n"}}
CONTROL = "control.json"      # in the made-up .deb: [name, [version, depends]]
PASSWD = "root:x:0:0:root:/root:/bin/bash\nlan:x:1000:1000:Lan,,,:/home/lan:/bin/bash\n"
STATES = {"i": "installed", "U": "unpacked", "H": "half-installed", "F": "half-configured", "W": "triggers-awaited",
          "t": "triggers-pending", "n": "not-installed", "c": "config-files"}


def deb_bytes(name: str, version: str, depends: tuple[str, ...]) -> bytes:
    """A made-up .deb: a tar with the package's files and CONTROL, the same bytes each time it is made."""

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for path, data in {CONTROL: json.dumps([name, [version, list(depends)]]).encode(),
                           **CONTENTS.get(name, {})}.items():
            item = tarfile.TarInfo(path)
            item.size, item.mtime, item.mode = len(data), 0, 0o644
            tar.addfile(item, io.BytesIO(data))
    return buffer.getvalue()


class Archives:
    """/var/cache/apt/archives, as engine_world.Apt.files sees it: (name, version) of the files that are there. The files
    are real, so that the handover can measure and compare them."""

    def __init__(self, apt: ChainApt) -> None:
        self.apt = apt

    @property
    def folder(self) -> Path:
        return self.apt.root / "var/cache/apt/archives"

    def __contains__(self, item: object) -> bool:
        return isinstance(item, tuple) and (self.folder / deb_file_name(*item)).is_file()

    def __iter__(self) -> Iterator[tuple[str, str]]:
        for path in sorted(self.folder.glob("*.deb")):
            yield tuple(handover_download._package_of(path.name))

    def add(self, item: tuple[str, str]) -> None:
        name, version = item
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / deb_file_name(name, version)).write_bytes(self.apt.deb_of(name, version))

    def clear(self) -> None:
        for path in self.folder.glob("*.deb"):
            path.unlink()


class ChainApt(Apt):
    """engine_world.Apt, and what the handover asks besides: the sizes and checksums of apt's records, the files that
    --print-uris names and --download-only fetches, what dpkg owns and diverts, apt-mark manual, and the commands that
    the step runs after the install. A package that goes in puts its files (CONTENTS) on the computer."""

    FLAGS = {**Apt.FLAGS, "install": Apt.FLAGS["install"] | {"--no-install-recommends", "--allow-change-held-packages",
                                                              "--print-uris", "--download-only"}, "clean": set()}
    PROGRAMS = Apt.PROGRAMS | {"dpkg-divert", "dconf", "glib-compile-schemas", "systemctl", "update-initramfs"}

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.files = Archives(self)

    def deb_of(self, name: str, version: str) -> bytes:
        offer = next((offer for offer in (*self.offers(name).values(), self.ppa.get(name), self.ubuntu.get(name),
                                          self.dpkg.get(name)) if offer and offer.version == version), None)
        if offer is None:
            raise NotImplementedError(f"no record of {name} {version}")
        return deb_bytes(name, version, tuple(offer.depends))

    def put(self, name: str, offer: Offer, **fields: Any) -> None:
        super().put(name, offer, **fields)
        for path, data in CONTENTS.get(name, {}).items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(data)

    @staticmethod
    def _read_deb(path: Path) -> tuple[str, Offer]:
        with tarfile.open(path, mode="r:") as tar:
            handle = tar.extractfile(CONTROL)
            name, (version, depends) = json.loads(handle.read() if handle else b"")
        return name, Offer(version, tuple(depends))

    def _download(self, spec: str, cwd: Path) -> tuple[int, str, str]:
        code, out, err = super()._download(spec, cwd)
        if code == 0:
            name, _, version = spec.partition("=")
            (cwd / f"{name}_{version}_all.deb").write_bytes(self.deb_of(name, version))
        return code, out, err

    def entries(self, deb: Path, part: str) -> Iterator[tuple[str, tarfile.TarInfo, tarfile.TarFile]]:
        """handover_download._entries: the members of a made-up .deb (it has no control part to read)."""

        if part != "--fsys-tarfile":
            return
        with tarfile.open(deb, mode="r:") as tar:
            for item in tar:
                if item.name != CONTROL:
                    yield item.name, item, tar

    def _format(self, text: str, name: str, package: Installed) -> str:
        text = text.replace("${Package}", name).replace("${db:Status-Status}", STATES[package.state[1]]) \
            .replace("\\t", "\t")
        return super()._format(text, name, package)

    def _query(self, text: str, names: list[str]) -> tuple[int, str, str]:
        names = [name for name in names if name != "--"]
        missing = [name for name in names if name not in self.dpkg]
        out = "".join(self._format(text, name, self.dpkg[name]) for name in (
            [name for name in names if name in self.dpkg] if names else sorted(self.dpkg)))
        return (1 if missing else 0), out, "".join(f"dpkg-query: no packages found matching {name}\n"
                                                   for name in missing)

    def record(self, spec: str) -> str:
        name, _, version = spec.partition("=")
        if version not in self.offers(name):
            return ""
        data = self.deb_of(name, version)
        return (f"Package: {name}\nVersion: {version}\nArchitecture: all\nInstalled-Size: {len(data) // 1024 + 1}\n"
                f"Size: {len(data)}\nSHA256: {hashlib.sha256(data).hexdigest()}\nDescription: made up\n")

    def _answer(self, args: list[str], cwd: Path | None) -> tuple[int, str, str]:
        program, *rest = [arg for arg in args if not arg.startswith("--admindir=")]
        if program == "dpkg-query" and rest[0] == "-S":
            paths = [path for path in rest[1:] if path != "--"]
            return (1 if paths else 0), "", "".join(f"dpkg-query: no path found matching pattern {path}\n"
                                                    for path in paths)
        if program == "dpkg" and rest[0] == "--verify":
            return 0, "", ""
        if program == "dpkg-divert" and rest == ["--list"]:
            return 0, "", ""
        if program == "apt-cache" and rest[0] == "policy":
            return 0, "".join(self._policy(name) for name in rest[1:]), ""
        if program == "apt-cache" and rest[0] == "show":
            return 0, "\n".join(filter(None, map(self.record, rest[1:]))), ""
        if program == "apt-mark" and rest[0] == "manual":
            for name in rest[1:]:
                self.dpkg[name] = self.dpkg[name]._replace(auto=False)
            return 0, "", ""
        if program == "apt-mark" and rest[0] == "showmanual":
            return 0, "".join(f"{name}\n" for name in rest[1:] if name in self.dpkg and not self.dpkg[name].auto), ""
        if program in ("dconf", "glib-compile-schemas", "systemctl", "update-initramfs"):
            self.did.append((" ".join([program, *rest]),))
            return 0, "", ""
        return super()._answer([program, *rest], cwd)

    def _apt_get(self, rest: list[str], cwd: Path | None) -> tuple[int, str, str]:
        words, specs = (rest[:rest.index("--")], rest[rest.index("--") + 1:]) if "--" in rest else (rest, [])
        flags = {word for word in words if word.startswith("-") and word != "-o"}
        if "clean" in words:
            self.did.append(("clean",))
            self.files.clear()
            return 0, "", ""
        if not flags & {"--print-uris", "--download-only"}:
            return super()._apt_get(rest, cwd)
        goes, _removed, out, error = self._plan(specs, flags)
        if error:
            return 100, out, error
        if "--print-uris" in flags:
            lines = []
            for name, offer in goes.items():
                data, file = self.deb_of(name, offer.version), deb_file_name(name, offer.version)
                lines.append(f"'{PPA_ADDRESS}/pool/main/{file}' {file} {len(data)} "
                             f"SHA256:{hashlib.sha256(data).hexdigest()}\n")
            return 0, "".join(lines), ""
        self.did.append(("download", {name: offer.version for name, offer in goes.items()}))
        missing = [name for name, offer in goes.items() if not self._fetch(name, offer.version)]
        return (100, "", f"E: Failed to fetch {' '.join(missing)}\n") if missing else (0, "", "")


class Migration(NamedTuple):
    """A migration of the made-up registry, in the caramos-ota of `since` and every later one."""

    migration_id: str
    since: str
    body: str
    manifest: dict[str, Any]


class ChainWorld(World):
    """A CaramOS 1.x Cinnamon computer before the handover, with caramos-ota of `release`, and its PPA."""

    apt_model = ChainApt

    def __init__(self, release: str = R1, *, bucket: int | None = 50, edition: str = "Cinnamon") -> None:
        super().__init__(release, bucket=bucket, installed=(MINT_INFO,))
        self.edition = edition
        self.made_up: dict[str, list[Migration]] = {}    # each migration's versions, the oldest first
        self.free = 64 << 30
        self.ran_on_packages: list[str] = []
        self._registries: dict[tuple[tuple[str, str], ...], Path] = {}
        self.add(made_up(BEFORE)._replace(since="0.1"))

    # --- the computer --------------------------------------------------------------------------------------------

    def __enter__(self) -> ChainWorld:
        super().__enter__()
        return self

    def _files(self) -> None:
        self.apt.ubuntu[MINT_INFO] = Offer("2025.12.15")
        super()._files()
        for path, data in {"etc/os-release": b"ID=linuxmint\nUBUNTU_CODENAME=noble\n",
                           "etc/linuxmint/info": f'RELEASE=22.3\nEDITION="{self.edition}"\n'.encode(),
                           "etc/passwd": PASSWD.encode(), OLD_ENTRY: OLD_CONTENT}.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(data)
        (self.root / "home/lan").mkdir(parents=True)
        (self.root / "run").mkdir(exist_ok=True)
        data = ledger.load_ledger() or {"schema": 1, "applied_migrations": []}
        data["applied_migrations"].append({"id": BEFORE, "applied_at": None, "source": "engine_world"})
        ledger.save_ledger(data)

    def _replaced(self) -> Iterator[tuple[Any, str, Any]]:
        yield from super()._replaced()
        yield registry, "migration_root", self._registry
        from caramos_ota import manifest
        yield manifest, "discover_migrations", lambda root=None: registry.discover_migrations(root)
        edition, source, read_only = handover.edition, handover.source_state, handover.boot_read_only
        yield handover, "edition", lambda root=None: edition(self._here(root))
        yield handover, "source_state", lambda root=None: source(self._here(root))
        yield handover, "boot_read_only", lambda root=None: read_only(self._here(root))
        yield handover, "_under", lambda _root, path: Path(path)
        for module in (handover, handover_download, handover_step):
            yield module, "run_command", lambda *args, **options: self.apt.run(*args, **options)
        yield handover_download, "_entries", lambda deb, part: self.apt.entries(deb, part)
        shortages = diskspace.shortages

        def room(need: diskspace.Needs, archives: str, initramfs: int, **_options: Any) -> list:
            # One drive for everything, with self.free bytes free.
            return shortages(need, archives, initramfs, stat=lambda _path: SimpleNamespace(st_dev=1),
                             statvfs=lambda _path: SimpleNamespace(f_bavail=self.free // 4096, f_frsize=4096))

        yield diskspace, "shortages", room
        yield auto_update, "shortages", room

    def release(self, number: str, packages: dict[str, str] | None = None, *,
                migrations: tuple[Migration, ...] = ()) -> None:
        """A CaramOS release on the PPA, with caramos-artwork, and these migrations in its caramos-ota."""

        super().release(number, {ARTWORK: ARTWORK_VERSION, **(packages or {})})
        same = f"(= {deb(number)})"
        self.publish(COMMON, deb(number), (f"{ENGINE} (>= {number}~)", f"{BRANDING} {same}",
                                           f"{ARTWORK} (>= {ARTWORK_VERSION})"))
        for migration in migrations:
            self.add(migration._replace(since=number))

    def add(self, migration: Migration) -> None:
        """A migration, or a new version of one, from caramos-ota of its `since` on."""

        self.made_up.setdefault(migration.migration_id, []).append(migration)

    def _registry(self) -> Path:
        """The migrations of the installed caramos-ota, in a folder of their own."""

        engine = self.apt.dpkg.get(ENGINE)
        release = rollout.release_of(engine.version) if engine else "0.1"
        chosen = tuple(sorted(newest[-1] for versions in self.made_up.values()
                              if (newest := [item for item in versions if compare_releases(item.since, release) <= 0])))
        key = tuple((migration.migration_id, migration.since) for migration in chosen)
        if key not in self._registries:
            folder = self.root / f"usr/lib/made-up-registry/{len(self._registries)}"
            for migration in chosen:
                item = migration.migration_id
                (folder / item).mkdir(parents=True)
                (folder / item / "manifest.json").write_text(json.dumps(
                    {"schema": 2, "codename": "noble", "channel": "stable", **migration.manifest}), encoding="utf-8")
                (folder / item / "migration.py").write_text(migration.body.replace("@RAN@", str(self.ran_file)),
                                                             encoding="utf-8")
            self._registries[key] = folder
        return self._registries[key]

    # --- what a test looks at ------------------------------------------------------------------------------------

    @property
    def ran_file(self) -> Path:
        return self.root / "var/log/made-up-migrations"

    def ran(self) -> list[str]:
        """The made-up migrations that ran since the last look; ran_on_packages: those of them that found
        caramos-settings-common installed, so ran after the step."""

        text = self.ran_file.read_text(encoding="utf-8") if self.ran_file.exists() else ""
        self.ran_file.unlink(missing_ok=True)
        lines = [line.split() for line in text.splitlines()]
        self.ran_on_packages = [migration_id for migration_id, on_packages in lines if on_packages == "True"]
        return [migration_id for migration_id, _on_packages in lines]

    @property
    def done(self) -> bool:
        return (self.root / seed.HANDOVER_DONE).exists()

    @property
    def begun(self) -> bool:
        return os.path.lexists(auto_update.HANDOVER_BEGUN)

    def caramos(self) -> str:
        """The version of CaramOS that the computer says it has."""

        text = (self.root / "etc/caramos-release").read_text(encoding="utf-8")
        return next(line.split("=", 1)[1].strip('"') for line in text.splitlines() if line.startswith("VERSION="))

    def last_try(self) -> dict:
        return json.loads(ota_state.STATE_FILE.read_text(encoding="utf-8")).get(auto_update.STATUS_KEY) or {}

    def result(self) -> dict | None:
        """What the users' notifiers read: the result of the last automatic update."""

        return auto_update.read_result()

    def login(self) -> str:
        """What the login autostart of the Update Center does for the update that waits (caramos_ota_notifier). Its
        clock is the real one, as that of the records in state.json; only the rollout has the made-up one."""

        state = json.loads(ota_state.STATE_FILE.read_text(encoding="utf-8"))
        if not state.get("available_update"):
            return LOGIN_SILENT
        with mock.patch.object(notifier, "service_running", lambda *_args: False):
            return notifier.login_choice(state["available_update"], state, path=self.root / "home/lan/seen.json")

    def update_center(self) -> int | None:
        """The Update Center's button: `pkexec caramos-ota --upgrade --yes --knows-pending`."""

        return self._run(["--upgrade", "--yes", "--knows-pending"])

    def day(self) -> tuple[int | None, int | None]:
        """A day's check, and the automatic update after it when the check ended well."""

        checked = self.check()
        return checked, self.auto_upgrade() if checked == EXIT_OK else None


def note(migration_id: str) -> str:
    """run() of a migration that notes that it ran, and whether caramos-settings-common was there (ChainWorld.ran)."""

    return ("def run(context):\n"
            "    from caramos_ota_update import desktop\n\n"
            "    with open('@RAN@', 'a', encoding='utf-8') as ran:\n"
            f"        print('{migration_id}', desktop.installed('{COMMON}'), file=ran)\n")


def legacy(start: str, end: str) -> Migration:
    """A legacy migration (schema 1) from CaramOS `start` to `end`, which notes that it ran, in caramos-ota of `start`."""

    migration_id = "v" + end.replace(".", "_")
    return Migration(migration_id, start, (
        f'DESCRIPTION = "{migration_id}"\nFROM_VERSION = "{start}"\nTO_VERSION = "{end}"\n\n\n'
        + note(migration_id)), {"schema": 1, "version": end, "from_version": start})


def faulty(handover_release: str) -> Migration:
    """The step of a test build with a fault: it ends with an error before it installs anything."""

    good = step(handover_release)
    return good._replace(body=good.body.replace("    handover_step.run(context, HANDOVER_RELEASE)\n",
                                                "    raise RuntimeError('a made-up fault of the step')\n"))


OLD_MARK = 946684800    # 1/1/2000


def old_mark(world: ChainWorld) -> None:
    """look-sources-changed as an earlier update left it."""

    runner.LOOK_SOURCES_CHANGED.parent.mkdir(parents=True, exist_ok=True)
    runner.LOOK_SOURCES_CHANGED.touch()
    os.utime(runner.LOOK_SOURCES_CHANGED, (OLD_MARK, OLD_MARK))


def by_hand(world: ChainWorld, *names: str) -> None:
    """`sudo apt update` and `sudo apt install` of these packages, past the gate."""

    world.apt.update([])
    world.apt.run(["apt-get", "install", "--yes", "--", *names])


def made_up(migration_id: str, **manifest: Any) -> Migration:
    """A migration that notes that it ran."""

    return Migration(migration_id, "", f'DESCRIPTION = "{migration_id}"\n\n\n' + note(migration_id), manifest)


def step(handover_release: str, migration_id: str = f"{STEP_TIME}_hand_over_to_packages") -> Migration:
    """The handover's migration as Task 14 writes it."""

    return Migration(migration_id, "", (
        "from caramos_ota_update import handover_step\n\n"
        'DESCRIPTION = "CaramOS moves to packages"\n'
        f'HANDOVER_RELEASE = "{handover_release}"\n\n\n'
        "def run(context):\n"
        "    handover_step.run(context, HANDOVER_RELEASE)\n"),
        {"superseded_by_package": "caramos-settings-common", "size": "Khoảng 10 MB", "size_en": "About 10 MB",
         "title": "CaramOS chuyển sang dạng gói", "title_en": "CaramOS moves to packages",
         "summary": "Giao diện và các cài đặt CaramOS giữ như bạn đang dùng.",
         "summary_en": "Your desktop and settings stay as they are."})


class HandoverChain(unittest.TestCase):
    def assert_handed_over(self, world: ChainWorld, release: str) -> None:
        """The packages of `release` are in and marked as installed by hand, the old file is gone, accounts.json and
        the marker are there, and nothing of the handover is left behind."""

        log = world.log
        self.assertTrue(world.done, log)
        self.assertEqual({deb(release)}, world.versions(BRANDING, COMMON, SETTINGS, META), log)
        self.assertEqual(ARTWORK_VERSION, world.version(ARTWORK))
        self.assertEqual([ARTWORK], [name for name in (BRANDING, COMMON, SETTINGS, META, ENGINE, ARTWORK)
                                     if world.apt.dpkg[name].auto])
        self.assertFalse((world.root / OLD_ENTRY).exists(), log)
        accounts = json.loads((world.root / accounts_file.ACCOUNTS).read_text(encoding="utf-8"))
        self.assertEqual({"1000": {"user": "lan", "mode": "handover"}}, accounts["accounts"])
        self.assertFalse(world.begun)
        self.assertFalse(handover_download.STATE.exists())
        # The set it installed; one prepared for an earlier release stays to apt's own cleaning (Mint: 7 days).
        self.assertEqual([], [file for file in world.apt.files if file in {*((name, deb(release)) for name in DESKTOP),
                                                                           (ARTWORK, ARTWORK_VERSION)}])

    def test_a_whole_handover(self) -> None:
        """TC-HO-01 and TC-HO-24: somebody works at the check, so the step is downloaded and left for the next start,
        which installs it before the login screen, without a network. The report of the next day has the new version
        and no wait."""

        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2),))
            world.sessions = ["lan"]
            before = set(world.apt.files)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual(deb(R2), world.version(ENGINE))
            self.assertEqual(auto_update.IN_USE, world.last_try()["reason"], world.log)
            self.assertFalse(world.done)
            self.assertEqual({(name, deb(R2)) for name in DESKTOP} | {(ARTWORK, ARTWORK_VERSION)},
                             set(world.apt.files) - before - {(ENGINE, deb(R2))}, world.log)
            world.sessions = []
            self.assertEqual(EXIT_OK, world.start(network=False), world.log + world.output)
            self.assertTrue(world.unit_ran)
            self.assertEqual([auto_update.boot_screen("en", "handover")], world.screen[:1], world.log)
            self.assertEqual([], [what for what in world.did if what[0] in ("update", "download")], world.did)
            self.assert_handed_over(world, R2)
            self.assertEqual(R2, world.caramos())
            self.assertEqual(auto_update.DONE, world.result()["outcome"])
            self.assertTrue(runner.LOOK_SOURCES_CHANGED.exists())
            world.days(1)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            report = world.landing.reports[-1]
            self.assertEqual(R2, report["version"], report)
            self.assertNotIn("wait", report)
            self.assertEqual(EXIT_OK, world.start())
            self.assertFalse(world.unit_ran)

    def test_outside_the_five_percent(self) -> None:
        """TC-HO-04: the row of the handover's release is 5% and the computer is in the group 50. Its caramos-ota came
        by hand (the gate holds that one too). Fourteen days of checks and starts: the step waits for its turn, nobody
        is told, nothing is marked as run and the version stays."""

        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2),))
            world.landing.rows[R2] = 5
            by_hand(world, ENGINE)
            old_mark(world)
            for _day in range(14):
                self.assertEqual((EXIT_OK, EXIT_OK), world.day(), world.log)
                self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT),
                                 (world.last_try()["outcome"], world.last_try()["reason"]), world.log)
                self.assertEqual(EXIT_OK, world.start())
                self.assertFalse(world.unit_ran)
                self.assertEqual([], world.screen)
                self.assertEqual(LOGIN_SILENT, world.login())
                world.days(1)
            # With automatic updates off too, the login offers the update only when its turn has come.
            auto_update.set_enabled(False)
            self.assertEqual(LOGIN_SILENT, world.login())
            self.assertEqual([], world.ran())
            self.assertIsNone(world.result())
            self.assertFalse(world.done)
            self.assertEqual(R1, world.caramos())
            self.assertEqual({""}, world.versions(*DESKTOP))
            self.assertEqual(OLD_MARK, runner.LOOK_SOURCES_CHANGED.stat().st_mtime)
            self.assertTrue((world.root / OLD_ENTRY).exists())


    def test_a_hotfix_in_between(self) -> None:
        """TC-HO-30: the handover's release goes out to 5%; after one check a hotfix comes without a row of its own.
        Both computers take its caramos-ota. The one in the group 50 still waits for the row of the handover's release
        and installs nothing of caramos-desktop; the one in the group 3 hands over. With that row at 100%, the group
        50 hands over at the next start."""

        hotfix = f"{STEP_TIME[:8]}200000_made_up_hotfix"
        for bucket in (50, 3):
            with self.subTest(bucket=bucket), ChainWorld(bucket=bucket) as world:
                world.release(R2, migrations=(step(R2),))
                world.landing.rows[R2] = 5
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(deb(R2) if bucket == 3 else deb(R1), world.version(ENGINE), world.log)
                world.days(1)
                world.release(R3, migrations=(made_up(hotfix),))
                self.assertEqual(EXIT_OK, world.start())
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(deb(R3), world.version(ENGINE), world.log)
                self.assertEqual([hotfix], world.ran(), world.log)
                if bucket == 3:
                    # Handed over on the first day; the hotfix's packages came as every update's do.
                    self.assertTrue(world.done)
                    self.assertEqual({deb(R3)}, world.versions(*DESKTOP), world.log)
                    self.assertEqual(R3, world.caramos(), world.log)
                    continue
                self.assertEqual(auto_update.ROLLOUT, world.last_try()["reason"], world.log)
                self.assertIn(R2, world.asked)
                self.assertEqual({""}, world.versions(*DESKTOP))
                self.assertFalse(world.done)
                self.assertEqual(R1, world.caramos())
                world.landing.rows[R2] = 100
                world.days(1)
                world.sessions = ["lan"]
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(auto_update.IN_USE, world.last_try()["reason"], world.log)
                world.sessions = []
                self.assertEqual(EXIT_OK, world.start(), world.log)
                # The row is that of the handover's release; the packages are the newest that belong together.
                self.assert_handed_over(world, R3)
                self.assertEqual(R3, world.caramos())
                self.assertEqual([], world.ran())


    def prepared(self, world: ChainWorld) -> None:
        """The day's check finds the handover while somebody works: its files are downloaded, the next start has it."""

        world.release(R2, migrations=(step(R2),))
        world.sessions = ["lan"]
        self.assertEqual((EXIT_OK, EXIT_OK), world.day())
        self.assertEqual(auto_update.IN_USE, world.last_try()["reason"], world.log)
        world.sessions = []

    def test_a_stop_reaches_a_prepared_computer(self) -> None:
        """The row goes to 0% between the check that prepared the handover and the next start: the step asks the row
        again at the start and installs nothing. Nobody is told of a failure, the next starts are as before, and the
        checks wait for the row."""

        with ChainWorld() as world:
            self.prepared(world)
            world.landing.rows[R2] = 0
            self.assertEqual(EXIT_OK, world.start())
            self.assertTrue(world.unit_ran)
            self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, "the release is stopped (0%)"),
                             (world.last_try()["outcome"], world.last_try()["reason"], world.last_try()["detail"]))
            self.assertEqual([], [what for what in world.did if what[0] in ("install", "remove", "download")])
            self.assertEqual({""}, world.versions(*DESKTOP))
            self.assertFalse(world.done)
            self.assertFalse(world.begun)
            self.assertIsNone(world.result())
            self.assertEqual(LOGIN_SILENT, world.login())
            self.assertFalse(os.path.lexists(auto_update.BOOT_FLAG))
            self.assertEqual(R1, world.caramos())
            world.days(1)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual(auto_update.ROLLOUT, world.last_try()["reason"])
            self.assertEqual(EXIT_OK, world.start())
            self.assertFalse(world.unit_ran)

    def test_a_stop_after_the_install_has_begun(self) -> None:
        """H13 of plan 4b: the power goes while the start installs the handover, after caramos-settings-common; then
        the row goes to 0%. The next start finishes it without asking the row: a computer half-way is never left so."""

        with ChainWorld() as world:
            self.prepared(world)
            world.cut_power(after=COMMON)
            self.assertIsNone(world.start(network=False))
            self.assertTrue(world.begun)
            self.assertFalse(world.done)
            world.landing.rows[R2] = 0
            asked = len(world.landing.requests)
            self.assertEqual(EXIT_OK, world.start(), world.log)
            self.assertEqual([], [request for request in world.landing.requests[asked:]
                                  if request.path.startswith("/api/rollout")])
            self.assert_handed_over(world, R2)
            self.assertEqual(R2, world.caramos())
            self.assertEqual(auto_update.DONE, world.result()["outcome"])


    def test_the_fixed_release_after_a_stop(self) -> None:
        """TC-HO-14: a faulty handover is stopped at 0% and fixed by a new release, whose step names the new number in
        HANDOVER_RELEASE and has a 5% row of its own. The faulty one is not tried again by itself and the users are
        told once. The next automatic update installs the fix, whether it comes alone (the failure counts for its own
        release only) or with a hotfix (another update key). A computer that heard the 0% and then cannot reach the
        CaramOS site hands over with the fix 14 days later."""

        hotfix = made_up(f"{STEP_TIME[:8]}200000_made_up_hotfix")
        for beside in ((), (hotfix,)):
            with self.subTest(beside=len(beside)), ChainWorld(bucket=3) as world:
                world.release(R2, migrations=(faulty(R2),))
                world.landing.rows[R2] = 5
                self.assertEqual((EXIT_OK, 1), world.day())
                self.assertEqual((auto_update.FAILED, True),
                                 tuple(world.last_try()[key] for key in ("outcome", "step_failed")))
                self.assertEqual(auto_update.FAILED, world.result()["outcome"])
                self.assertEqual(LOGIN_WINDOW, world.login())
                self.assertFalse(world.begun)
                world.days(1)
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(auto_update.FAILED_BEFORE, world.last_try()["reason"])
                self.assertEqual(EXIT_OK, world.start())
                self.assertFalse(world.unit_ran)
                world.landing.rows[R2] = 0
                world.release(R3, migrations=(step(R3), *beside))
                world.landing.rows[R3] = 5
                world.days(1)
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                added = [item.migration_id for item in beside]
                self.assertEqual(f"{R3}:" + ",".join([f"{STEP_TIME}_hand_over_to_packages", *added]),
                                 world.result()["update_key"])
                self.assertEqual(added, world.ran())
                self.assertEqual(added, world.ran_on_packages)
                self.assert_handed_over(world, R3)
                self.assertEqual((auto_update.DONE, R3), (world.result()["outcome"], world.caramos()))

        with ChainWorld(bucket=3) as world:
            world.release(R2, migrations=(faulty(R2),))
            world.landing.rows[R2] = 0
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual(deb(R1), world.version(ENGINE))
            world.site_answers = False
            world.release(R3, migrations=(step(R3),))
            world.landing.rows[R3] = 5
            for _day in range(14):
                world.days(1)
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertFalse(world.done)
            world.days(1)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assert_handed_over(world, R3)

    def test_no_answer_for_fourteen_days(self) -> None:
        """TC-HO-05 and rule 8 of plan 4b: the CaramOS site never answers. caramos-ota updates itself 14 days after its
        first question, whichever release it asked about. The handover counts for its own release only: the computer
        saw the hotfix first, so the handover waits (rollout-unreachable) another 14 days after it first asked about
        the handover's release, and goes then, still without an answer."""

        hotfix = f"{STEP_TIME[:8]}200000_made_up_hotfix"
        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2),))
            world.release(R3, migrations=(made_up(hotfix),))
            world.site_answers = False
            for _day in range(14):
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(deb(R1), world.version(ENGINE))
                world.days(1)
            for day in range(14):
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(deb(R3), world.version(ENGINE))
                self.assertEqual([hotfix] if day == 0 else [], world.ran())
                self.assertEqual(auto_update.ROLLOUT_UNREACHABLE, world.last_try()["reason"], world.log)
                self.assertFalse(world.done)
                self.assertEqual(LOGIN_SILENT, world.login())
                world.days(1)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assert_handed_over(world, R3)
            self.assertEqual(R3, world.caramos())


    def test_the_gate_is_broken(self) -> None:
        """TC-ROL-11 in 4b: 5%, the group 50, the site answers, and the gate cannot read what it remembers. caramos-ota
        updates itself, as its next version may bring the fix; the step waits, without a word to the users."""

        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2),))
            world.landing.rows[R2] = 5
            rollout.STATE_FILE.write_text("{ garbage", encoding="utf-8")
            self.assertEqual(EXIT_OK, world.check())
            self.assertEqual(deb(R2), world.version(ENGINE))
            self.assertEqual(1, len(world.lines("(rollout.json is damaged), and caramos-ota's own update may bring")))
            rollout.STATE_FILE.write_text("{ garbage", encoding="utf-8")
            self.assertEqual(EXIT_OK, world.auto_upgrade())
            self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT_UNREACHABLE),
                             (world.last_try()["outcome"], world.last_try()["reason"]))
            self.assertIn("rollout.json is damaged", world.last_try()["detail"])
            self.assertEqual(({""}, False, R1), (world.versions(*DESKTOP), world.done, world.caramos()))
            self.assertIsNone(world.result())
            self.assertEqual(LOGIN_SILENT, world.login())
            self.assertEqual(EXIT_OK, world.start())
            self.assertFalse(world.unit_ran)


    def test_superseded_after_it_in_the_plan(self) -> None:
        """TC-HO-19 and H3 of plan 4b: a migration after the step whose change caramos-settings-common makes. On the
        computer that hands over it does not run, and the accounts there get its step at their next login (their
        baseline is the step before). On a computer whose handover waits it runs, and the version stays."""

        later = made_up(LATER, superseded_by_package=COMMON)
        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2), later))
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assert_handed_over(world, R2)
            self.assertEqual([], world.ran())
            accounts = json.loads((world.root / accounts_file.ACCOUNTS).read_text(encoding="utf-8"))
            self.assertEqual({"cinnamon": 1, "xfce": 1}, accounts["baseline"])
            self.assertEqual(R2, world.caramos())
            world.days(1)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual([], world.ran())
            self.assertEqual("", world.offered)

        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2), later))
            world.landing.rows[R2] = 5
            by_hand(world, ENGINE)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual([LATER], world.ran(), world.log)
            self.assertEqual(auto_update.ROLLOUT, world.last_try()["reason"])
            self.assertEqual((False, R1), (world.done, world.caramos()))


    def test_a_year_away(self) -> None:
        """A computer of 1.0.11 that was off for a year: its plan is the last legacy migration (v1_0_12), the migrations
        of the year, then the step. Somebody works at every check, so all of it is left for the starts; the first has
        no network. It is done in at most three starts, in the order of the plan."""

        old = (made_up("20260801100000_made_up_old"),
               made_up("20261001100000_made_up_old_anytime", unattended="anytime"))
        with ChainWorld("1.0.11") as world:
            world.add(legacy("1.0.11", "1.0.12"))
            world.release("1.5.0", migrations=old)
            world.release(R2, migrations=(step(R2),))
            world.sessions = ["lan"]
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual((deb(R2), auto_update.IN_USE), (world.version(ENGINE), world.last_try()["reason"]))
            self.assertEqual([], world.ran())
            starts = 0
            while not world.done and starts < 3:
                world.sessions = []
                self.assertEqual(EXIT_OK, world.start(network=starts > 0))
                starts += 1
                world.sessions = ["lan"]
                world.days(1)
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual(2, starts)
            self.assertEqual(["v1_0_12", *(item.migration_id for item in old)], world.ran())
            self.assertEqual([], world.ran_on_packages)     # the step came last
            self.assert_handed_over(world, R2)
            self.assertEqual(R2, world.caramos())
            self.assertEqual("", world.offered)


    def test_not_published_then_published(self) -> None:
        """TC-HO-06: caramos-ota with the step is on the PPA, caramos-desktop of its release is not yet. The step waits
        (not-published) and names the package; once it is there, the next check hands over."""

        with ChainWorld() as world:
            before = {name: world.apt.ppa[name] for name in DESKTOP}
            world.release(R2, migrations=(step(R2),))
            published = {name: world.apt.ppa[name] for name in DESKTOP}
            world.apt.ppa.update(before)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual(deb(R2), world.version(ENGINE))
            self.assertEqual((auto_update.SKIPPED, auto_update.NOT_PUBLISHED, META),
                             tuple(world.last_try()[key] for key in ("outcome", "reason", "detail")))
            self.assertEqual(({""}, False, LOGIN_SILENT), (world.versions(*DESKTOP), world.done, world.login()))
            world.apt.ppa.update(published)
            world.days(1)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assert_handed_over(world, R2)

    def test_a_volunteer(self) -> None:
        """TC-HO-12: 5%, the group 50. The gate holds caramos-ota with the step, so somebody installs it by hand
        (`sudo apt install caramos-ota`) and presses the Update Center's button: the handover goes at once, also with
        a desktop open, and the restart is asked for. At 0% even that waits."""

        for percent in (5, 0):
            with self.subTest(percent=percent), ChainWorld() as world:
                world.release(R2, migrations=(step(R2),))
                world.landing.rows[R2] = percent
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(deb(R1), world.version(ENGINE))
                by_hand(world, ENGINE)
                world.days(1)
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual(auto_update.ROLLOUT, world.last_try()["reason"])
                world.sessions = ["lan"]
                code = world.update_center()
                if percent == 0:
                    self.assertEqual((EXIT_PENDING, False, R1), (code, world.done, world.caramos()), world.output)
                    self.assertIn("Part of this update waits: rollout.", world.output)
                    self.assertFalse(auto_update.REBOOT_REQUIRED.exists())
                    continue
                self.assertEqual(EXIT_OK, code, world.output)
                self.assert_handed_over(world, R2)
                self.assertEqual(R2, world.caramos())
                self.assertTrue(auto_update.REBOOT_REQUIRED.exists())
                # Cinnamon would crash under `dconf update` with a desktop open: it waits for the next start.
                self.assertNotIn(("dconf update",), world.did)
                world.sessions = []
                self.assertEqual(EXIT_OK, world.start())
                self.assertIn(("dconf update",), world.did)


    def test_a_computer_that_cannot(self) -> None:
        """H16 of plan 4b: Linux Mint MATE, which has no CaramOS packages. Three releases come, each with a hotfix:
        every hotfix goes in, the step fails before apt is asked anything, and the users get one failure page for each
        release, not one a day."""

        with ChainWorld(edition="MATE") as world:
            world.release(R2, migrations=(step(R2),))
            pages = []
            for number, release in enumerate((R2, R3, R4)):
                hotfix = f"{STEP_TIME[:8]}2{number}0000_made_up_hotfix"
                world.release(release, migrations=(made_up(hotfix),))
                for day in range(3):
                    self.assertEqual((EXIT_OK, 1 if day == 0 else EXIT_OK), world.day())
                    self.assertEqual([hotfix] if day == 0 else [], world.ran())
                    self.assertEqual(deb(release), world.version(ENGINE))
                    self.assertTrue(world.last_try()["step_failed"])
                    if day == 0:
                        self.assertTrue(world.lines('EDITION="MATE": CaramOS has packages for Cinnamon and Xfce only'))
                    self.assertEqual([], [what for what in world.did if what[0] in ("install", "download")])
                    result = world.result()
                    self.assertEqual((auto_update.FAILED, release), (result["outcome"], result["to_version"]))
                    if result["id"] not in pages:
                        pages.append(result["id"])
                    world.days(1)
            self.assertEqual(3, len(pages))
            self.assertEqual(({""}, False, R1), (world.versions(*DESKTOP), world.done, world.caramos()))
            self.assertTrue((world.root / OLD_ENTRY).exists())


    def test_the_look_mark_is_set(self) -> None:
        """After the step look-sources-changed is newer than before, so that CaramOS Looks makes its copies of the
        looks again at the next login: the packages brought their own."""

        with ChainWorld() as world:
            self.prepared(world)
            old_mark(world)
            self.assertEqual(OLD_MARK, runner.LOOK_SOURCES_CHANGED.stat().st_mtime)
            self.assertEqual(EXIT_OK, world.start(network=False))
            self.assertTrue(world.done)
            self.assertLess(OLD_MARK, runner.LOOK_SOURCES_CHANGED.stat().st_mtime)


    def test_a_migration_of_the_other_edition_beside_the_step(self) -> None:
        """TC-HO-24 with a migration for Xfce alone in the same release (M3 of Task 5's review): on Cinnamon it changes
        nothing, so the step is still all that is left. The start hands over without a network, records the Xfce one
        as done and raises the version; nothing is left for the next check."""

        xfce = made_up(f"{STEP_TIME[:8]}110000_made_up_for_xfce", desktops=["xfce"])
        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2), xfce))
            world.sessions = ["lan"]
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual(auto_update.IN_USE, world.last_try()["reason"], world.log)
            world.sessions = []
            self.assertEqual(EXIT_OK, world.start(network=False), world.log)
            self.assertEqual([auto_update.boot_screen("en", "handover")], world.screen[:1], world.log)
            self.assert_handed_over(world, R2)
            self.assertEqual(([], R2, ""), (world.ran(), world.caramos(), world.offered))
            self.assertEqual(auto_update.DONE, world.result()["outcome"])

    def test_a_migration_for_other_computers_beside_the_step(self) -> None:
        """A migration for computers with a package that this one does not have (Veyon) in the same release. It does not
        keep the step from going alone, without a network. But --only does not record it along: it is left as an update
        of its own, which needs a network. The version stays until then, and the starts before it show the screen."""

        veyon = made_up(f"{STEP_TIME[:8]}110000_made_up_for_veyon", if_installed=["libveyon-core"])
        with ChainWorld() as world:
            world.release(R2, migrations=(step(R2), veyon))
            world.sessions = ["lan"]
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual(auto_update.IN_USE, world.last_try()["reason"], world.log)
            world.sessions = []
            handover_screen, other_screen = (auto_update.boot_screen("en", name) for name in ("handover", "preparing"))
            self.assertEqual(EXIT_OK, world.start(network=False), world.log)
            self.assertEqual([handover_screen, other_screen], world.screen, world.log)
            self.assert_handed_over(world, R2)
            for _start in range(2):
                self.assertEqual((auto_update.SKIPPED, auto_update.NO_NETWORK),
                                 (world.last_try()["outcome"], world.last_try()["reason"]))
                self.assertEqual((R1, R2, LOGIN_SILENT), (world.caramos(), world.offered, world.login()))
                self.assertEqual(EXIT_OK, world.start(network=False))
                self.assertEqual([other_screen], world.screen, world.log)
            world.days(1)
            self.assertEqual((EXIT_OK, EXIT_OK), world.day())
            self.assertEqual((R2, ""), (world.caramos(), world.offered))
            self.assertEqual(EXIT_OK, world.start())
            self.assertFalse(world.unit_ran)

    def test_a_start_ends_with_what_it_left(self) -> None:
        """The two units of a start in their order: `dconf update` that the boot update leaves is done in the same
        start, before anyone can log in. After a power cut in the step it is still to do."""

        leaves = made_up(f"{STEP_TIME[:8]}090000_made_up_leaves_dconf")
        leaves = leaves._replace(body=leaves.body + "    from caramos_ota_update import deferred\n\n"
                                                    "    deferred.DCONF_FLAG.write_text('', encoding='utf-8')\n")
        for cut in (False, True):
            with self.subTest(cut=cut), ChainWorld() as world:
                world.release(R2, migrations=(leaves, step(R2)) if cut else (leaves,))
                world.sessions = ["lan"]
                self.assertEqual((EXIT_OK, EXIT_OK), world.day())
                self.assertEqual([], world.ran())
                world.sessions = []
                if cut:
                    world.cut_power(after=BRANDING)
                self.assertEqual(None if cut else EXIT_OK, world.start(), world.log)
                self.assertEqual([leaves.migration_id], world.ran())
                self.assertEqual(cut, deferred.DCONF_FLAG.exists())
                self.assertEqual(not cut, ("dconf update",) in world.did)


if __name__ == "__main__":
    unittest.main()
