"""The engine: from the question to the person to the end of the package (design 4.6; TC-CONV-01, 02, 05, 08). It runs in a
process of its own against the stand-ins of engines.py; what the stages do in detail has its tests elsewhere."""

from __future__ import annotations

import collections
import dataclasses
import fcntl
import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path

import cuts
import machines
from computer import BRINGS, COMMON, INSTALLED, LOTUS_KEY, OTA, PARTS
from engines import CACHE, CONVERTED, DESKTOP, START, EngineComputer, lock_held, name_of

from caramos_convert import checks, cli, engine, locks, mint_upgrade, texts
from caramos_convert.checks import Problem

HELD = "hold ok config-files"
SNAPSHOT = {"answer": "start", "snapshot": True}
RETRY = {"answer": "retry"}
PACKAGE_DIR = Path(__file__).resolve().parents[1]


class EngineCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-engine-")))
        self.number = 0

    def computer(self, window: dict[str, list] | None = None, **how: object) -> EngineComputer:
        self.number += 1
        return EngineComputer(self.tmp / str(self.number), window=window, **how)

    def answer(self, computer: EngineComputer, **changes: object) -> None:
        """The yes of a terminal: caramos-convert looks, and leaves the offer and the answer."""
        offer = self.look(computer)
        cli.write_status(computer.root, "ask", offer)
        cli.write_answer(computer.root, offer | changes, snapshot=False)
        computer.forget()

    def look(self, computer: EngineComputer) -> dict:
        with unittest.mock.patch.dict(os.environ, computer.environment), unittest.mock.patch(
                "caramos_convert.checks._file_system", lambda _: (1, 10**12)):
            return engine.look(computer.root)

    def assert_converted(self, computer: EngineComputer) -> None:
        states = computer.states()
        self.assertEqual({name: states.get(name) for name in CONVERTED}, dict.fromkeys(CONVERTED, "installed"))
        self.assertIsNone(computer.journal())
        self.assertNotIn("caramos-convert", states)


class QuestionTests(EngineCase):
    def test_yes_to_the_end(self) -> None:
        computer = self.computer()
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)
        self.assertEqual([computer.status().get(key) for key in ("type", "stage", "ok", "code")],
                         ["result", "finish", True, "converted"])
        story = computer.story()
        self.assertEqual([word for word in story if word.startswith("window")], [
            "window opens", "window ready", "window looking", "window offer", "window progress:fetch",
            "window progress:rehearse", "window progress:caramos", "window progress:finish", "window result:converted"])
        self.assertEqual([word for word in story if not word.startswith(("window", "systemd"))],
                         ["look", "fetch", "rehearse", "look", "install", "apt-mark -c", "purge", "update"])

    def test_app_that_cannot_be_installed(self) -> None:
        """The conversion is over: no error, no "Thử lại", no reminder. The last page names the app."""
        computer = self.computer()
        computer.plan(bad={"vlc": "install ok half-configured"})
        self.assertEqual(computer.run(), 0)
        self.assertEqual([(result["code"], result["left_out"]) for result in computer.results()], [("converted", ["vlc"])])
        self.assertIsNone(computer.journal())
        states = computer.states()
        self.assertEqual((states["vlc"], states[DESKTOP]), ("config-files", "installed"))
        self.assertNotIn("caramos-convert", states)
        self.assertIsNone(computer.read(f"/{cli.RESULT}"))
        self.assertEqual(computer.read("/var/log/caramos-convert.log").count("vlc is left out: vlc says no"), 1)

    def test_the_bar_never_goes_back(self) -> None:
        computer = self.computer(fail=1)
        self.assertEqual(computer.run(), 0)
        seen = [note["message"] for note in computer.notes() if note.get("message", {}).get("type") == "progress"]
        self.assertEqual({message["total"] for message in seen}, {100})
        done = [message["done"] for message in seen]
        self.assertEqual(done, sorted(done))

    def test_later_leaves_nothing(self) -> None:
        """Review Focus 2 of the plan. Closing the window is the same answer, also while the engine still looks."""
        for window in ({"offer": [{"answer": "later"}]}, {"offer": ["close"]}, {"looking": ["close"]}):
            with self.subTest(window=window):
                computer = self.computer(window)
                before = computer.tree()
                self.assertEqual(computer.run(), 4)
                after = {name: entry for name, entry in computer.tree().items()
                         if not name.startswith(("run", "var/log"))}
                self.assertEqual(after, before)
                self.assertFalse((computer.root / CACHE.lstrip("/")).exists())
                self.assertNotIn("fetch", computer.story())

    def test_nobody_logged_in_changes_nothing(self) -> None:
        computer = self.computer(at_home=False)
        self.assertEqual(computer.run(), 4)
        self.assertEqual(computer.story(), [])
        self.assertIsNone(computer.journal())
        self.assertFalse((computer.root / CACHE.lstrip("/")).exists())

    def test_check_looks_again(self) -> None:
        computer = self.computer({"offer": [{"answer": "check"}, {"answer": "later"}]}, installed={"vlc": HELD})
        self.assertEqual(computer.run(), 4)
        self.assertEqual([word for word in computer.story() if word in ("look", "window offer", "window looking")],
                         ["window looking", "look", "window offer", "window looking", "look", "window offer"])

    def test_no_start_with_a_problem_that_stops(self) -> None:
        """The window has no such button then. An answer that comes all the same starts nothing."""
        computer = self.computer({"offer": [START, {"answer": "later"}]})
        computer.plan(removes=["cinnamon"])
        self.assertEqual(computer.run(), 4)
        offer = computer.note("window offer")["message"]
        self.assertEqual([problem["code"] for problem in offer["problems"]], ["removes"])
        self.assertNotIn("fetch", computer.story())

    def test_other_lines_are_no_answer(self) -> None:
        lines = ["", "{", "[1]", '{"answer": ["start"]}', '{"answer": "retry"}', "x" * 70_000, json.dumps(START)]
        computer = self.computer({"offer": ["\n".join(lines)]})
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)

    def test_refused_computer(self) -> None:
        computer = self.computer({"result:mate": ["close"]})
        machines.mint(computer.root, "22.3", "MATE")
        self.assertEqual(computer.run(), 3)
        result, = computer.results()
        self.assertEqual((result["ok"], result["code"]), (False, "mate"))
        self.assertIn("MATE", texts.refusal("vi", result["detail"]))
        self.assertNotIn("look", computer.story())

    def test_waits_while_another_program_installs(self) -> None:
        computer = self.computer({"offer": [{"answer": "later"}]})
        # fcntl's lock is one of a process: the engine has to be another one.
        with lock_held(computer.root / locks.DPKG_LOCK, lambda file: fcntl.lockf(file, fcntl.LOCK_EX)):
            child = computer.start()
            computer.until(lambda: "window wait" in computer.story())
            self.assertNotIn("look", computer.story())
            self.assertEqual(computer.status(), {"stage": "look", "type": "wait"})
        self.assertEqual(computer.wait(child), 4)
        self.assertIn("window offer", computer.story())

    def test_asked_by_is_read_once(self) -> None:
        """Somebody else who opens the package during a conversion gets no window with its result."""
        computer = self.computer({"offer": [START], "progress:caramos": ["close"]})
        computer.write("/run/caramos-convert/asked-by", "1000\n")
        computer.plan(slow_install=0.5)
        child = computer.start()
        computer.until(lambda: "install" in computer.story())
        computer.write("/run/caramos-convert/asked-by", "1001\n")
        self.assertEqual(computer.wait(child), 0)
        self.assertEqual((computer.base / "asked").read_text(), "1000\n1000\n")

    def test_stages_only_in_a_unit(self) -> None:
        """By hand on a real computer. Nothing may be touched, so whatever would come next fails the test."""
        never = unittest.mock.Mock(side_effect=AssertionError("it went on"))
        with (
            unittest.mock.patch.dict(os.environ), unittest.mock.patch.object(engine, "Engine", never),
            unittest.mock.patch.object(engine, "start_log", never), unittest.mock.patch.object(cli, "take_lock", never),
            unittest.mock.patch("sys.stderr") as said,
        ):
            os.environ.pop("INVOCATION_ID", None)
            for argv in ([], ["--boot"]):
                self.assertEqual(engine.main(argv, root=Path("/")), 4)
        self.assertIn("caramos-convert.service", "".join(call.args[0] for call in said.write.call_args_list))


