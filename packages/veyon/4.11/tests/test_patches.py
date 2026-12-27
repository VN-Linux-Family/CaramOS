"""The patches of lab-20 (faults 6, 7, 8 and the English buttons), read from debian/patches (`make test-tools`).

What they do on a computer was seen in a lab of two virtual machines (plan-m27/room-20-report.md in the work folder);
these tests keep them in the series and keep their parts together.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

PATCHES = Path(__file__).resolve().parents[1] / "debian/patches"


def patch(name: str) -> str:
    return (PATCHES / name).read_text(encoding="utf-8")


def added(name: str) -> str:
    """The lines a patch adds, without their +."""
    return "\n".join(line[1:] for line in patch(name).splitlines() if line.startswith("+") and not line.startswith("+++"))


class SeriesTests(unittest.TestCase):
    def test_in_the_series_after_the_vietnamese_of_veyon_master(self) -> None:
        series = [line for line in (PATCHES / "series").read_text(encoding="utf-8").splitlines() if line]
        ours = ["1010_a-file-that-is-there-already-keeps-its-name.patch", "1011_messages-as-desktop-notifications.patch",
                "1012_login-types-the-password-for-the-account-shown.patch", "1013_vietnamese-for-qt-s-own-buttons.patch"]
        start = series.index("1009_vietnamese-for-veyon-master.patch") + 1
        self.assertEqual(ours, series[start:start + 4])
        for name in ours:
            with self.subTest(name=name):
                self.assertRegex(patch(name), r"(?m)^Description: .+\n( .+\n)+Author: .+\nForwarded: no\n")


class FileTests(unittest.TestCase):
    def test_a_file_that_is_there_gets_a_free_name(self) -> None:
        """Fault 6: the file was refused, and both computers said it had arrived."""
        text = added("1010_a-file-that-is-there-already-keeps-its-name.patch")
        self.assertIn('QStringLiteral("%1 (%2).%3")', text)
        # All of them in one arg(): one after the other, a "%2" in the file's own name ("a%2Cb.docx") took the number.
        self.assertIn(".arg(base, QString::number(number), suffix)", text)
        self.assertNotIn(".arg(base).arg(", text)
        self.assertIn("free.exists() == false && free.isSymLink() == false", text)
        self.assertIn("OverwriteExistingFile).toBool() == false", text, "overwriting when asked is as before")


class NotificationTests(unittest.TestCase):
    def test_messages_go_to_the_desktop_s_notifications(self) -> None:
        """Fault 7: Qt's balloon on Cinnamon had white text on cream."""
        text = added("1011_messages-as-desktop-notifications.patch")
        self.assertIn('"org.freedesktop.Notifications"', text)
        self.assertIn("Qt${QT_MAJOR_VERSION}::DBus", text, "veyon-core links Qt's D-Bus")
        self.assertIn("if (showDesktopNotification(", text)


class LoginTests(unittest.TestCase):
    def test_only_the_password_for_the_account_shown(self) -> None:
        """Fault 8: the name went into the password box of slick-greeter, the Tab into the choice of the session."""
        text = added("1012_login-types-the-password-for-the-account-shown.patch")
        self.assertIn('"UserLoginKeySequence", "Linux", QStringLiteral("%password%<Return>")', text)
        self.assertIn('sequence == QStringLiteral("%username%<Tab>%password%<Return>")', text,
                      "a computer that has the old default written in its configuration")


class ButtonTests(unittest.TestCase):
    def test_qt_s_buttons_are_in_the_vietnamese_catalog(self) -> None:
        """Yes, No, Cancel and Close were English in every window: Qt has no Vietnamese catalog."""
        text = added("1013_vietnamese-for-qt-s-own-buttons.patch")
        listed = set(re.findall(r'QT_TRANSLATE_NOOP\("(\w+)", "([^"]+)"\)', text))
        translated = set()
        for context, block in re.findall(r"<name>(\w+)</name>\n(.*?)</context>", text, re.S):
            for source, translation in re.findall(r"<source>(.*?)</source>\n\s*<translation>(.*?)</translation>", block):
                self.assertTrue(translation and "unfinished" not in translation, source)
                translated.add((context, source.replace("&amp;", "&")))
        self.assertEqual(listed, translated, "lupdate keeps what the sources list")
        for wanted in (("QPlatformTheme", "&Yes"), ("QPlatformTheme", "&No"), ("QPlatformTheme", "Cancel"),
                       ("QPlatformTheme", "Close"), ("QPlatformTheme", "OK"), ("QGnomeTheme", "&OK"),
                       ("QGnomeTheme", "&Cancel"), ("QGnomeTheme", "&Close")):
            with self.subTest(wanted=wanted):
                self.assertIn(wanted, listed)


if __name__ == "__main__":
    unittest.main()
