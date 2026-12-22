"""Super+V's menu in the desktop's light or dark (22/12/2026: white in the dark look)."""

import importlib.machinery
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
THEMES = ROOT / "usr/share/caramos-ota/copyq"


def load():
    loader = importlib.machinery.SourceFileLoader("caramos_clipboard", str(ROOT / "usr/bin/caramos-clipboard"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    with mock.patch.dict(os.environ, {"CARAMOS_COPYQ_THEMES": str(THEMES)}):
        loader.exec_module(module)
    return module


class ThemeTest(unittest.TestCase):
    def loaded(self, desktop: str, settings: str | None) -> list[str]:
        """The CaramOS themes given to CopyQ with these settings in copyq.conf."""

        clipboard, calls = load(), []
        with tempfile.TemporaryDirectory() as home:
            if settings is not None:
                (Path(home) / ".config/copyq").mkdir(parents=True)
                (Path(home) / ".config/copyq/copyq.conf").write_text(settings, encoding="utf-8")
            with mock.patch.object(clipboard, "desktop_theme", return_value=desktop), \
                 mock.patch.object(clipboard, "copyq", side_effect=lambda *args, **_: calls.append(args[-1]) or (True, "")):
                clipboard.follow_desktop({"HOME": home})
        return [Path(call.split('"')[1]).stem for call in calls]

    def colours(self, name: str) -> str:
        theme = (THEMES / f"caramos-{name}.ini").read_text(encoding="utf-8")
        return "[Options]\nautostart=true\n\n[Theme]\n" + theme.split("\n", 1)[1]

    def test_the_first_time(self) -> None:
        self.assertEqual(["caramos-dark"], self.loaded("dark", None))
        self.assertEqual(["caramos-light"], self.loaded("light", "[Options]\nautostart=true\n"))

    def test_after_a_switch_of_light_and_dark(self) -> None:
        self.assertEqual(["caramos-light"], self.loaded("light", self.colours("dark")))
        self.assertEqual([], self.loaded("dark", self.colours("dark")))

    def test_a_theme_the_user_picked_stays(self) -> None:
        self.assertEqual([], self.loaded("dark", "[Theme]\nalt_bg=#383838\nbg=#4b4b4b\n"))

    def test_desktop_theme(self) -> None:
        clipboard = load()
        for desktop, answer, wanted in (("X-Cinnamon", "'prefer-dark'", "dark"), ("X-Cinnamon", "'default'", "light"),
                                        ("XFCE", "caramos-dark", "dark"), ("XFCE", "Mint-Y-Aqua", "light"),
                                        ("X-Cinnamon", "", "light")):
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}), \
                 mock.patch.object(clipboard.subprocess, "run", return_value=mock.Mock(stdout=answer + "\n")):
                self.assertEqual(wanted, clipboard.desktop_theme(), (desktop, answer))

    def test_a_caramos_looks_theme_on_xfce(self) -> None:
        """Its name says neither light nor dark (caramos-look-a and -b take turns): the preference it sets does."""

        clipboard = load()
        for preference, wanted in (("'prefer-dark'", "dark"), ("'default'", "light")):
            def run(command, preference=preference, **_kwargs):
                return mock.Mock(stdout=("caramos-look-a" if command[0] == "xfconf-query" else preference) + "\n")

            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "XFCE"}), \
                 mock.patch.object(clipboard.subprocess, "run", side_effect=run):
                self.assertEqual(wanted, clipboard.desktop_theme(), preference)


class PackageTest(unittest.TestCase):
    def test_every_folder_of_caramos_ota_is_in_the_package(self) -> None:
        """copyq/ was in the repository and in no package: Super+V stayed white (22/12/2026)."""

        installed = {line.split()[0] for line in (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
                     if line.strip()}
        for folder in sorted(p for p in (ROOT / "usr/share/caramos-ota").iterdir() if p.is_dir()):
            path = str(folder.relative_to(ROOT))
            with self.subTest(path):
                self.assertTrue(any(line == path or line.startswith(path + "/") for line in installed))


if __name__ == "__main__":
    unittest.main()
