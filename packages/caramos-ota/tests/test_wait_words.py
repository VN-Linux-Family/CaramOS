"""What `caramos-ota` says on the command line when an update waits: one right sentence for each reason, in Vietnamese and
in English."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "usr/lib/python3/dist-packages"
sys.path.insert(0, str(DIST))

from caramos_ota import auto_update  # noqa: E402

# Only the automatic update records these; no command ends with one.
ONLY_AUTOMATIC = {auto_update.METERED, auto_update.BATTERY, auto_update.OTA_BUSY, auto_update.FAILED_BEFORE,
                  auto_update.NO_NETWORK, auto_update.TIME_LIMIT, auto_update.GAVE_UP}
MET = [reason for reason in auto_update.REASONS if reason not in ONLY_AUTOMATIC]
STAGES = {"en": "in stages", "vi": "từng nhóm máy"}


@unittest.skipIf(shutil.which("msgfmt") is None, "msgfmt not installed")
class SentenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.locale = Path(folder.name)
        target = cls.locale / "vi/LC_MESSAGES"
        target.mkdir(parents=True)
        subprocess.run(["msgfmt", "-o", str(target / "caramos-ota.mo"), str(ROOT / "po/caramos-ota/vi.po")], check=True)

    def said(self, language: str, code: str) -> list[str]:
        env = dict(os.environ, CARAMOS_OTA_LOCALEDIR=str(self.locale), LANGUAGE=language, LC_ALL="C.UTF-8",
                   PYTHONPATH=str(DIST), PYTHONDONTWRITEBYTECODE="1")
        # LC_ALL=C.UTF-8 would switch gettext off; only Python's own output needs UTF-8.
        env.pop("LC_ALL")
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run([sys.executable, "-c", code], env=env, check=True, capture_output=True,
                              encoding="utf-8").stdout.splitlines()

    def sentences(self, language: str, pairs: list[tuple[str, str]]) -> list[str]:
        return self.said(language, "from caramos_ota.wait_words import sentence\n"
                                   f"for pair in {pairs!r}: print(sentence(*pair))\n")

    def test_every_reason_a_command_can_meet_has_its_own_sentence(self) -> None:
        pairs = [(reason, "") for reason in MET]
        english, vietnamese = self.sentences("en", pairs), self.sentences("vi", pairs)
        for language, said in (("en", english), ("vi", vietnamese)):
            self.assertEqual(len(MET), len(set(said)), said)
            for reason, sentence in zip(MET, said, strict=True):
                with self.subTest(language=language, reason=reason):
                    self.assertTrue(sentence.endswith("."), sentence)
                    # Only a computer whose turn has not come waits for its turn.
                    self.assertEqual(reason == auto_update.ROLLOUT, STAGES[language] in sentence)
                    # There is no button in a terminal.
                    for word in ("Click", "Bấm", "bấm"):
                        self.assertNotIn(word, sentence)
        self.assertFalse(set(english) & set(vietnamese))

    def test_the_detail_names_what_to_do(self) -> None:
        pairs = [("held", "caramos-artwork caramos-settings-common"), ("held", "x; reboot"), ("disk", "/ 900"),
                 ("disk", "/boot 40"), ("disk", "/boot read-only"), ("nonsense", "")]
        two, no_names, space, boot, read_only, unknown = self.sentences("en", pairs)
        for language in ("en", "vi"):
            program, no_names = self.sentences(language, [("half-installed", "2026-12-24 bluez"),
                                                          ("half-installed", "2026-12-24")])
            self.assertIn("sudo apt --fix-broken install", program)
            self.assertIn("sudo apt-get check", no_names)   # dpkg --audit names no program: no sentence about one
            self.assertNotIn("--fix-broken", no_names)
        self.assertIn("sudo apt-mark unhold caramos-artwork caramos-settings-common", two)
        self.assertNotIn("reboot", no_names)
        self.assertIn("1000 MB", space, "the number that the Update Center names (ui._disk_text)")
        self.assertIn("/boot", boot)
        self.assertIn("read-only", read_only)
        self.assertEqual("", unknown)
        self.assertIn("sudo apt-mark unhold caramos-artwork caramos-settings-common", self.sentences("vi", pairs)[0])

    def test_the_self_update_says_why(self) -> None:
        code = ("from unittest import mock\n"
                "from caramos_ota import cli\n"
                "for name in ('finish_interrupted_dpkg', 'broken_packages', 'update_installed_app_center',\n"
                "             'finishing_before_stopping', 'log_info', 'gate'):\n"
                "    mock.patch.object(cli, name, **({'return_value': '1.7.0.2'} if name == 'gate' else\n"
                "                      {'return_value': []} if name == 'broken_packages' else {}),\n"
                "                      **({'new_callable': mock.MagicMock})).start()\n"
                "mock.patch.object(cli, 'repairable_packages', return_value=[]).start()\n"
                "for reason in ('rollout', 'rollout-unreachable', 'held'): cli.self_update_waits('x', reason)\n")
        for language, words in (("en", ("in stages", "could not reach", "on hold")),
                                ("vi", ("từng nhóm máy", "chưa hỏi được", "đang bị khóa"))):
            with self.subTest(language=language):
                said = self.said(language, code)
                self.assertEqual(3, len(said), said)
                for line, word in zip(said, words, strict=True):
                    self.assertNotIn("rollout", line, "a sentence, not a code")
                    self.assertIn("1.7.0.2", line)
                    self.assertIn(word, line)
                self.assertNotIn(words[0], said[1])
                self.assertIn("sudo apt-mark unhold caramos-ota", said[2])


if __name__ == "__main__":
    unittest.main()