class StartTests(EngineCase):
    """From the yes to the first change."""

    def test_changed_machine_is_checked_again(self) -> None:
        """Somebody holds a package while we download: another offer, and nothing is installed without a new yes."""
        computer = self.computer({"offer": [START, {"answer": "later"}]})
        computer.plan(meanwhile={"vlc": HELD})
        self.assertEqual(computer.run(), 4)
        first, second = (computer.note("window offer", number)["message"] for number in (0, 1))
        self.assertIn("vlc", first["adds"])
        self.assertNotIn("vlc", second["adds"])
        self.assertEqual(second["skipped"], ["vlc"])
        self.assertNotIn("install", computer.story())
        self.assertIsNone(computer.journal())
        self.assertFalse((computer.root / CACHE.lstrip("/")).exists())

    def with_a_drive(self, computer: EngineComputer) -> None:
        """binh has their home on a network drive, and lan on the disk."""
        computer.write("/etc/passwd", computer.read("/etc/passwd") + "binh:x:1077:1077::/nethome/binh:/bin/bash\n")
        (computer.root / "nethome/binh").mkdir(parents=True)
        computer.write("/proc/self/mountinfo", "20 1 8:1 / / rw - ext4 /dev/sda1 rw\n21 20 0:5 / /nethome rw - nfs4 server:/x rw\n")

    def test_an_account_that_cannot_be_tried_is_named_first(self) -> None:
        """Seen on 24/12/2026: the conversion went on, and nobody was told that one account had been left out."""
        computer = self.computer({"offer": [START, {"answer": "later"}]})
        look, looks = engine.checks.look, []

        def looked(*args: object, **how: object) -> object:
            # The drive comes while the packages are fetched.
            looks.append(args)
            if len(looks) == 2:
                self.with_a_drive(computer)
            return look(*args, **how)

        with (unittest.mock.patch.object(engine.checks, "look", looked),
              unittest.mock.patch.object(engine.checks.homes, "_from_afar", return_value={})):
            self.assertEqual(computer.run(), 4)
        first, second = (computer.note("window offer", number)["message"]["problems"] for number in (0, 1))
        self.assertEqual(([], [("home-untried", "binh", False)]),
                         (first, [(item["code"], item["detail"], item["stops"]) for item in second]))
        self.assertNotIn("install", computer.story())
        self.assertIsNone(computer.journal())

    def test_what_is_new_about_the_accounts(self) -> None:
        """For somebody who has said yes in a terminal."""
        old = {"type": "offer", "adds": [], "removes": [], "problems": [{"code": "home-untried", "detail": "an", "stops": False}]}
        new = old | {"problems": [{"code": "home-untried", "detail": "an binh", "stops": False}]}
        self.assertEqual("home-untried: binh", engine._difference(old, new))
        self.assertIn("binh", texts.changes("vi", engine._difference(old, new))[0])

    def test_an_account_that_can_be_tried_now_is_named(self) -> None:
        """Its drive came back between the question and the start: the question comes again, and has to say why."""
        new = {"type": "offer", "adds": [], "removes": [], "problems": []}
        old = new | {"problems": [{"code": "home-untried", "detail": "an binh", "stops": False}]}
        self.assertNotEqual(cli.offer_digest(old), cli.offer_digest(new))
        found = engine._difference(old, new)
        for lang in texts.LANGUAGES:
            lines = texts.changes(lang, found)
            self.assertEqual(2, len(lines))
            self.assertIn("binh", lines[1])
            self.assertNotIn("can-try", lines[1])

    def test_no_account_can_be_tried_when_nobody_can(self) -> None:
        """The drive of the last account that could be tried went too. The sentence said that binh can be tried now."""
        old = {"type": "offer", "adds": [], "removes": [],
               "problems": [{"code": "home-untried", "detail": "binh", "stops": False}]}
        new = old | {"problems": [{"code": "home-none", "detail": "drive:an drive:binh", "stops": True}]}
        self.assertEqual("home-none: drive:an drive:binh", engine._difference(old, new))

    def test_another_program_installs_at_the_second_look(self) -> None:
        """The window gets its bar back as soon as that program is done, not with the install."""
        computer = self.computer()
        look, looks, busy = engine.checks.look, [], []

        def looked(*args: object, **how: object) -> object:
            looks.append(args)
            busy.extend([True, True] if len(looks) == 2 else [])
            return look(*args, **how)

        with (unittest.mock.patch.object(engine.checks, "look", looked),
              unittest.mock.patch.object(engine.checks, "busy", lambda _: bool(busy) and busy.pop())):
            self.assertEqual(computer.run(), 0)
        story = [word for word in computer.story() if word.startswith("window")]
        self.assertEqual(story[story.index("window wait"):][:3],
                         ["window wait", "window progress:rehearse", "window progress:caramos"])

    def test_a_source_that_does_not_answer_after_the_yes(self) -> None:
        """The CaramOS PPA is away at the look after the download: the result with "Thử lại", not the same offer again
        and again for as long as the server is away (rev-517-tail S4-4)."""
        address = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"
        for code, detail, ends in (("source", address, True), ("offline", "", True), ("disk", "/", False)):
            with self.subTest(code=code):
                computer = self.computer({"offer": [START, {"answer": "later"}], "result": ["close"]})
                look, looks = engine.checks.look, []

                def looked(*args: object, **how: object) -> object:
                    offer, names = look(*args, **how)
                    looks.append(offer)
                    if len(looks) == 2:
                        offer = dataclasses.replace(offer, problems=(*offer.problems, checks.Problem(code, detail, True)))
                    return offer, names

                with unittest.mock.patch.object(engine.checks, "look", looked):
                    computer.run()
                self.assertEqual(computer.story().count("window offer"), 1 if ends else 2)
                if ends:
                    self.assertEqual(computer.result()["code"], "fetch-failed")
                    self.assertEqual(computer.result()["detail"], f"{code}: {detail}".rstrip(": "))
                    self.assertNotIn("install", computer.story())

    def test_a_release_begins_to_come_out_after_the_yes(self) -> None:
        """The computer is no other one, so there is nothing to ask again: the result says to wait, and nothing begins."""
        waits = checks.Problem("not-out-yet", "caramos-ota", True)
        look = engine.checks.look
        for terminal in (False, True):
            with self.subTest(terminal=terminal):
                computer, looks = self.computer({"offer": [START], "result": ["close"]}), []
                if terminal:
                    self.answer(computer)

                def looked(*args: object, **how: object) -> object:
                    offer, names = look(*args, **how)
                    looks.append(offer)
                    # The terminal has looked before.
                    if len(looks) == (1 if terminal else 2):
                        offer = dataclasses.replace(offer, problems=(waits,))
                    return offer, names

                with unittest.mock.patch.object(engine.checks, "look", looked):
                    self.assertEqual(computer.run(), cli.NOT_OUT_YET)
                self.assertEqual((computer.result()["code"], computer.result()["detail"]), ("not-out-yet", "caramos-ota"))
                self.assertEqual(computer.story().count("window offer"), 0 if terminal else 1)
                self.assertNotIn("install", computer.story())
                self.assertIsNone(computer.journal())

    def test_the_release_that_was_downloaded_is_kept(self) -> None:
        """Before the sources are read once more, here and when a conversion that was cut goes on (test_view has the rest)."""
        said = self.tmp / "said"

        def note(name: str) -> object:
            real = getattr(engine.View, name)

            def noted(view: object, *args: object, **how: object) -> object:
                with open(said, "a", encoding="utf-8") as file:
                    file.write(f"{name}\n")
                return real(view, *args, **how)
            return unittest.mock.patch.object(engine.View, name, noted)

        computer = self.computer()
        with note("keep"), note("update"):
            self.assertTrue(computer.cut("before-apt"))
            self.assertEqual(said.read_text(encoding="utf-8").split(), ["update", "keep", "update"])
            said.unlink()
            self.assertEqual(computer.run(), 0)
        self.assertEqual(said.read_text(encoding="utf-8").split(), ["keep", "update"])
        self.assert_converted(computer)

    def test_yes_to_the_second_offer(self) -> None:
        computer = self.computer({"offer": [START, START]})
        computer.plan(meanwhile={"vlc": HELD})
        self.assertEqual(computer.run(), 0)
        names = computer.note("install")["names"]
        self.assertIn(DESKTOP, names)
        self.assertNotIn("vlc", names)

    def test_new_offer_opens_the_window_again(self) -> None:
        computer = self.computer({"offer": [START, {"answer": "later"}], "progress:fetch": ["close"]})
        computer.plan(meanwhile={"vlc": HELD})
        self.assertEqual(computer.run(), 4)
        self.assertEqual(computer.story().count("window opens"), 2)

    def test_new_offer_that_nobody_can_see(self) -> None:
        """The person has logged out since the yes. The reminder says why nothing happened, and the files are kept."""
        for window, plan, detail in (
            ({"offer": [START], "progress:fetch": ["close"]}, {"meanwhile": {"vlc": HELD}}, "- vlc"),
            ({"offer": [SNAPSHOT], "progress:snapshot": ["close"]}, {}, "Device not found"),
        ):
            with self.subTest(detail=detail):
                computer = self.computer(window, at_home="at first")
                computer.with_timeshift(fails=True)
                computer.plan(**plan)
                self.assertEqual(computer.run(), 4)
                kind, page, _ = cli.reminder_needed(computer.root, self.tmp / "home")
                self.assertEqual((kind, page["code"], page["detail"]), ("result", "stopped", detail))
                self.assertTrue((computer.root / f"{CACHE[1:]}/archives/{DESKTOP}.deb").exists())

    def test_source_that_cannot_move_any_more(self) -> None:
        """A person adds a repository to a file of ours between the second look and the journal."""
        computer = self.computer({"offer": [START, {"answer": "later"}]})
        text = "deb https://fcitx5-lotus.pages.dev/apt/noble noble main\ndeb http://example.org/x noble main\n"
        first = engine.install.begin

        def begin(*args: object) -> object:
            computer.write(f"{PARTS}/fcitx5-lotus.list", text)
            return first(*args)

        with unittest.mock.patch.object(engine.install, "begin", begin):
            self.assertEqual(computer.run(), 4)
        self.assertIsNone(computer.journal())
        self.assertEqual([problem["code"] for problem in computer.note("window offer", 1)["message"]["problems"]],
                         ["source-line"])

    def test_snapshot_first(self) -> None:
        computer = self.computer({"offer": [SNAPSHOT]})
        computer.with_timeshift()
        self.assertEqual(computer.run(), 0)
        story = [word for word in computer.story() if word in ("fetch", "timeshift --create", "install")]
        self.assertEqual(story, ["fetch", "timeshift --create", "install"])
        self.assertIsNotNone(computer.note("window progress:snapshot"))
        self.assertFalse(computer.note("timeshift --create")["journal"])

    def test_snapshot_only_when_it_was_asked_for(self) -> None:
        for answer, ready in ((START, True), (SNAPSHOT, False)):
            computer = self.computer({"offer": [answer]})
            if ready:
                computer.with_timeshift()
            self.assertEqual(computer.run(), 0)
            self.assertNotIn("timeshift --create", computer.story())

    def test_failed_snapshot_is_a_question(self) -> None:
        for window, code, words in (
            ({"ask": [{"answer": "continue"}]}, 0, ["ask:snapshot-failed", "result:converted"]),
            ({"ask": [{"answer": "stop"}]}, 4, ["ask:snapshot-failed", "result:stopped"]),
            # Whoever closes the window here has seen the question.
            ({"ask": ["close"]}, 4, ["ask:snapshot-failed"]),
            # And whoever closed it before has not.
            ({"progress:snapshot": ["close"], "ask": [{"answer": "stop"}]}, 4,
             ["ask:snapshot-failed", "result:stopped"]),
        ):
            with self.subTest(window=window):
                computer = self.computer({"offer": [SNAPSHOT]} | window)
                computer.with_timeshift(fails=True)
                self.assertEqual(computer.run(), code)
                self.assertEqual([word.removeprefix("window ") for word in computer.story()
                                  if word.startswith(("window ask", "window result"))], words)
                if code:
                    self.assertEqual((computer.result()["code"], computer.result()["detail"]),
                                     ("stopped", "Device not found"))
                    self.assertNotIn("install", computer.story())
                    self.assertTrue((computer.root / f"{CACHE[1:]}/archives/vlc.deb").exists())

    def test_retry_after_a_failure(self) -> None:
        """What is there already is not fetched twice, and the person is not asked twice."""
        for plan, code in (({"fetch": 1}, "fetch-failed"), ({"fail": 3}, "undone")):
            with self.subTest(code=code):
                computer = self.computer({"offer": [START], f"result:{code}": [RETRY]})
                computer.plan(**plan)
                self.assertEqual(computer.run(), 0)
                self.assert_converted(computer)
                self.assertEqual([result["code"] for result in computer.results()], [code, "converted"])
                self.assertEqual(computer.story().count("window offer"), 1)

    def test_a_second_failure_has_its_own_reason(self) -> None:
        """The page takes its sentence from these lines: room made after a full disk must not be asked for again."""
        for code, how in (("undone", {"fail": 6}), ("half", {"fail": 9, "leaves": {OTA: "install ok unpacked"}, "stuck": True})):
            with self.subTest(code), unittest.mock.patch.object(engine, "LAST_LINES", collections.deque(maxlen=1000)):
                computer = self.computer({"offer": [START], f"result:{code}": [RETRY, "close"]}, **how)
                computer.run()
                # Each line of the log has its time in front.
                first, second = ({line for line in result["detail"].splitlines() if line[:2] == "20"}
                                 for result in computer.results())
                self.assertTrue(first and second)
                self.assertEqual(set(), first & second)

    def test_retry_of_a_changed_machine_asks_again(self) -> None:
        computer = self.computer({"offer": [START, {"answer": "later"}], "result:undone": [RETRY]}, fail=3,
                                 leaves={"vlc": "install ok installed"})
        self.assertEqual(computer.run(), 4)
        self.assertEqual(computer.story().count("window offer"), 2)

    def test_newer_version_since_the_download(self) -> None:
        """What the second look finds is fetched too, and tried too: nothing goes onto the computer that was not in the copy."""
        first = mint_upgrade.fetch
        for fails, code in ((0, "converted"), (1, "fetch-failed")):
            computer = self.computer({"offer": [START], "result": ["close"]})

            def fetch(view: engine.View, *how: object) -> None:
                again = "fetch" in computer.story()
                first(view, *how)
                if not again:
                    (view.work / "archives/vlc.deb").unlink()
                    computer.plan(fetch=fails)

            with self.subTest(code=code), unittest.mock.patch.object(mint_upgrade, "fetch", fetch):
                self.assertEqual(computer.run(), 4 if fails else 0)
                self.assertEqual(computer.result()["code"], code)
                story = [word for word in computer.story() if word in ("look", "fetch", "rehearse", "install")]
                self.assertEqual(story, ["look", "fetch", "rehearse", "look", "fetch",
                                         *["rehearse", "look", "install"] * (1 - fails)])
                self.assertIsNone(computer.journal())

    def test_the_reason_is_in_the_detail(self) -> None:
        computer = self.computer({"offer": [START], "result": ["close"]})
        computer.plan(fetch=1)
        self.assertEqual(computer.run(), 4)
        self.assertIn("E: Failed to fetch http://ppa.example/vlc.deb", computer.result()["detail"])
        computer = self.computer({"offer": [START], "result": ["close"]}, fail=3)
        self.assertEqual(computer.run(), 4)
        lines = computer.result()["detail"].splitlines()
        self.assertLessEqual(len(lines), 40)
        self.assertIn("E: Sub-process /usr/bin/dpkg returned an error code (1)", "\n".join(lines))
        # The words of `undone` say that the names are there.
        self.assertRegex(lines[-1], "these packages came and stay: none$")

    def test_stage_is_ask_while_it_waits_for_retry(self) -> None:
        """Then opening the package again tries again: its postinst restarts a unit that only asks."""
        computer = self.computer({"offer": [START]}, fail=3)
        child = computer.start()
        computer.until(lambda: computer.status().get("type") == "result")
        self.assertEqual((computer.status()["stage"], computer.status()["code"]), ("ask", "undone"))
        # The postinst of the package, on this computer.
        (computer.root / "run/systemd/system").mkdir(parents=True)
        script = (PACKAGE_DIR / "debian/postinst").read_text(encoding="utf-8").replace("$DPKG_ROOT", str(computer.root))
        (computer.base / "postinst").write_text(script, encoding="utf-8")
        computer.plan(system_update=["activating"])
        subprocess.run(["sh", str(computer.base / "postinst"), "configure", ""], env=computer.environment, check=True)
        self.assertEqual([word for word in computer.story() if word.startswith("systemctl")],
                         ["systemctl daemon-reload", "systemctl --no-block restart caramos-convert.service"])
        os.kill(child, signal.SIGTERM)
        self.assertEqual(computer.wait(child), 4)

    def test_error_of_our_own(self) -> None:
        computer = self.computer({"offer": [START], "result": ["close"]})
        with unittest.mock.patch.object(engine.View, "fetch", side_effect=RuntimeError("no such thing")):
            self.assertEqual(computer.run(), 4)
        self.assertEqual(computer.result()["code"], "internal")
        self.assertIn("RuntimeError: no such thing", computer.read("/var/log/caramos-convert.log"))


