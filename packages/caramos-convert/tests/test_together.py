"""The terminal form of Task 3 with the real engine of Task 4b: from what the engine writes to the words that a person
reads. The engine runs in a process of its own on the computer of engines.py; `systemctl start` of the text form starts
it there. The same for the window: test_window.py, `TogetherTests`."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import cuts
from computer import OTA
from engines import EngineComputer

from caramos_convert import checks, cli, engine, texts

HELD = "hold ok config-files"
VI = {"LANG": "vi_VN.UTF-8"}


class Subprocess:
    """cli's `subprocess`, with `systemctl start` and `restart` of the unit running the real engine on the computer."""

    def __init__(self, computer: EngineComputer) -> None:
        self.computer, self.engines = computer, []

    def run(self, command: list[str], *args: object, **how: object) -> subprocess.CompletedProcess:
        if command in (["systemctl", "start", cli.UNIT], ["systemctl", "--no-block", "restart", cli.UNIT]):
            self.engines.append(self.computer.run())
            return subprocess.CompletedProcess(command, 0)
        return subprocess.run(command, *args, **how)

    def __getattr__(self, name: str) -> object:
        return getattr(subprocess, name)


class TogetherCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-together-")))
        self.number = 0

    def computer(self, window: dict[str, list] | None = None, **how: object) -> EngineComputer:
        self.number += 1
        return EngineComputer(self.tmp / str(self.number), window=window, **how)

    def terminal(self, computer: EngineComputer, *argv: str, typed: str = "") -> tuple[int, str, Subprocess]:
        """`sudo caramos-convert ARGV` in Vietnamese: its exit status, what it printed, and the engines it started."""
        def look(root: Path) -> dict:
            with unittest.mock.patch.object(checks, "_file_system", lambda _: (1, 10**12)):
                return engine.look(root)

        out, runs = io.StringIO(), Subprocess(computer)
        with (unittest.mock.patch.dict(os.environ, computer.environment),
              unittest.mock.patch.object(cli, "subprocess", runs)):
            code = cli.main(list(argv), root=computer.root, look=look, euid=0, env=VI | {"HOME": str(self.tmp)},
                            stdin=io.StringIO(typed), stdout=out)
        return code, out.getvalue(), runs

    def assert_converted(self, computer: EngineComputer) -> None:
        self.assertIsNone(computer.journal())
        self.assertNotIn("caramos-convert", computer.states())
        self.assertEqual(computer.result()["code"], "converted")


class TerminalTests(TogetherCase):
    def test_yes_goes_through_the_answer_file(self) -> None:
        """--yes writes answer.json, the engine reads it, converts without a window, and the terminal says so."""
        computer = self.computer(at_home=False)
        code, said, runs = self.terminal(computer, "--yes")
        self.assertEqual((code, runs.engines), (cli.CONVERTED, [0]), said)
        self.assert_converted(computer)
        self.assertFalse((computer.root / cli.ANSWER).exists())
        self.assertEqual([word for word in computer.story() if word.startswith("window")], [])
        title, body = texts.result("vi", "converted", terminal=True)
        self.assertIn(f"\n{title}\n{body}\n", said)
        self.assertIn(cli.WAY_BACK, said)

    def test_app_that_was_left_out_is_named(self) -> None:
        computer = self.computer(at_home=False)
        computer.plan(bad={"vlc": ""})
        code, said, _ = self.terminal(computer, "--yes")
        self.assertEqual(code, cli.CONVERTED, said)
        self.assertIn("\nRiêng vlc chưa cài được, lúc nào cần thì bạn mở terminal và chạy:\n    sudo apt install vlc\n", said)
        self.assertNotIn(texts.word("vi", "details"), said)

    def test_the_copy_that_the_answer_asks_for(self) -> None:
        """The snapshot flag of answer.json is what the engine does, from --yes and from typed answers alike."""
        for argv, typed, copy in ((["--yes"], "", True), (["--yes", "--no-snapshot"], "", False),
                                  ([], "co\nok\n", True), ([], "k\nc\n", False)):
            with self.subTest(argv=argv, typed=typed):
                computer = self.computer(at_home=False)
                computer.with_timeshift()
                code, said, _ = self.terminal(computer, *argv, typed=typed)
                self.assertEqual(code, cli.CONVERTED, said)
                self.assert_converted(computer)
                self.assertEqual(any(word.startswith("timeshift") for word in computer.story()), copy)

    def test_no_in_a_terminal_starts_no_engine(self) -> None:
        computer = self.computer(at_home=False)
        code, said, runs = self.terminal(computer, typed="k\n")
        self.assertEqual((code, runs.engines), (cli.NOT_FINISHED, []))
        self.assertIn(texts.word("vi", "said-later"), said)
        self.assertFalse((computer.root / cli.ANSWER).exists())

    def test_changed_offer_reads_as_words(self) -> None:
        """A package is held while the engine downloads: the engine stops with the difference, `changed`, and the
        terminal reaches the sentence of a new offer and names the package in words."""
        computer = self.computer(at_home=False)
        computer.plan(meanwhile={"vlc": HELD})
        code, said, runs = self.terminal(computer, "--yes")
        self.assertEqual((code, runs.engines), (cli.NOT_FINISHED, [4]), said)
        result = computer.result()
        self.assertEqual((result["code"], result["detail"], result["changed"]), ("stopped", "- vlc", True))
        self.assertIn(texts.word("vi", "new-offer"), said)
        self.assertIn(texts.word("vi", "change-drop", name="vlc"), said)
        self.assertNotIn("- vlc", said)
        self.assertNotIn("install", computer.story())

    def test_failure_in_a_terminal(self) -> None:
        computer = self.computer(at_home=False)
        computer.plan(fetch=1)
        code, said, _ = self.terminal(computer, "--yes")
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertEqual(computer.result()["code"], "fetch-failed")
        self.assertIn("\n".join(texts.result("vi", "fetch-failed", terminal=True)), said)


