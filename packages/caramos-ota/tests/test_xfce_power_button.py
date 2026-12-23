"""CaramOS Xfce: the power button asks what to do, as on CaramOS Cinnamon (Xfce's own default does nothing)."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ElementTree

import iso_1x

SETTINGS = iso_1x.XFCE / "etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml"


class PowerButtonTests(unittest.TestCase):
    def test_power_button_asks(self) -> None:
        channel = ElementTree.parse(SETTINGS / "xfce4-power-manager.xml").getroot()
        self.assertEqual("xfce4-power-manager", channel.get("name"))
        button = channel.find("./property[@name='xfce4-power-manager']/property[@name='power-button-action']")
        self.assertEqual(("uint", "3"), (button.get("type"), button.get("value")))  # 3: ask (xfpm's XFPM_ASK)


if __name__ == "__main__":
    unittest.main()
