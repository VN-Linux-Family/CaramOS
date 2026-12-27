"""The invitation to CaramOS 2 (caramos_ota.upgrade_offer and the Update Center's row): nobody until the site says so, and
then only by a click. The site is always tests/fake_landing.py on 127.0.0.1."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import cli, own_apps, release, rollout, upgrade_look, upgrade_offer
from caramos_ota.constants import EXIT_APT, EXIT_APT_BUSY, EXIT_ERROR, EXIT_LOCK, EXIT_OK, EXIT_PENDING
from caramos_ota_notifier import app, ui
from caramos_ota_notifier import upgrade_offer as window
from computer_1x import caramos_ota_of_1x, on_noble
from caramos_ota_notifier.constants import APT_BUSY, BUSY, CANCELLED, DONE, FAILED, OPENED, PENDING
from fake_landing import MODES, FakeLanding
from gtk4_alone import gtk4

OPEN = {"percent": 100}


def setUpModule() -> None:  # noqa: N802 - unittest's name
    """The notices and the invitation of CaramOS 1.x, by its caramos-ota."""
    on_noble()
    unittest.enterModuleContext(caramos_ota_of_1x())


class Site(unittest.TestCase):
    def setUp(self) -> None:
        self.landing = self.enterContext(FakeLanding())
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings = self.root / "etc/caramos-ota/upgrade.conf"
        self.enterContext(mock.patch.dict(os.environ, {upgrade_offer.URL_ENV: self.landing.offer_url,
                                                       rollout.BUCKET_ENV: "50"}))
        self.enterContext(mock.patch.object(upgrade_offer, "SETTINGS_FILE", self.settings))
        self.enterContext(mock.patch.object(upgrade_offer, "log_info"))
        self.stops: list[str] = []
        self.enterContext(mock.patch.object(upgrade_look, "look", lambda _root: self.stops))

    def write(self, path: str, text: str = "") -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8")

    def invited(self) -> str:
        return upgrade_offer.invitation(root=self.root)


class WhoTests(Site):
    def test_nobody_until_the_site_says_so(self) -> None:
        self.assertEqual("", self.invited())
        upgrade_offer.set_volunteer(True)
        self.assertEqual("", self.invited(), "nor who asked for it")
        self.landing.offer = {"look": True}
        self.assertEqual("", self.invited(), "to look is not to invite")

    def test_the_percentage(self) -> None:
        for percent, who in ((50, ""), (51, "computer"), (100, "computer")):
            with self.subTest(percent):
                self.landing.offer = {"percent": percent}
                self.assertEqual(who, self.invited())

    def test_who_asked_for_it(self) -> None:
        self.landing.offer = {"volunteers": True}
        self.assertEqual("", self.invited())
        upgrade_offer.set_volunteer(True)
        self.assertEqual("computer", self.invited())
        self.assertEqual(0o644, self.settings.stat().st_mode & 0o777)
        upgrade_offer.set_volunteer(False)
        self.assertEqual("", self.invited())

    def test_an_answer_that_cannot_be_used_is_a_no(self) -> None:
        self.landing.offer = OPEN
        with mock.patch.object(upgrade_offer, "TIMEOUT_SECONDS", 0.3), mock.patch.object(upgrade_offer, "TOTAL_SECONDS", 0.5):
            for mode in MODES[1:]:
                with self.subTest(mode):
                    self.landing.mode = mode
                    self.assertEqual("", self.invited())
        self.landing.mode = "ok"
        self.assertEqual("computer", self.invited())
        for offer in ({"percent": True}, {"percent": -1}, {"percent": 101}, {"look": 1}, {"volunteers": "yes"}, {"schema": 2},
                      {"schema": True}, {"to": "3"}):
            with self.subTest(offer):
                self.landing.offer = {**OPEN, **offer}
                self.assertEqual("", self.invited())

    def test_an_earlier_yes_does_not_stay(self) -> None:
        self.landing.offer = OPEN
        self.assertEqual("computer", self.invited())
        self.landing.offer = {}
        self.assertEqual("", self.invited())

    def test_not_when_something_is_in_the_way(self) -> None:
        self.landing.offer, self.stops = OPEN, ["disk"]
        self.assertEqual("", self.invited())

    def test_a_pupil_never(self) -> None:
        """Never invited, and the site is not even asked for that."""
        self.landing.offer = {**OPEN, "volunteers": True}
        upgrade_offer.set_volunteer(True)
        for path, text in ((upgrade_offer.LAB_STATE, '{"role": "student"}'), (upgrade_offer.LAB_STATE, "half of a fi"),
                           (upgrade_offer.VEYON_KEYS / "public/room/key", "")):
            with self.subTest(path=path, text=text):
                self.write(path, text)
                self.assertEqual("", self.invited())
                (self.root / path).unlink()
        self.assertEqual([], self.landing.requests, "it does not even ask")

    def test_a_pupils_computer_by_its_administrator(self) -> None:
        """A lab with Veyon 4.11 goes one computer at a time. A pupil's computer goes as the teacher's does: the site takes
        volunteers and the administrator of this computer has put it on the list. A percentage alone never opens it."""
        self.write(upgrade_offer.LAB_STATE, '{"role": "student", "backend": "veyon"}')
        self.landing.offer = OPEN
        upgrade_offer.set_volunteer(True)
        self.assertFalse(upgrade_offer.is_open(root=self.root), "the percentage invites no lab")
        self.landing.offer = {"volunteers": True}
        upgrade_offer.set_volunteer(False)
        self.assertFalse(upgrade_offer.is_open(root=self.root), "nobody has put it on the list")
        upgrade_offer.set_volunteer(True)
        self.assertTrue(upgrade_offer.is_open(root=self.root))
        self.assertEqual("", self.invited(), "and still no invitation")

    def test_a_lab_only_through_the_teacher_who_asked_for_it(self) -> None:
        self.landing.offer = {**OPEN, "volunteers": True}
        self.write(upgrade_offer.LAB_STATE, '{"role": "teacher", "backend": "veyon"}')
        self.stops = []
        self.assertEqual("", self.invited(), "the percentage invites no lab")
        upgrade_offer.set_volunteer(True)
        self.assertEqual("lab", self.invited())
        self.stops = ["disk"]
        self.assertEqual("", self.invited())
        self.stops = ["epoptes-lab"]
        self.assertEqual("", self.invited(), "CaramOS 2 has no Epoptes")

    def test_not_on_the_way_and_not_after_mints_tool(self) -> None:
        self.landing.offer = OPEN
        for name in ("moved_by_mint", "upgrading"):
            with self.subTest(name), mock.patch.object(upgrade_offer, name, return_value=True):
                self.assertEqual("", self.invited())
        self.assertEqual([], self.landing.requests)

    def test_the_newest_caramos_invites_nobody(self) -> None:
        self.landing.offer = OPEN
        with mock.patch.object(release, "TOOL_VERSION", "2.0.0-0caramos1"):
            self.assertEqual("", self.invited())

    def test_a_computer_without_a_number(self) -> None:
        self.landing.offer = OPEN
        with mock.patch.object(rollout, "bucket", side_effect=rollout.GateError("no card")):
            self.assertEqual("", self.invited())


class CommandTests(Site):
    def run_cli(self, *argv: str, apt_busy: bool = False) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.ExitStack() as stack:
            for name in ("require_root", "init_log", "acquire_lock", "log_info", "verify_repo", "apt_update"):
                stack.enter_context(mock.patch.object(cli, name))
            stack.enter_context(mock.patch.object(cli, "load_state", return_value={}))
            stack.enter_context(mock.patch.object(cli, "detect_caramos", return_value=SimpleNamespace(version="1.7.0.3")))
            stack.enter_context(mock.patch.object(cli.auto_update, "apt_busy", return_value=apt_busy))
            stack.enter_context(mock.patch.object(upgrade_offer, "lab_role", return_value=""))
            stack.enter_context(contextlib.redirect_stdout(said))
            return cli.main(list(argv)), said.getvalue()

    def test_the_setting(self) -> None:
        for word in ("on", "off"):
            self.assertEqual(EXIT_OK, self.run_cli("--upgrade-offer", word)[0])
            self.assertEqual(word == "on", upgrade_offer.volunteers())
        self.assertEqual([], self.landing.requests)

    def test_the_question_of_caramos_upgrade(self) -> None:
        """Right before it gets the restart ready: its own journal is there already, and does not matter."""

        self.assertEqual(EXIT_ERROR, self.run_cli("--upgrade-offer", "ask")[0])
        self.landing.offer = OPEN
        with mock.patch.object(cli, "waits_for_the_upgrade", return_value=True):
            self.assertEqual(EXIT_OK, self.run_cli("--upgrade-offer", "ask")[0])

    def get(self, *, candidate: str | None = "1.0", installs: tuple[str, ...] = ("caramos-upgrade",), removes=frozenset(),
            works: bool = True, apt_busy: bool = False, more: tuple[str, ...] = ()) -> tuple[int, list]:
        simulation = own_apps.Simulation(True, dict.fromkeys(installs, "1"), frozenset(removes))
        with mock.patch.object(own_apps, "candidate_from_ppa", return_value=candidate), \
                mock.patch.object(own_apps, "simulate", return_value=simulation), \
                mock.patch("caramos_ota.apt.package_status", lambda name: ("ii", "1") if name == "firefox" else ("", "")), \
                mock.patch("caramos_ota.apt.install_packages", return_value=works) as install:
            code = self.run_cli("--get-upgrade", *more, apt_busy=apt_busy)[0]
        return code, [call.args[0] for call in install.call_args_list]

    def test_the_program_comes_alone_and_only_for_who_is_invited(self) -> None:
        self.assertEqual((EXIT_PENDING, []), self.get(), "the site says no: nothing went wrong")
        self.landing.offer = OPEN
        self.assertEqual((EXIT_OK, [["caramos-upgrade=1.0"]]), self.get())
        self.assertEqual((EXIT_OK, [["caramos-upgrade=1.0"]]), self.get(installs=("caramos-upgrade", "rsync")))
        self.assertEqual((EXIT_APT, []), self.get(candidate=None), "not in the CaramOS PPA")
        self.assertEqual((EXIT_APT, []), self.get(removes={"x"}))
        self.assertEqual((EXIT_APT, []), self.get(installs=("caramos-upgrade", "firefox")), "an update nobody asked for")
        self.assertEqual(EXIT_APT, self.get(works=False)[0])
        self.assertEqual(EXIT_APT_BUSY, self.get(works=False, apt_busy=True)[0], "the page says who is at work")

    def test_one_password_brings_the_program_and_opens_it(self) -> None:
        """Two password windows came one after the other: for the program, and right after it for its window."""

        self.landing.offer = OPEN
        real, opened = subprocess.run, []

        def run(command, **options):
            if command[0] != "/usr/bin/caramos-upgrade":
                return real(command, **options)
            opened.append(command)
            if isinstance(ended, OSError):
                raise ended
            return subprocess.CompletedProcess(command, ended)

        with mock.patch.object(cli.subprocess, "run", run):
            for ended, code in ((0, EXIT_OK), (1, EXIT_ERROR), (FileNotFoundError(), EXIT_ERROR)):
                with self.subTest(ended=ended):
                    self.assertEqual(code, self.get(more=("--open",))[0])
                    self.assertEqual([["/usr/bin/caramos-upgrade", "--window"]], opened)
                    opened.clear()
            self.assertEqual(EXIT_OK, self.get()[0])
            self.assertEqual(EXIT_APT, self.get(works=False, more=("--open",))[0])
            self.assertEqual([], opened)

    def test_nothing_else_names_the_program(self) -> None:
        """No package of CaramOS brings it, no migration and no script starts it: only a click does. On CaramOS 2 the
        way back opens its window, also by a click (way_back.py), and the program is there already."""

        package = Path(__file__).resolve().parents[1]
        allowed = {"upgrade_offer.py", "upgrade_look.py", "release.py", "cli.py", "app.py", "ui.py", "stats.py", "way_back.py"}
        for folder in ("debian", "usr", "etc"):
            for path in (package / folder).rglob("*"):
                if path.is_file() and not path.is_symlink() and path.suffix not in (".pyc", ".mo") and path.name not in allowed \
                        and path.name != "changelog":
                    self.assertNotIn(b"caramos-upgrade", path.read_bytes(), path)


class WindowTests(Site):
    def controller(self, **more):
        stack = mock.Mock()
        stack.get_visible_child_name.return_value = "no-update"
        self.enterContext(mock.patch.object(app, "build_update_window", return_value=(mock.Mock(), stack)))
        self.pages = {name: self.enterContext(mock.patch.object(app, name)) for name in (
            "build_no_update_page", "build_getting_upgrade_page", "build_upgrade_failed_page", "build_upgrading_page")}
        self.threads: list = []
        self.enterContext(mock.patch.object(app, "threading", SimpleNamespace(
            Lock=threading.Lock, Thread=lambda target, daemon: self.threads.append(target) or mock.Mock())))
        self.enterContext(mock.patch.object(app.auto_update_ui, "held_release", return_value=more.pop("held", "")))
        self.enterContext(mock.patch.object(app.UpdateWindowController, "auto_update_switch", return_value=None))
        glib = mock.Mock()
        glib.idle_add = lambda call, *arguments: call(*arguments)
        return app.UpdateWindowController(mock.Mock(), glib, None, {}, **more)

    def test_the_page_is_as_before_until_the_site_invites(self) -> None:
        controller = self.controller()
        page = self.pages["build_no_update_page"]
        real = upgrade_offer.invitation
        with mock.patch.object(window.offer, "invitation", lambda: real(root=self.root)):
            self.threads.pop()()
            page.assert_called_once()
            self.assertNotIn("on_upgrade", page.call_args.kwargs)
            self.landing.offer = OPEN
            controller._ask_for_offer({})   # noqa: SLF001
        self.assertEqual((controller.open_upgrade, False),
                         (page.call_args.kwargs["on_upgrade"], page.call_args.kwargs["lab"]))

    def test_a_late_answer_replaces_no_other_page(self) -> None:
        controller = self.controller()
        controller.stack.get_visible_child_name.return_value = "checking"
        controller.on_offer({}, "computer")
        self.pages["build_no_update_page"].assert_called_once()

    def test_no_question_while_an_update_is_held(self) -> None:
        self.controller(held="1.7.0.4")
        self.assertEqual([], self.threads)

    def test_a_click_brings_the_program_then_opens_it(self) -> None:
        controller = self.controller()
        self.threads.clear()
        for got, opens in ((DONE, True), (DONE, False), (OPENED, None), (CANCELLED, None), (FAILED, None)):
            with self.subTest(got=got, opens=opens), mock.patch.object(window, "get", return_value=(got, "words")), \
                    mock.patch.object(window, "open_window", return_value=opens) as opened, \
                    mock.patch.object(controller, "close") as close:
                self.pages["build_upgrade_failed_page"].reset_mock()
                controller.open_upgrade()
                opened.assert_not_called()
                self.threads.pop()()
                self.assertEqual(got == DONE, opened.called)
                self.assertEqual(opens is True or got == OPENED, close.called)
                self.assertEqual(not close.called, self.pages["build_upgrade_failed_page"].called)

    def test_the_password_window(self) -> None:
        for code, outcome in ((0, OPENED), (126, CANCELLED), (127, CANCELLED), (EXIT_LOCK, BUSY), (10, APT_BUSY), (EXIT_PENDING, PENDING),
                              (5, FAILED)):
            with self.subTest(code), mock.patch.object(window, "PROGRAM", self.root / "none"):
                run = mock.Mock(return_value=subprocess.CompletedProcess([], code, "said"))
                self.assertEqual((outcome, "said"), window.get(run))
                self.assertEqual(["pkexec", "/usr/bin/caramos-ota", "--get-upgrade", "--open"], run.call_args.args[0])

    def test_an_offer_that_closed_after_the_row_was_drawn(self) -> None:
        """The person clicks, types the password, and the site has closed the offer meanwhile: no fault of the network."""

        with mock.patch.object(ui, "import_gtk", return_value=(mock.Mock(),) * 3), \
                mock.patch.object(ui, "_button", side_effect=lambda _gtk, label, *_more, **_options: label), \
                mock.patch.object(ui, "_status_page") as page:
            ui.build_upgrade_failed_page(PENDING, "", None, None)
            text, buttons = page.call_args.args[4:6]
            self.assertIn("not available for this computer right now", text)
            self.assertNotIn("internet", text)
            self.assertEqual(["Close"], buttons, "another try would only ask for the password again")
            ui.build_upgrade_failed_page(FAILED, "", None, None)
            self.assertIn("internet", page.call_args.args[4])
            self.assertEqual(["Close", "Try again"], page.call_args.args[5])

    def test_no_password_when_the_newest_program_is_here(self) -> None:
        with mock.patch.object(window, "PROGRAM", Path("/bin/true")), \
                mock.patch.object(window.offer, "program_is_ready", return_value=True):
            self.assertEqual((DONE, ""), window.get(mock.Mock(side_effect=AssertionError("asked"))))

    def test_opening(self) -> None:
        started = mock.Mock()
        self.assertTrue(window.open_window(started))
        self.assertEqual(["/usr/bin/caramos-upgrade", "--window"], started.call_args.args[0])
        self.assertFalse(window.open_window(mock.Mock(side_effect=FileNotFoundError)))

    def test_a_mistake_in_the_offer_leaves_the_page(self) -> None:
        with mock.patch.object(window.offer, "invitation", side_effect=RuntimeError("bug")), \
                mock.patch.object(window, "log_info"):
            self.assertEqual("", window.invited())

    @unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "needs a display")
    @gtk4
    def test_the_row(self) -> None:
        pressed: list = []

        def texts(widget) -> list:
            found = [widget.get_title(), widget.get_subtitle()] if hasattr(widget, "get_subtitle") else []
            found += [widget] if type(widget).__name__ == "Button" else []
            child = widget.get_first_child()
            while child is not None:
                found += texts(child)
                child = child.get_next_sibling()
            return found

        def about(page) -> list[str]:
            return [one for one in texts(page) if isinstance(one, str) and "CaramOS 2" in one]

        self.assertEqual([], about(ui.build_no_update_page({}, lambda: None)))
        for lab in (False, True):
            page = ui.build_no_update_page({}, lambda: None, on_upgrade=lambda: pressed.append(True), lab=lab)
            self.assertEqual(lab, any("lab" in one for one in about(page)))
            # A lab goes one computer at a time: nothing moves the whole room.
            self.assertFalse(any("all at once" in one for one in about(page)))
            next(one for one in texts(page) if not isinstance(one, str) and one.get_label() == "View").emit("clicked")
        self.assertEqual([True, True], pressed)


if __name__ == "__main__":
    unittest.main()