class TerminalTests(EngineCase):
    """With answer.json."""

    def test_text_form_survives_its_terminal(self) -> None:
        """Whoever wrote the answer is long gone, and nobody is logged in on the screen."""
        computer = self.computer(at_home=False)
        self.answer(computer)
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)
        self.assertEqual(computer.result()["code"], "converted")
        self.assertFalse((computer.root / cli.ANSWER).exists())
        self.assertEqual([word for word in computer.story() if word.startswith("window")], [])

    def test_answer_for_another_offer_starts_nothing(self) -> None:
        for removes, lines in (([], ["- vlc"]), (["gimp"], ["removes: gimp", "- vlc"])):
            with self.subTest(removes=removes):
                computer = self.computer()
                self.answer(computer)
                computer.packages({"mint-info-cinnamon": INSTALLED, "mint-meta-cinnamon": INSTALLED, "vlc": HELD,
                                   "cinnamon": INSTALLED})
                computer.plan(removes=removes)
                self.assertEqual(computer.run(), 4)
                result = computer.result()
                self.assertEqual((result["code"], result["ok"]), ("stopped", False))
                self.assertEqual(result["detail"].splitlines(), lines)
                self.assertNotIn("fetch", computer.story())

    def test_answer_is_read_once(self) -> None:
        """One that does not fit is gone too: an old yes must not wait for a later start."""
        computer = self.computer()
        self.answer(computer, adds=["something", "else"])
        self.assertEqual(computer.run(), 4)
        self.assertFalse((computer.root / cli.ANSWER).exists())
        for text in ("", "{", "[]", '{"answer": "later"}', '{"answer": "start"}'):
            with self.subTest(text=text):
                computer = self.computer({"offer": [{"answer": "later"}]})
                computer.write(f"/{cli.ANSWER}", text)
                self.assertEqual(computer.run(), 4)
                self.assertFalse((computer.root / cli.ANSWER).exists())
                self.assertIn("window offer", computer.story())

    def test_change_while_it_downloads(self) -> None:
        computer = self.computer()
        self.answer(computer)
        computer.plan(meanwhile={"vlc": HELD})
        self.assertEqual(computer.run(), 4)
        self.assertEqual((computer.result()["code"], computer.result()["detail"]), ("stopped", "- vlc"))
        self.assertNotIn("install", computer.story())

    def test_no_window_for_the_result(self) -> None:
        """The terminal shows it, also when somebody sits in front of the screen."""
        for plan, code in (({}, "converted"), ({"fetch": 1}, "fetch-failed"), ({"fail": 3}, "undone")):
            with self.subTest(code=code):
                computer = self.computer()
                self.answer(computer)
                computer.plan(**plan)
                self.assertEqual(computer.run(), 4 if plan else 0)
                self.assertEqual(computer.result()["code"], code)
                self.assertEqual([word for word in computer.story() if word.startswith("window")], [])