class UnfinishedTests(TogetherCase):
    """A conversion that was cut, and the starts of the computer that try to finish it (engine.at_the_start)."""

    def cut_one(self) -> EngineComputer:
        computer = self.computer(fail=99, leaves={OTA: "install ok unpacked"}, stuck=True)
        self.assertTrue(computer.cut("after-apt"))
        computer.at_home = False
        computer.forget()
        return computer

    def test_by_itself_then_stuck(self) -> None:
        """After one start that did not get through, the next start still tries: half-body. After the third, nothing
        tries any more by itself: half-stuck, which says so and names no restart."""
        computer = self.cut_one()
        self.assertEqual(computer.run("--boot"), 4)
        self.assertEqual(computer.journal()["starts"], 1)
        code, said, _ = self.terminal(computer, "--status")
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertIn(texts.word("vi", "half-body-terminal"), said)
        self.assertEqual(cli.reminder_needed(computer.root, self.tmp)[1]["by_itself"], True)
        for _ in (2, 3):
            self.assertEqual(computer.run("--boot"), 4)
        self.assertEqual(computer.journal()["starts"], 3)
        code, said, _ = self.terminal(computer, "--status")
        self.assertIn(texts.word("vi", "half-stuck-terminal"), said)
        self.assertNotIn(texts.word("vi", "half-body-terminal"), said)
        kind, page, _ = cli.reminder_needed(computer.root, self.tmp)
        self.assertEqual((kind, page["code"], page["by_itself"]), ("retry", "half", False))

    def test_terminal_goes_on_and_counts_from_zero(self) -> None:
        """sudo caramos-convert after the third start: the engine goes on without a question. When that try is `half`
        too, the starts count from zero again, and the terminal says that a restart finishes it."""
        computer = self.cut_one()
        computer.write("/var/lib/caramos/converting", json.dumps(computer.journal() | {"starts": 3}))
        code, said, runs = self.terminal(computer)
        self.assertEqual((code, runs.engines), (cli.NOT_FINISHED, [4]), said)
        self.assertIn(texts.word("vi", "goes-on"), said)
        self.assertEqual(computer.journal()["starts"], 0)
        self.assertEqual(computer.result()["code"], "half")
        self.assertIn(texts.word("vi", "half-body-terminal"), said)
        self.assertEqual([word for word in computer.story() if word.startswith("window")], [])

    def test_a_cut_one_finishes_from_the_terminal(self) -> None:
        computer = self.computer()
        self.assertTrue(computer.cut("after-apt"))
        computer.at_home = False
        code, said, _ = self.terminal(computer)
        self.assertEqual(code, cli.CONVERTED, said)
        self.assert_converted(computer)
        self.assertIn(texts.result("vi", "converted", terminal=True)[0], said)


class MenuTests(TogetherCase):
    def test_menu_entry_starts_an_engine_that_asks(self) -> None:
        """"Thử lại" of a window whose engine has gone runs `caramos-convert --window` (window.RETRY): as root it
        restarts the unit, and the new engine asks in a window again."""
        computer = self.computer({"offer": [{"answer": "later"}]})
        code, _, runs = self.terminal(computer, "--window")
        self.assertEqual((code, runs.engines), (cli.CONVERTED, [4]))
        self.assertIn("window offer", computer.story())


if __name__ == "__main__":
    unittest.main()
