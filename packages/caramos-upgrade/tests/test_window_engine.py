"""engine.py: the upgrade with a window, up to the restart. The window is a small program that answers what the test says; the
stages are those of test_arm.py's computer, without a rehearsal."""

from __future__ import annotations

import json
import sys
import time
import unittest
from unittest import mock

import test_arm
import wayback_standin

from caramos_convert import person
from caramos_upgrade import arm, cli, endings, engine, journal, pages, rehearse, stages

# It answers each message with the next word that the test has for its kind, and writes down what came.
WINDOW = """\
import json, sys
base = sys.argv[1]
answers = json.load(open(base + "/answers"))
print(json.dumps({"type": "ready"}), flush=True)
for line in sys.stdin:
    message = json.loads(line)
    open(base + "/came", "a").write(line)
    key = message["type"] + (":" + message["code"] if message["type"] == "result" else "")
    waiting = answers.get(key) or []
    if waiting:
        word = waiting.pop(0)
        if word == "close":
            break
        print(json.dumps({"answer": word}), flush=True)
"""


class EngineTests(test_arm.ArmTests):
    # The tests of the class above are not run once more.
    for name in [name for name in dir(test_arm.ArmTests) if name.startswith("test_")]:
        locals()[name] = None
    del name

    def setUp(self) -> None:
        super().setUp()
        self.base = self.root.parent
        (self.base / "window.py").write_text(WINDOW, encoding="utf-8")
        self.at_home, self.arch = True, "amd64"
        self.enterContext(mock.patch.object(person, "find", lambda _: person.Person(1000, "lan", {}) if self.at_home else None))
        self.enterContext(mock.patch.object(person, "window_command", lambda *_: [sys.executable, "-I", str(self.base / "window.py"), str(self.base)]))

    def window(self, **answers: list[str]) -> int:
        (self.base / "came").unlink(missing_ok=True)
        (self.base / "answers").write_text(json.dumps({key.replace("_", ":", 1).replace("_", "-"): words for key, words in answers.items()}))
        one = engine.Engine(self.root, None, self.arch)
        code = one.run()
        # The window outlives the engine, and reads what is left.
        process = one.talk._window._process
        process.stdin.close()
        process.wait(10)
        return code

    def came(self) -> list[dict]:
        path = self.base / "came"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def kinds(self) -> list[str]:
        return list(dict.fromkeys(one["type"] + (f":{one['code']}" if one["type"] == "result" else "") for one in self.came()))

    def test_yes_and_restart(self) -> None:
        with mock.patch.object(engine.convert_cli, "_write", wraps=engine.convert_cli._write) as written:
            self.assertEqual(self.window(offer=["start"], result_armed=["restart"]), cli.CAN)
        self.assertEqual(self.kinds(), ["looking", "offer", "progress", "result:armed"])
        # What it found about the programs and accounts of this computer is for root, and for the person at the window.
        self.assertEqual({call.args[2] for call in written.call_args_list if call.args[0] == self.root / engine.STATUS}, {0o600})
        offer = next(one for one in self.came() if one["type"] == "offer")
        self.assertTrue(offer["can"])
        self.assertEqual(offer["edition"], "cinnamon")
        shown = [one["done"] for one in self.came() if one["type"] == "progress"]
        self.assertEqual(shown, sorted(shown))
        self.assertTrue(arm.is_armed(self.root))
        self.assertEqual(self.computer.calls("systemctl"), ["systemctl --no-block reboot"])

    def told(self) -> dict | None:
        path = self.root / endings.RESULT
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def test_what_the_next_login_says(self) -> None:
        """While it prepares, that it was not finished; ready, how long it takes; and nothing when all was said here."""
        during = []

        def trial(*_: object, **__: object) -> rehearse.Result:
            during.append(self.told()["code"])
            return rehearse.Result(["room"], {})

        with mock.patch.object(rehearse, "run", trial):
            self.window(offer=["start"], result_rehearsal=["close"])
        self.assertEqual((during, self.told()), (["gone"], None))
        self.window(offer=["start"], result_armed=["close"])
        self.assertEqual((self.told()["code"], self.told()["minutes"]), ("armed", 15))

    def test_later_and_a_closed_window(self) -> None:
        for answer in ("later", "close"):
            self.assertEqual(self.window(offer=[answer]), cli.CAN)
            self.assertIsNone(journal.read(self.root))
            self.assertFalse(self.computer.view().work.exists())

    def test_armed_and_not_restarted(self) -> None:
        """The next start upgrades, whenever it comes; the window can be opened again to call it off."""
        self.window(offer=["start"], result_armed=["close"])
        self.assertTrue(arm.is_armed(self.root))
        self.window(result_armed=["disarm"])
        self.assertEqual(self.kinds(), ["result:armed", "result:disarmed"])
        self.assertFalse(arm.is_armed(self.root))
        self.assertIsNone(journal.read(self.root))
        self.assertEqual(self.computer.calls("systemctl"), [])

    def test_the_offer_is_closed(self) -> None:
        """Nobody is asked for a yes that the site takes back, and a look at the sources is spared."""
        (self.base / "closed").touch()
        self.window(result_closed=["close"])
        self.assertEqual(self.kinds(), ["looking", "result:closed"])

    def test_the_offer_is_closed_on_a_pupils_computer(self) -> None:
        """It is never invited: its administrator has to put it on the list, and the page says how."""
        (self.base / "closed").touch()
        with mock.patch.object(cli, "is_pupil", return_value=True):
            self.window(result_closed=["close"])
        closed = next(one for one in self.came() if one.get("code") == "closed")
        self.assertEqual(closed["detail"], "pupil")
        for lang in ("vi", "en"):
            shown = pages.result(lang, closed)
            self.assertIn("sudo caramos-ota --upgrade-offer on", shown.body)
            self.assertNotEqual(shown.title, pages.word(lang, "closed-title"))

    def test_stop(self) -> None:
        def trial(*_: object, say: object, **__: object) -> rehearse.Result:
            for done in range(200):
                say(done, 200)
                time.sleep(0.02)
            raise AssertionError("nobody stopped it")

        with mock.patch.object(rehearse, "run", trial):
            self.window(offer=["start"], progress=["stop"], result_stopped=["close"])
        self.assertEqual(self.kinds()[-1], "result:stopped")
        self.assertIsNone(journal.read(self.root))

    def test_a_trial_that_failed_and_another_try(self) -> None:
        results = [rehearse.Result(["login cinnamon.desktop"]), rehearse.Result([])]
        with mock.patch.object(rehearse, "run", lambda *_, **__: results.pop(0)):
            self.window(offer=["start", "start"], result_rehearsal=["retry"], result_armed=["later"])
        failed = next(one for one in self.came() if one.get("code") == "rehearsal")
        self.assertEqual(failed["report"]["lines"], ["login cinnamon.desktop"])
        self.assertTrue(arm.is_armed(self.root))

    def test_nobody_is_there_at_the_end(self) -> None:
        """Then the next login tells it."""
        def make(*_: object) -> None:
            self.at_home = False
            raise wayback_standin.WayBackFailed("copy", "no room")

        with mock.patch.object(wayback_standin, "make", make), mock.patch.object(engine.Dialogue, "closed", property(lambda _: not self.at_home or _._window is None)):
            self.assertEqual(self.window(offer=["start"]), cli.CANNOT)
        told = self.computer.told()
        self.assertEqual((told["code"], told["detail"], "report" in told), ("snapshot-failed", "no room", False))

    def test_another_offer(self) -> None:
        """What goes is not what the person has read, and they read it again."""
        examine, looks = stages.checks.examine, []

        def later(*args: object) -> object:
            found = examine(*args)
            looks.append(1)
            if len(looks) > 1:
                found.off = [*found.off, "https://x.example.org"]
            return found

        with mock.patch.object(stages.checks, "examine", later):
            self.window(offer=["start", "later"])
        offers = [one for one in self.came() if one["type"] == "offer"]
        self.assertEqual([one["code"] for one in offers], ["", "other-offer"])
        self.assertEqual([one["different"] for one in offers], [{}, {"off": ["https://x.example.org"]}])
        self.assertEqual(self.trials, 0)
        self.assertIsNone(journal.read(self.root))

    def test_a_computer_that_cannot_go(self) -> None:
        self.arch = "arm64"
        self.assertEqual(self.window(result_arch=["close"]), cli.CANNOT)
        self.assertEqual(self.kinds(), ["looking", "result:arch"])

    def test_under_way(self) -> None:
        """After three starts the computer asks, and does nothing by itself any more."""
        for starts, by_itself in ((1, True), (3, False)):
            journal.write(self.root, journal.Journal(journal.OFFLINE, "cinnamon", ["x"], [], {}, starts=starts))
            self.assertEqual(self.window(result_half=["close"]), cli.RUNNING)
            self.assertEqual([one["by_itself"] for one in self.came() if one.get("code") == "half"], [by_itself])

    def test_the_last_page_says_what_was_found(self) -> None:
        """How long it takes, what the trial run has noted, which way back there is; also when it is opened again."""
        self.window(offer=["start"], result_armed=["close"])
        self.window(result_armed=["close"])
        [armed] = [one for one in self.came() if one.get("code") == "armed"]
        self.assertEqual((armed["report"]["numbers"], armed["way"]["kind"]), ({"upgrade": 60}, "copy"))
        self.assertIn("replaced", journal.read(self.root).told)

    def test_three_starts_and_once_more(self) -> None:
        journal.write(self.root, journal.Journal(journal.OFFLINE, "cinnamon", ["x"], [], {}, starts=3))
        (self.root / wayback_standin.FOLDER).mkdir(parents=True)
        self.assertEqual(self.window(result_half=["retry"]), cli.CAN)
        [half] = [one for one in self.came() if one.get("code") == "half"]
        self.assertEqual((half["by_itself"], half["way"]["kind"]), (False, "copy"))
        self.assertEqual((journal.read(self.root).starts, self.computer.calls("systemctl")), (0, ["systemctl --no-block reboot"]))

    def test_once_more_without_a_network(self) -> None:
        """A file is gone from the disk. The page says what is the matter, and then the question is there again."""
        journal.write(self.root, journal.Journal(journal.OFFLINE, "cinnamon", ["x"], [], {}, starts=3, files={"x_1_all.deb": [1, "sha256", "0"]}))
        self.assertEqual(self.window(result_half=["retry", "close"], result_fetch_offline=["retry"]), cli.RUNNING)
        self.assertEqual([one.get("code") or one["type"] for one in self.came()], ["half", "looking", "fetch-offline", "half"])
        self.assertEqual((journal.read(self.root).starts, self.computer.calls("systemctl")), (3, []))

    def test_a_file_that_nobody_has_any_more(self) -> None:
        """The page does not send anybody to look at the network, and has the way back."""
        journal.write(self.root, journal.Journal(journal.OFFLINE, "cinnamon", ["x"], [], {}, starts=3, files={"x_1_all.deb": [1, "sha256", "0"]}))
        (self.root / wayback_standin.FOLDER).mkdir(parents=True)
        words = "E: Failed to fetch https://x/x_1_all.deb  404  Not Found [IP: 1.2.3.4 443]"
        with mock.patch.object(cli.UpgradeView, "bring_again", lambda _view, _files, wrong: (wrong, words)):
            self.assertEqual(self.window(result_half=["retry"], result_lost_files=["close"]), cli.RUNNING)
        last = self.came()[-1]
        self.assertEqual((last["code"], last["way"]["kind"], journal.read(self.root).starts), ("lost-files", "copy", 3))

    def test_a_closed_window_comes_back(self) -> None:
        """Whoever starts the program again while it works gets its window, and no second program."""
        shown = []

        def trial(*_: object, say: object, **__: object) -> rehearse.Result:
            talk = engines[0].talk
            for number in range(200):
                say(number, 200)
                if number == 5:
                    talk._window._process.kill()
                    while not talk.closed:
                        time.sleep(0.01)
                    say(6, 200)
                    shown.append(talk.closed)
                    (self.root / cli.RUN).mkdir(parents=True, exist_ok=True)
                    (self.root / cli.SHOW).touch()
            shown.append(talk.closed)
            return rehearse.Result([], {"upgrade": 60})

        engines, real = [], engine.Engine
        with mock.patch.object(rehearse, "run", trial), \
                mock.patch.object(engine, "Engine", lambda *args: engines.append(real(*args)) or engines[0]):
            self.window(offer=["start"], result_armed=["later"])
        self.assertEqual(shown, [True, False])

    def test_no_sleep_while_it_works(self) -> None:
        self.window(offer=["start"], result_armed=["later"])
        [asked] = self.computer.calls("systemd-inhibit")
        self.assertIn("--what=sleep:handle-lid-switch", asked)

    def test_every_word_has_a_text(self) -> None:
        for code in ("upgraded", "half", "changed", "damaged", "weak", "room", "interrupted", "other-update", "closed", "no-way-back", "snapshot-failed",
                     "other-offer", "busy", "stopped", "internal"):
            self.assertIn(code, endings.ENDS["vi"])


if __name__ == "__main__":
    unittest.main()