class WorkTests(EngineCase):
    def test_second_engine_shows_status(self) -> None:
        computer = self.computer({"offer": []})
        first = computer.start()
        computer.until(lambda: "window offer" in computer.story())
        before = computer.tree()
        for argv in ([], ["--boot"]):
            with unittest.mock.patch.object(engine, "LOCK_SECONDS", 0.1):
                self.assertEqual(computer.run(*argv), 5)
        self.assertEqual(computer.tree(), before)
        self.assertIn(texts.word("en", "open-elsewhere"), computer.output())
        os.kill(first, signal.SIGTERM)
        self.assertEqual(computer.wait(first), 4)

    def test_sigterm_waits_for_apt(self) -> None:
        """The running apt ends, no other command begins, and the journal lets the next start go on."""
        computer = self.computer()
        computer.plan(slow_install=1)
        child = computer.start()
        computer.until(lambda: "install" in computer.story())
        os.kill(child, signal.SIGTERM)
        self.assertEqual(computer.wait(child), 4)
        self.assertEqual(computer.states()[DESKTOP], "installed")
        self.assertEqual(computer.journal()["stage"], "caramos")
        self.assertEqual([word for word in computer.story() if not word.startswith(("window", "systemd"))][-1], "install")
        computer.plan(slow_install=0)
        self.assertEqual(computer.run("--boot"), 0)
        self.assert_converted(computer)

    def test_sigterm_before_the_first_change(self) -> None:
        for word, plan in (("window offer", {}), ("fetch", {"slow_fetch": 30})):
            with self.subTest(word=word):
                computer = self.computer({"offer": [] if word == "window offer" else [START]})
                computer.plan(**plan)
                child = computer.start()
                computer.until(lambda: word in computer.story())
                start = time.monotonic()
                os.kill(child, signal.SIGTERM)
                self.assertEqual(computer.wait(child), 4)
                self.assertLess(time.monotonic() - start, 5)
                self.assertIsNone(computer.journal())
                self.assertNotIn("install", computer.story())

    def test_closed_window_opens_again_for_the_result(self) -> None:
        for how, code in (({}, 0), ({"fail": 3}, 4), ({"fail": 9, "leaves": {OTA: "install ok unpacked"}, "stuck": True}, 4)):
            with self.subTest(code=code):
                computer = self.computer({"offer": [START], "progress:caramos": ["close"],
                                          "result:undone": ["close"], "result:half": ["close"]}, **how)
                self.assertEqual(computer.run(), code)
                story = [word for word in computer.story() if word.startswith("window")]
                self.assertEqual(story.count("window opens"), 2)
                last = story[story.index("window closes"):]
                self.assertEqual([word.partition(":")[0] for word in last if "progress" not in word][:4],
                                 ["window closes", "window opens", "window ready", "window result"])

    def test_result_that_nobody_can_see_waits(self) -> None:
        """The person has logged out meanwhile. The reminder at the next login shows it."""
        computer = self.computer({"offer": [START], "progress:caramos": ["close"]}, fail=3)
        computer.at_home = "at first"
        self.assertEqual(computer.run(), 4)
        kind, page, _ = cli.reminder_needed(computer.root, self.tmp / "home")
        self.assertEqual((kind, page["code"]), ("result", "undone"))
        # Still there after a start of the unit while nobody is logged in.
        computer.at_home = False
        self.assertEqual(computer.run(), 4)
        self.assertIsNotNone(cli.reminder_needed(computer.root, self.tmp / "home"))
        # The next conversation is about something else.
        computer.at_home = True
        computer.window({"offer": [{"answer": "later"}]})
        self.assertEqual(computer.run(), 4)
        self.assertIsNone(cli.reminder_needed(computer.root, self.tmp / "home"))

    def test_window_that_hangs_holds_nobody_up(self) -> None:
        computer = self.computer({"offer": [START], "progress:caramos": ["hang"]})
        with unittest.mock.patch.object(engine.dialogue, "WRITE_SECONDS", 0.2):
            self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)

    def test_ota_lock_is_held_from_journal_to_purge(self) -> None:
        """And the shutdown is held back. Both also after an install that has to be repaired."""
        for how in ({}, {"fail": 1, "leaves": {OTA: "install ok unpacked", COMMON: "install ok half-configured"}}):
            with self.subTest(how=how):
                computer = self.computer(**how)
                self.assertEqual(computer.run(), 0)
                notes = [note for note in computer.notes() if note["command"][0] in ("apt-get", "apt-mark", "dpkg")]
                words = [note["command"] for note in notes]
                begin = next(number for number, note in enumerate(notes) if note["journal"])
                end = next(number for number, command in enumerate(words) if "--purge" in command)
                self.assertGreater(end - begin, 3)
                for note in notes[begin:end + 1]:
                    self.assertEqual((note["locked"], note["inhibited"]), (True, True), note["command"])
                self.assertEqual((notes[-1]["locked"], notes[-1]["inhibited"]), (False, False), words[-1])
        self.assertEqual(computer.note("systemd-inhibit --what=shutdown:sleep:handle-lid-switch")["command"][-1],
                         "--mode=block")

    def test_begin_has_the_lock(self) -> None:
        """caramos-ota's timers must not come between the journal and the install."""
        computer = self.computer()
        seen = self.tmp / "seen"
        first = engine.install.begin

        def begin(*args: object) -> object:
            with open(computer.root / locks.OTA_LOCK) as file:
                try:
                    fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    seen.touch()
            return first(*args)

        with unittest.mock.patch.object(engine.install, "begin", begin):
            self.assertEqual(computer.run(), 0)
        self.assertTrue(seen.exists())

    def test_begin_has_dpkgs_lock(self) -> None:
        """Nobody installs anything between the comparison with the rehearsal and the journal. After that apt and dpkg of
        the stages take the lock for themselves."""
        computer = self.computer()
        lock = "import fcntl, sys\nfcntl.lockf(open(sys.argv[1], 'a'), fcntl.LOCK_EX | fcntl.LOCK_NB)"
        ask = [sys.executable, "-c", lock, str(computer.root / locks.DPKG_LOCK)]
        first, stage = engine.install.begin, engine.install.stage_caramos

        def asked(name: str, then: Callable) -> Callable:
            def step(*args: object) -> object:
                (self.tmp / name).write_text(str(subprocess.run(ask, stderr=subprocess.DEVNULL, check=False).returncode))
                return then(*args)

            return step

        with (unittest.mock.patch.object(engine.install, "begin", asked("begin", first)),
              unittest.mock.patch.object(engine.install, "stage_caramos", asked("stage", stage))):
            self.assertEqual(computer.run(), 0)
        self.assertEqual([(self.tmp / name).read_text() for name in ("begin", "stage")], ["1", "0"])

    def test_lock_that_another_program_holds(self) -> None:
        """caramos-ota is at work after an earlier try. Nothing begins before it has ended."""
        computer = self.computer()
        with lock_held(computer.root / locks.OTA_LOCK, lambda file: fcntl.flock(file, fcntl.LOCK_EX)):
            with unittest.mock.patch.object(engine, "LOCK_SECONDS", 0.1):
                child = computer.start()
                computer.until(lambda: "window wait" in computer.story())
            self.assertIsNone(computer.journal())
        self.assertEqual(computer.wait(child), 0)
        self.assert_converted(computer)

    def test_works_without_an_inhibitor(self) -> None:
        for text in ("#!/bin/sh\nexit 1\n", "#!/bin/sh\nexec sleep 60\n"):
            computer = self.computer()
            (computer.base / "bin/systemd-inhibit").write_text(text)
            with unittest.mock.patch.object(engine, "INHIBITOR_SECONDS", 0.2):
                self.assertEqual(computer.run(), 0)
            self.assert_converted(computer)

    def cut_in_the_install(self, computer: EngineComputer) -> None:
        self.assertTrue(computer.cut("after-apt"))
        self.assertEqual(computer.journal()["stage"], "caramos")
        computer.forget()

    def test_copy_of_a_computer_has_no_program_at_work(self) -> None:
        """The stand-in for systemd-inhibit goes on for a moment after a cut, and takes its file away at any time."""
        computer = self.computer()
        (computer.base / "inhibited-1").touch()
        names = [{path.name for path in base.iterdir()} for base in (computer.base, computer.copy().base)]
        self.assertEqual(names[0] - names[1], {"inhibited-1"})

    def test_open_again_after_a_cut(self) -> None:
        """The menu entry or "Thử lại" of the reminder: no question any more, only the work and its result."""
        computer = self.computer()
        self.cut_in_the_install(computer)
        computer.write("/var/lib/caramos/converting", json.dumps(computer.journal() | {"starts": 3}))
        child = computer.start(cut_at="before-purge")
        self.assertEqual(computer.wait(child), -signal.SIGKILL)
        self.assertNotIn("window offer", computer.story())
        self.assertIn("window progress:caramos", computer.story())

    def test_retry_counts_from_zero(self) -> None:
        computer = self.computer()
        self.cut_in_the_install(computer)
        computer.write("/var/lib/caramos/converting", json.dumps(computer.journal() | {"starts": 3}))
        self.assertTrue(computer.cut("before-apt"))
        self.assertEqual(computer.journal()["starts"], 0)

    def test_finishes_without_a_window(self) -> None:
        """The yes was given. Somebody who is not logged in now loses nothing."""
        computer = self.computer()
        self.cut_in_the_install(computer)
        computer.at_home = False
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)

    def test_retry_fetches_before_the_stage(self) -> None:
        """After a power cut in the first half minute the files of the view can be empty, and the stage alone never gets
        out of that: the lists are read anew, and what is missing comes, before anything is installed."""
        computer = self.computer()
        self.assertTrue(computer.cut("before-apt"))
        computer.forget()
        for path in (computer.root / CACHE.lstrip("/")).rglob("*"):
            if path.is_file():
                path.write_text("")
        (computer.root / CACHE.lstrip("/") / "archives/vlc.deb").unlink()
        self.assertEqual(computer.run(), 0)
        self.assertEqual([word for word in computer.story() if word in ("look", "fetch", "install")],
                         ["look", "fetch", "install"])
        self.assert_converted(computer)
        self.assert_synced(computer)

    def assert_synced(self, computer: EngineComputer) -> None:
        """What the network brought is on the disk before the install, for the next cut."""
        programs = [note["command"][0] for note in computer.notes() if note["command"][0] == "sync" or name_of(note) == "install"]
        self.assertEqual(programs[:2], ["sync", "apt-get"])
        self.assertEqual(computer.synced(), [f"{computer.root}{CACHE}"])

    def test_retry_without_a_network(self) -> None:
        """It goes on with what is there."""
        computer = self.computer()
        self.cut_in_the_install(computer)
        computer.packages({"mint-info-cinnamon": INSTALLED, "mint-meta-cinnamon": INSTALLED, "cinnamon": INSTALLED,
                           "caramos-convert": INSTALLED})
        computer.plan(fetch=99)
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)
        # The files of the sources have been written anew all the same.
        self.assert_synced(computer)

    def test_retry_after_half(self) -> None:
        computer = self.computer({"offer": [START], "result:half": [RETRY]}, fail=3,
                                 leaves={OTA: "install ok unpacked"}, stuck=True)
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)
        self.assertEqual([result["code"] for result in computer.results()], ["half", "converted"])
        story = [word for word in computer.story() if word in ("look", "fetch", "install", "window result:half")]
        self.assertEqual(story, ["look", "fetch", "look", "install", "install", "window result:half", "look", "fetch",
                                 "install", "install"])
        # Alike: a newer caramos-ota that came out meanwhile is asked for by the install, and has to be in the cache.
        names = {tuple(note["names"]) for note in computer.notes() if name_of(note) in ("fetch", "install")}
        self.assertEqual(len(names), 1, names)
        self.assertLessEqual({DESKTOP, *BRINGS}, set(*names))

    def test_half_has_the_end_of_the_log(self) -> None:
        computer = self.computer({"offer": [START], "result:half": ["close"]}, fail=9,
                                 leaves={OTA: "install ok unpacked"}, stuck=True)
        self.assertEqual(computer.run(), 4)
        detail = computer.result()["detail"].splitlines()
        self.assertIn("E: Sub-process /usr/bin/dpkg returned an error code (1)", "\n".join(detail))
        self.assertIn(detail[-1], computer.read("/var/log/caramos-convert.log"))
        # Nothing holds a shutdown back any more: the page has the button for a restart.
        self.assertFalse(computer.note("window result:half")["inhibited"])

    def test_retry_waits_for_a_running_system_update(self) -> None:
        """caramos-ota may be there after a first try, and its update asks for the lock only when it starts. `activating`
        is its pause between two tries."""
        for states, waits in ((["active", "active", "inactive"], True), (["activating"], False)):
            with self.subTest(states=states):
                computer = self.computer()
                self.cut_in_the_install(computer)
                computer.plan(system_update=states)
                self.assertEqual(computer.run(), 0)
                questions = [note for note in computer.notes() if note["command"][:2] == ["systemctl", "is-active"]]
                self.assertEqual([note["state"] for note in questions], states)
                self.assertEqual({note["locked"] for note in questions}, {True})
                self.assertEqual({note["command"][2] for note in questions}, {"caramos-ota-system-update.service"})
                self.assertEqual("window wait" in computer.story(), waits)

    def test_loads_everything_before_the_end(self) -> None:
        """The purge deletes the modules of the package. The window is another program."""
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from caramos_convert import engine; "
                "print(*sorted(name.partition('.')[2] for name in sys.modules if name.startswith('caramos_convert.')))")
        found = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(PACKAGE_DIR / "src")], capture_output=True,
                               text=True, check=True).stdout.split()
        self.assertEqual({path.stem for path in (PACKAGE_DIR / "src/caramos_convert").glob("*.py")} - set(found),
                         {"__init__", "window"})


