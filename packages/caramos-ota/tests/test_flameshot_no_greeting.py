"""Flameshot starts without its English "Hello, I'm here!" next to the tray: etc/xdg/flameshot/flameshot.ini.

CaramOS starts Flameshot at login and again when the icon theme changes (caramos-tray-refresh --icons: Dark mode,
CaramOS Looks); Flameshot 12.1 greeted at each start. Qt reads /etc/xdg/flameshot/flameshot.ini under the user's own
~/.config/flameshot/flameshot.ini, so a user who turns the message on in Flameshot's settings still gets it."""

from __future__ import annotations

import configparser
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
DEFAULTS = ROOT / "etc/xdg/flameshot/flameshot.ini"
# recognizedGeneralOptions in src/utils/confighandler.cpp of Flameshot 13.3.0, the one of Ubuntu 26.04. Its own answer to a file:
# `QT_QPA_PLATFORM=offscreen flameshot config --check`. The one of 24.04 (12.1.0) has another list, without showAbortNotification.
KNOWN = set("""
allowMultipleGuiInstances antialiasingPinZoom autoCloseIdleDaemon buttons checkForUpdates contrastOpacity contrastUiColor
copyOnDoubleClick copyPathAfterSave copyURLAfterUpload disabledGrimWarning disabledTrayIcon drawCircleCounterSize drawColor
drawFontSize drawMarkerSize drawPixelateSize drawRectangleSize drawThickness filenamePattern fontFamily
historyConfirmationToDelete ignoreUpdateToVersion insecurePixelate jpegQuality keepOpenAppLauncher
predefinedColorPaletteLarge reverseArrow saveAfterCopy saveAsFileExtension saveLastRegion savePath savePathFixed
showAbortNotification showDesktopNotification showHelp showMagnifier showQuitPrompt showSelectionGeometry
showSelectionGeometryHideTime showSidePanelButton showStartupLaunchMessage squareMagnifier startupLaunch uiColor uiLanguage
undoLimit uploadClientSecret uploadHistoryMax uploadWithoutConfirmation useGrimAdapter useJpgForClipboard userColors
""".split())


class FlameshotNoGreetingTests(unittest.TestCase):
    def test_the_greeting_is_off_for_every_account(self) -> None:
        ini = configparser.ConfigParser(comment_prefixes=(";",), interpolation=None)
        ini.optionxform = str  # Qt's keys are case-sensitive: Flameshot's option is showStartupLaunchMessage
        ini.read(DEFAULTS, encoding="utf-8")
        # No English "Screenshot aborted." after Esc either: Flameshot 13.3 has no catalog with that text.
        self.assertEqual({"General": {"showStartupLaunchMessage": "false", "showAbortNotification": "false"}},
                         {name: dict(ini[name]) for name in ini.sections()})

    def test_the_flameshot_of_this_release_knows_every_key(self) -> None:
        """With one key that it does not know, Flameshot takes no picture for any account."""
        ini = configparser.ConfigParser(comment_prefixes=(";",), interpolation=None)
        ini.optionxform = str
        ini.read(DEFAULTS, encoding="utf-8")
        self.assertEqual(set(), set(ini["General"]) - KNOWN)

    def test_only_qt_comments(self) -> None:
        # Comments as Qt's INI reader knows them, lines that start with ";" (checked: Flameshot then greets no more).
        for line in DEFAULTS.read_text(encoding="utf-8").splitlines():
            self.assertFalse(line.startswith("#"), line)

    def test_the_package_installs_it_where_qt_looks(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("etc/xdg/flameshot/flameshot.ini etc/xdg/flameshot/", install)


if __name__ == "__main__":
    unittest.main()
