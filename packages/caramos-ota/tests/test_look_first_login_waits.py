"""CaramOS Looks before the desktop starts (engine.py first-login): the settings wait for the disk once, not one by one.

dconf-service writes its file with two fsync calls for every change it is told to finish, and a first login on Xfce
waited eight times for that. On a disk that others keep busy one such wait takes seconds: a login in a virtual machine
stood 25 seconds there (24/12). The desktop starts only after this run, so one wait at its end is enough. What
gsettings reads in between must still be what the run has written."""

from __future__ import annotations

import subprocess
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest import mock

from test_customize_packaging import vendored

SCHEME = ("org.gnome.desktop.interface", "color-scheme")


class Dconf:
    """Gio.Settings and dconf in a few lines: a write is on its way until sync(), the only thing `gsettings` can read
    is what is on the disk."""

    def __init__(self) -> None:
        self.disk: dict[tuple[str, str], str] = {}
        self.on_the_way: dict[tuple[str, str], str] = {}
        self.syncs = 0
        world = self

        class Settings:
            def __init__(self, schema: str) -> None:
                self.schema = schema

            new = classmethod(lambda cls, schema: cls(schema))

            def set_value(self, key: str, value: str) -> bool:
                world.on_the_way[self.schema, key] = value
                return True

            @staticmethod
            def sync() -> None:
                world.syncs += 1
                world.disk.update(world.on_the_way)
                world.on_the_way.clear()

        kind = SimpleNamespace(dup_string=lambda: "s")
        schema = SimpleNamespace(has_key=lambda key: True,
                                 get_key=lambda key: SimpleNamespace(get_value_type=lambda: kind))
        source = SimpleNamespace(lookup=lambda name, recursive: schema)
        repository = ModuleType("gi.repository")
        repository.Gio = SimpleNamespace(Settings=Settings,
                                         SettingsSchemaSource=SimpleNamespace(get_default=lambda: source))
        repository.GLib = SimpleNamespace(Error=ValueError,
                                          Variant=SimpleNamespace(parse=lambda kind, text, a, b: text))
        gi = ModuleType("gi")
        gi.repository = repository
        self.modules = {"gi": gi, "gi.repository": repository}

    def run(self, args: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
        assert args[:2] == ["gsettings", "get"], args
        return subprocess.CompletedProcess(args, 0, f"'{self.disk.get((args[2], args[3]), 'default')}'\n", "")


class FirstLoginWaitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.apply, self.engine, self.xfce = vendored("apply"), vendored("engine"), vendored("xfce")
        self.dconf = Dconf()
        for patch in (mock.patch.dict(sys.modules, {**self.dconf.modules, "apply": self.apply}),
                      mock.patch.object(self.apply, "SKIP_SAME", True), mock.patch.object(self.apply, "LIVE", False),
                      mock.patch.object(subprocess, "run", self.dconf.run)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_before_the_desktop_the_settings_wait_for_the_disk_once(self) -> None:
        for number in range(8):
            self.xfce.gset("org.nemo.preferences", f"key-{number}", "true")
        self.assertEqual(0, self.dconf.syncs)
        self.apply.gs_settle()
        self.assertEqual((1, 8), (self.dconf.syncs, len(self.dconf.disk)))
        self.apply.gs_settle()
        self.assertEqual(1, self.dconf.syncs, "nothing was left to wait for")

    def test_gsettings_reads_what_was_written(self) -> None:
        for read in (self.xfce.gget, lambda schema, key: self.apply.run("gsettings", "get", schema, key)):
            for scheme in ("prefer-dark", "prefer-light"):
                self.xfce.gset(*SCHEME, scheme)
                self.assertEqual(f"'{scheme}'", read(*SCHEME))

    def test_in_a_session_every_setting_is_written_before_the_next(self) -> None:
        with mock.patch.object(self.apply, "LIVE", True), mock.patch.object(self.apply, "gs_same", return_value=False):
            for number in range(3):
                self.xfce.gset("org.nemo.preferences", f"key-{number}", "true")
                self.assertEqual((number + 1, {}), (self.dconf.syncs, self.dconf.on_the_way))

    def test_the_first_login_ends_with_the_settings_on_the_disk(self) -> None:
        def run(*_args: object, **_kw: object) -> None:
            self.xfce.gset(*SCHEME, "prefer-dark")
            if broken:
                raise RuntimeError("a part of the look is broken")

        there, away = SimpleNamespace(exists=lambda: True, write_text=mock.Mock()), SimpleNamespace(exists=lambda: False)
        look = {"modules": {}, "variant": "dark", "id": "caramos"}
        for broken in (False, True):
            self.dconf.disk.clear()
            with self.subTest(broken=broken), \
                    mock.patch.multiple(self.engine, FIRST_RUN=there, FIRST_LOOK=there, ACTIVE=away, SYSTEM_LOOK=away,
                                        invited=lambda: False, load_preset=lambda name: look, locked=lambda f: f, run=run):
                if broken:
                    self.assertRaises(RuntimeError, self.engine.first_login)
                else:
                    self.assertTrue(self.engine.first_login())
                self.assertEqual({SCHEME: "prefer-dark"}, self.dconf.disk)


if __name__ == "__main__":
    unittest.main()