class LookTests(EngineCase):
    """engine.look(), which caramos-convert calls in a terminal."""

    def test_offer(self) -> None:
        computer = self.computer()
        offer = self.look(computer)
        self.assertEqual({key: offer[key] for key in ("type", "edition", "release", "upgrade_first", "timeshift",
                                                      "download_bytes", "removes", "problems")},
                         {"type": "offer", "edition": "cinnamon", "release": "22.3", "upgrade_first": False,
                          "timeshift": "missing", "download_bytes": 6000, "removes": [], "problems": []})
        self.assertEqual(sorted(offer["adds"]), sorted(CONVERTED))
        json.dumps(offer)

    def test_refusal_has_the_words_of_support_sh(self) -> None:
        computer = self.computer()
        machines.lmde(computer.root)
        result = self.look(computer)
        self.assertEqual((result["type"], result["ok"], result["code"]), ("result", False, "lmde"))
        self.assertIn("LMDE", texts.refusal("vi", result["detail"]))
        self.assertIn("LMDE", texts.refusal("en", result["detail"]))
        self.assertEqual(cli.result_code(result), 3)

    def test_unfinished_conversion(self) -> None:
        computer = self.computer()
        computer.write("/var/lib/caramos/converting", "{}")
        self.assertEqual(self.look(computer)["code"], "half")

    def test_error_is_a_result(self) -> None:
        computer = self.computer()
        with unittest.mock.patch.object(checks, "look", side_effect=RuntimeError("no such thing")):
            self.assertEqual(self.look(computer)["code"], "internal")

    def test_problems_can_be_written(self) -> None:
        computer = self.computer()
        computer.plan(removes=["cinnamon"])
        problem = Problem("removes", "cinnamon", True)
        self.assertEqual(self.look(computer)["problems"],
                         [{"code": problem.code, "detail": problem.detail, "stops": problem.stops}])
        self.assertTrue(texts.stops(self.look(computer)))


