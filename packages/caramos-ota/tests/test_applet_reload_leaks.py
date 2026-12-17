"""CaramOS Looks reloads the panel applets on every change of look: nothing of an old instance may stay behind.

Cinnamon 6.6 takes a removed or reloaded applet off its bar and nothing more. Its menus stay in Main.uiGroup and its
actor (the tooltip's handler on the stage) keeps the whole old applet: Cinnamon grew 15 MB per change of look on a VM
(16/12). The Control Center also made a NetworkManager client of its own per instance, whose Wi-Fi signals then came
during a garbage collection (Gjs-CRITICAL on a real computer just before Cinnamon hung).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
APPLETS = ROOT / "usr/share/caramos-ota/applets"
OURS = ("caramos-control-center@caramos", "caramos-help@caramos", "caramos-printers@caramos")


def method_body(source: str, name: str) -> str:
    match = re.search(rf"\n    {name}\([^)]*\) \{{\n([\s\S]*?)\n    \}}\n", source)
    assert match, name
    return match.group(1)


class AppletReloadLeakTests(unittest.TestCase):
    def test_every_applet_destroys_what_cinnamon_leaves(self) -> None:
        for uuid in OURS:
            with self.subTest(uuid):
                source = (APPLETS / uuid / "applet.js").read_text(encoding="utf-8")
                self.assertIn("const Main = imports.ui.main;", source)
                removed = method_body(source, "on_applet_removed_from_panel")
                self.assertTrue(removed.rstrip().endswith("this._destroyLeftovers();"))
                leftovers = method_body(source, "_destroyLeftovers")
                self.assertIn("[this.menu, this._applet_context_menu]", leftovers)
                self.assertIn("menu.actor.get_parent() !== Main.uiGroup", leftovers)  # never twice
                # The actor only after Cinnamon took it off the bar: it calls remove_actor on it after this method.
                self.assertIn("GLib.idle_add(", leftovers)
                self.assertIn("!gone && !this.actor.get_parent()", leftovers)
                self.assertNotIn("this.menu.destroy();", removed)

    def test_one_network_manager_client_per_cinnamon(self) -> None:
        source = (APPLETS / OURS[0] / "applet.js").read_text(encoding="utf-8")
        self.assertEqual(1, source.count("NM.Client.new_async("))
        shared = re.search(r"\nfunction sharedNMClient\(callback\) \{\n([\s\S]*?)\n\}\n", source)
        self.assertIsNotNone(shared)
        self.assertIn("NM.Client.new_async(", shared.group(1))
        self.assertIn("Main._caramosNM", shared.group(1))
        self.assertIn("SHARED_NM_VERSION", shared.group(1))
        wifi = source.split("class NetworkManagerWifiBackend {", 1)[1].split("\nclass ", 1)[0]
        self.assertIn("sharedNMClient(client => {", wifi)
        dispose = method_body(wifi, "dispose")
        self.assertIn("this._client.disconnect(id)", dispose)
        self.assertNotRegex(dispose, r"_client\.(run_dispose|dispose)\(")  # shared: only its handlers go
        # Answers that come after the applet is gone use the client they came from.
        self.assertNotIn("this._client.activate_connection_finish", wifi)
        self.assertNotIn("this._client.add_and_activate_connection_finish", wifi)


if __name__ == "__main__":
    unittest.main()