class LogTests(EngineCase):
    def test_details_are_short(self) -> None:
        """The last 40 lines, and of a command that did its work only the first: the reason must not go out of sight."""
        with unittest.mock.patch.object(engine, "LAST_LINES", collections.deque(maxlen=engine.LAST_LINES.maxlen)) as lines:
            logger = logging.Logger("test")
            logger.addHandler(engine.Memory())
            logger.error("apt-get: 100\nE: no\nE: at all")
            for number in range(30):
                logger.info("dpkg-query: 0\nline %s", number)
            self.assertEqual(list(lines)[:4], ["apt-get: 100", "E: no", "E: at all", "dpkg-query: 0"])
            self.assertEqual(len(lines), 33)
            logger.error("x\n" * 50)
            self.assertEqual(len(lines), 40)
        # dpkg names two long paths before the reason.
        cut = engine.short(f"cannot copy extracted data for './{'a' * 200}' to '/{'a' * 200}': failed to write (No space left on device)")
        self.assertLessEqual(len(cut), engine.LINE_LENGTH)
        self.assertTrue(cut.startswith("cannot copy extracted data"))
        self.assertTrue(texts.FULL.search(cut))

    def test_no_password_in_the_log(self) -> None:
        computer = self.computer({"offer": [START], "result": ["close"]}, fail=1)
        computer.write(f"{PARTS}/own.list", "deb https://lan:secret@example.org/x noble main\n")
        self.assertEqual(computer.run(), 0)
        self.assertNotIn("secret", computer.read("/var/log/caramos-convert.log") + computer.output())
        self.assertIn(LOTUS_KEY.rpartition("/")[2], computer.read("/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt"))

    def test_full_disk_is_no_reason_to_stop(self) -> None:
        computer = self.computer()
        (computer.root / "var/log").mkdir(parents=True, exist_ok=True)
        (computer.root / "var/log/caramos-convert.log").symlink_to("/dev/full")
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)


if __name__ == "__main__":
    unittest.main()
