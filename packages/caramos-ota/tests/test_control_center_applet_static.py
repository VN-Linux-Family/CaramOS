"""Static safety checks for CaramOS Control Center applet."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
APPLET_DIR = ROOT / "usr/share/caramos-ota/applets/caramos-control-center@caramos"
APPLET_JS = APPLET_DIR / "applet.js"
STYLESHEET = APPLET_DIR / "stylesheet.css"


class ControlCenterAppletStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = APPLET_JS.read_text(encoding="utf-8")
        cls.css = STYLESHEET.read_text(encoding="utf-8")

    def test_javascript_syntax(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        subprocess.run([node, "--check", str(APPLET_JS)], check=True, capture_output=True, text=True)

    def test_the_screenshot_button_runs_what_super_shift_s_runs(self) -> None:
        """caramos-screenshot-area also knows the Flameshot from Flathub; the command flameshot is only Ubuntu's."""
        self.assertIn("screenshot: commandExists('caramos-screenshot-area') ? 'caramos-screenshot-area'\n"
                      "            : commandExists('flameshot') ? 'flameshot gui'", self.source)

    def test_each_slider_writes_its_value(self) -> None:
        # Ticket H-1228: "45%" beside the volume, microphone, brightness and monitor sliders. The slider's setValue
        # does not say value-changed, so every move made by the applet goes through setSliderValue.
        row = re.search(r"function createSliderRow\([^)]*\) \{([\s\S]*?)\n\}\n", self.source)
        self.assertIsNotNone(row)
        body = row.group(1)
        self.assertLess(body.index("row.add_child(slider.actor);"), body.index("row.add_child(valueLabel);"))
        self.assertLess(body.index("row.add_child(valueLabel);"), body.index("row.add_child(detailsButton);"))
        self.assertIn("valueLabel.set_text(percentText(value));", body)
        outside = self.source.replace("    row.slider.setValue(value);\n", "")
        self.assertNotRegex(outside, r"\.slider\.setValue\(")
        self.assertEqual(4, self.source.count("setSliderValue(") - 1)
        self.assertIn(".caramos-cc-slider-value {", self.css)
        self.assertIn(".caramos-cc-popup.caramos-cc-dark .caramos-cc-slider-value,", self.css)

    def test_no_sync_runtime_commands(self) -> None:
        self.assertNotIn("_fallbackNetworkState", self.source)
        self.assertNotIn("spawn_sync", self.source)
        self.assertNotIn("safeCommandOutput", self.source)
        self.assertNotIn("new_for_bus_sync", self.source)

    def test_vpn_state_is_polled_only_while_the_menu_is_open(self) -> None:
        periodic = self.source.split("this._vpnPeriodicRefreshId = Mainloop.timeout_add_seconds", 1)[1].split("});", 1)[0]
        self.assertIn("if (this.menu.isOpen) this._refreshVpnState();", periodic)
        opened = self.source.split("this.menu.connect('open-state-changed'", 1)[1].split("} else {", 1)[0]
        self.assertIn("this._afterOpenAnimation();", opened)
        self.assertIn("this._refreshVpnState();", self._method_body("_afterOpenAnimation"))

    def test_opening_again_soon_starts_no_process(self) -> None:
        # Measured 17/12 on a 2016 laptop (HD 520, 4 GB): every start of nmcli or caramos-ddc forks Cinnamon
        # (330 MB), 20-35 ms of its time each, three of them on every opening of the popup. Asked less than a minute
        # ago, the popup keeps what they said; NetworkManager's signals and the 15 s poll while it is open still
        # refresh the VPN tile, and a change of monitors lists the monitors again at the next opening.
        later = self._method_body("_afterOpenAnimation")
        self.assertIn("if (this._askedLongAgo(this._vpnAskedAt)) this._refreshVpnState();", later)
        self.assertIn("if (this._askedLongAgo(this._ddcAskedAt)) this._refreshDdc();", later)
        self.assertIn("this._vpnAskedAt = GLib.get_monotonic_time();", self._method_body("_queryVpnState"))
        self.assertIn("this._ddcAskedAt = GLib.get_monotonic_time();", self._method_body("_refreshDdc"))
        self.assertIn("OPEN_REFRESH_AGE_US", self._method_body("_askedLongAgo"))
        self.assertIn("const OPEN_REFRESH_AGE_US = 60 * 1000 * 1000;", self.source)
        self.assertIn("Main.layoutManager.connect('monitors-changed', () => { this._ddcAskedAt = 0; })", self.source)
        self.assertIn("Main.layoutManager.disconnect(this._monitorsChangedId);",
                      self._method_body("on_applet_removed_from_panel"))

    def test_popup_is_warmed_while_cinnamon_is_idle(self) -> None:
        # Measured 18/12 on a 2016 laptop (HD 520): the first opening after the applet loaded held Cinnamon 105 to
        # 220 ms, later ones 20 to 50. The popup is mapped once, transparent, below the bar, and hidden again in an
        # idle callback; again after anything that styles every closed popup anew.
        warm = self._method_body("_warmMenuSoon")
        self.assertIn("GLib.idle_add(GLib.PRIORITY_LOW", warm)
        self.assertIn("this.menu.isOpen || actor.visible", warm)
        self.assertLess(warm.index("Main.uiGroup.set_child_below_sibling(actor, panel);"), warm.index("actor.show();"))
        self.assertLess(warm.index("this.menu.setMaxHeight();"), warm.index("actor.show();"))
        self.assertLess(warm.index("actor.opacity = 0;"), warm.index("actor.show();"))
        self.assertLess(warm.index("actor.show();"), warm.index("actor.hide();"))
        self.assertLess(warm.index("actor.hide();"), warm.index("actor.opacity = opacity;"))
        self.assertIn("this._warmMenuSoon();", self._method_body("_updateThemeClasses"))
        self.assertIn("Main.uiGroup.connect('notify::style-class', () => this._warmMenuSoon());", self.source)
        removed = self._method_body("on_applet_removed_from_panel")
        self.assertIn("GLib.source_remove(this._warmMenuId);", removed)
        self.assertIn("Main.uiGroup.disconnect(this._uiGroupStyleSignalId);", removed)

    def test_nothing_slow_before_the_popup_shows(self) -> None:
        # Measured on a 2016 laptop (HD 520): each nmcli/ddcutil start cost Cinnamon ~11 ms, and each move of the
        # key focus onto or off the whole popup ~20 ms (St restyles every actor for :focus), all before the first
        # frame. The open handler and the click now only position the popup and focus its first control.
        opened = self.source.split("this.menu.connect('open-state-changed'", 1)[1].split("} else {", 1)[0]
        clicked = self._method_body("on_applet_clicked")
        for slow in ("_refreshVpnState(", "_refreshDdc(", "this._refresh()"):
            self.assertNotIn(slow, opened)
            self.assertNotIn(slow, clicked)
        later = self._method_body("_afterOpenAnimation")
        for refresh in ("this._refresh();", "this._refreshVpnState();", "this._refreshDdc();"):
            self.assertIn(refresh, later)
        self.assertIn("MENU_ANIMATION_TIME", later)
        self.assertIn("this._focusFirstOnOpen = true;", opened)
        focus = self.source.split("this.menu.actor.grab_key_focus = () => {", 1)[1].split("};", 1)[0]
        self.assertIn("this._focusableControls(this._container)[0]", focus)
        self.assertIn("Clutter.Actor.prototype.grab_key_focus.call(this.menu.actor);", focus)
        self.assertIn("if (this._afterOpenId) Mainloop.source_remove(this._afterOpenId);",
                      self._method_body("on_applet_removed_from_panel"))

    def test_wifi_actions_do_not_pass_secrets(self) -> None:
        self.assertNotRegex(self.source, r"nmcli[^\n]*(?:password|psk)")
        self.assertNotRegex(self.source, r"spawn[^\n]*network\.ssid")
        self.assertIn("network.bestAp.path", self.source)

    def test_session_actions_use_capabilities(self) -> None:
        self.assertIn("GetCapabilities", self.source)
        for capability in (
            "canSwitchUser",
            "canShutdown",
            "canRestart",
            "canSuspend",
            "canHibernate",
            "canLogout",
        ):
            self.assertIn(capability, self.source)

    def _session_capabilities(self, answers: list) -> list[dict]:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        parts = [re.search(r"^const SESSION_CAPABILITIES = .*?;\n", self.source, re.S | re.M),
                 re.search(r"^function sessionCapabilities\(.*?^}\n", self.source, re.S | re.M)]
        self.assertTrue(all(parts), "the applet does not read the answer by its length")
        script = "".join(part.group(0) for part in parts) + (
            f"console.log(JSON.stringify({json.dumps(answers)}.map(sessionCapabilities)));")
        return json.loads(subprocess.run([node, "-e", script], check=True, capture_output=True, text=True).stdout)

    def test_the_answer_of_either_session_manager_is_read_right(self) -> None:
        """cinnamon-session 6.6 (Mint 22.3) answers seven values, 6.8 (Mint 27) eight: suspend-then-hibernate came in
        before suspend, and read by the old places "suspend" was offered as "hibernate" and "log out" was missing."""
        old, new, other = self._session_capabilities([
            [True, True, True, False, True, False, True],
            [True, True, True, False, False, True, False, True],    # as a computer with Mint 27 answered
            [True, True, True, True, True, True, True, True, True],
        ])
        for state in (old, new):
            self.assertEqual({"canSwitchUser": True, "canShutdown": True, "canRestart": True, "canHybridSleep": False,
                              "canSuspend": True, "canHibernate": False, "canLogout": True}, state)
        # An answer nobody knows yet: what every version has kept in its place, and no kind of sleep.
        self.assertEqual({"canSwitchUser": True, "canShutdown": True, "canRestart": True, "canHybridSleep": False,
                          "canSuspend": False, "canHibernate": False, "canLogout": True}, other)

    def test_hibernate_follows_the_computer(self) -> None:
        for answer in ([False, True, True, False, True, True, True], [False, True, True, True, True, True, True, True]):
            self.assertTrue(self._session_capabilities([answer])[0]["canHibernate"])

    def test_backend_cleanup_is_present(self) -> None:
        for backend in (
            "_networkBackend",
            "_wifiBackend",
            "_bluezBackend",
            "_powerBackend",
            "_powerProfilesBackend",
            "_sessionBackend",
        ):
            self.assertRegex(self.source, rf"if \(this\.{backend}\) \{{[\s\S]*?this\.{backend}\.dispose\(\)")

    def test_power_profiles_backend_uses_async_dbus(self) -> None:
        backend = re.search(r"class PowerProfilesBackend \{([\s\S]*?)\n\}\n\nclass SessionBackend", self.source)
        self.assertIsNotNone(backend)
        source = backend.group(1)
        for token in (
            "org.freedesktop.UPower.PowerProfiles",
            "/org/freedesktop/UPower/PowerProfiles",
            "net.hadess.PowerProfiles",
            "/net/hadess/PowerProfiles",
            "Gio.Cancellable",
            "Gio.bus_watch_name",
            "Gio.bus_unwatch_name",
            "Gio.DBusProxy.new_for_bus",
            "g-properties-changed",
            "ActiveProfile",
            "Profiles",
            "PerformanceDegraded",
            "org.freedesktop.DBus.Properties",
        ):
            self.assertIn(token, self.source)
        self.assertNotIn("powerprofilesctl", source)
        self.assertNotIn("new_for_bus_sync", source)
        self.assertNotIn("call_sync", source)

    def test_package_installs_current_applet_into_cinnamon(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        self.assertIn(
            "usr/share/caramos-ota/applets/caramos-control-center@caramos usr/share/cinnamon/applets/",
            install,
        )

    def test_power_mode_tile_and_panel_contract(self) -> None:
        for token in (
            "this._powerModeTile = createSplitTile(",
            "_('Power mode')",
            "_('Performance')",
            "_('Balanced')",
            "_('Power saver')",
            "_toggleInlinePanel(",
            "'power-mode'",
            "_fillPowerModeList",
            "object-select-symbolic",
            "spawnAllowed('powerSettings')",
        ):
            self.assertIn(token, self.source)
        # Dark mode sits next to Night Light; Power mode has its own row and anchors its list there.
        self.assertIn("this._powerRow.add_child(this._powerModeTile.actor)", self.source)
        dark_mode_position = self.source.index("this._displayRow.add_child(this._darkModeTile.actor)")
        night_light_position = self.source.index("this._displayRow.add_child(this._nightLightTile.actor)")
        self.assertLess(dark_mode_position, night_light_position)
        rows = [
            self.source.index(f"container.add_child(this.{row})")
            for row in ("_networkRow", "_connectionsRow", "_displayRow", "_powerRow")
        ]
        self.assertEqual(sorted(rows), rows)
        self.assertRegex(self.source, r"body => this\._fillPowerModeList\(body\),\s*this\._powerRow\s*\)")
        self.assertRegex(
            self.source,
            r"createSplitTile\([\s\S]*?_\('Power mode'\)[\s\S]*?\(\) => this\._openPowerModeOverlay\(\),[\s\S]*?\(\) => this\._openPowerModeOverlay\(\)",
        )
        self.assertRegex(self.source, r"state\.profiles\.forEach\(profile =>")
        self.assertIn("createPowerProfileRow", self.source)
        self.assertNotRegex(self.source, r"profiles:\s*\[['\"]performance")

    def test_power_profile_selection_keeps_parent_popup_open(self) -> None:
        helper = re.search(
            r"function createPowerProfileRow\(iconName, text, selected, onActivate\) \{([\s\S]*?)\n\}",
            self.source,
        )
        self.assertIsNotNone(helper)
        body = helper.group(1)
        self.assertIn("PopupMenu.PopupBaseMenuItem", body)
        self.assertIn("item.connect('activate'", body)
        self.assertIn("item.activate = function (event)", body)
        self.assertIn("this.emit('activate', event, true)", body)
        self.assertNotIn("connect('clicked'", body)

        filler = re.search(
            r"_fillPowerModeList\(body\) \{([\s\S]*?)\n    \}\n\n    _setPowerProfileActive",
            self.source,
        )
        self.assertIsNotNone(filler)
        self.assertIn("createPowerProfileRow(", filler.group(1))

    def test_power_profile_selection_closes_inline_only(self) -> None:
        method = re.search(
            r"_setPowerProfileActive\(profile\) \{([\s\S]*?)\n    \}\n\n    _onPowerProfilesStateChanged",
            self.source,
        )
        self.assertIsNotNone(method)
        body = method.group(1)
        self.assertIn("state.profiles.indexOf(profile) === -1", body)
        self.assertIn("this._inlineFocusTarget = this._powerModeTile.mainButton", body)
        self.assertIn("this._closeInlinePanel('power-profile-selected')", body)
        self.assertIn("profile !== state.activeProfile", body)
        self.assertIn("this._powerProfilesBackend.setActiveProfile(profile)", body)
        self.assertLess(
            body.index("this._closeInlinePanel('power-profile-selected')"),
            body.index("this._powerProfilesBackend.setActiveProfile(profile)"),
        )
        self.assertNotIn("this.menu.close()", body)
        self.assertNotIn("this._closeSubmenus()", body)

    def _method_body(self, name: str) -> str:
        match = re.search(rf"\n    {name}\([^)]*\) \{{([\s\S]*?)\n    \}}\n", self.source)
        self.assertIsNotNone(match, f"method {name} not found")
        return match.group(1)

    def test_every_called_private_method_is_defined(self) -> None:
        called = set(re.findall(r"this\.(_[A-Za-z0-9_]+)\(", self.source))
        defined = set(re.findall(r"^\s+(_[A-Za-z0-9_]+)\s*\([^)]*\)\s*\{", self.source, re.M))
        assigned = set(re.findall(r"this\.(_[A-Za-z0-9_]+)\s*=", self.source))
        self.assertEqual(set(), called - defined - assigned)

    def test_open_inline_lists_keep_focus_when_rebuilt(self) -> None:
        for name in (
            "_fillPowerModeList",
            "_fillWifiList",
            "_fillBluetoothList",
            "_fillVpnList",
            "_fillAudioDeviceList",
            "_onSessionStateChanged",
        ):
            body = self._method_body(name)
            self.assertIn("const restoreFocus = this._parkInlineFocus(", body, name)
            self.assertLess(body.index("this._parkInlineFocus("), body.index("destroy_all_children()"), name)
            self.assertIn("restoreFocus();", body, name)
        first = self._method_body("_focusFirstControl")
        self.assertIn("this._focusableControls(container)[0]", first)
        controls = self._method_body("_focusableControls")
        self.assertIn("stack.unshift(...actor.get_children())", controls)
        park = self._method_body("_parkInlineFocus")
        self.assertIn("body.contains(focus)", park)
        self.assertIn("this._inlineCloseButton || this.menu.actor", park)

    def test_bluetooth_list_refresh_is_coalesced(self) -> None:
        self.assertIn("const BT_LIST_REFRESH_MS = ", self.source)
        body = self._method_body("_scheduleBluetoothListRefresh")
        self.assertIn("if (this._bluetoothRefreshId) return;", body)
        self.assertIn("Mainloop.timeout_add(BT_LIST_REFRESH_MS", body)
        self.assertIn("this._bluetoothListSignature() !== this._bluetoothRenderSignature", body)
        fill = self._method_body("_fillBluetoothList")
        self.assertIn("this._bluetoothRenderSignature = this._bluetoothListSignature();", fill)

    def bluetooth_rows(self, state: dict | None) -> list[str]:
        """The texts of the open Bluetooth list, drawn by the applet's own method with stand-ins for St."""
        node = shutil.which("node")
        if node is None:
            self.skipTest("node is unavailable")
        script = """
            const rows = [];
            const _ = text => text;
            const St = { BoxLayout: class { add_child() {} }, Label: class { constructor(p) { rows.push(p.text); } },
                         Widget: class {} };
            const BT_LIST_LIMIT = 8;
            const createIconRow = (icon, text) => { rows.push(text); return {}; };
            const applet = { _bluezBackend: { snapshot: () => (%s) }, _parkInlineFocus: () => () => {},
                             _bluetoothListSignature: () => '' };
            (function (body) {%s}).call(applet, { destroy_all_children() {}, add_child() {} });
            process.stdout.write(JSON.stringify(rows));
        """ % (json.dumps(state), self._method_body("_fillBluetoothList"))
        result = subprocess.run([node, "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_bluetooth_list_offers_no_search_while_it_is_off(self) -> None:
        device = {"name": "Headphones", "battery": None, "connected": False}

        def state(powered: bool, discovering: bool = False, devices=(device,)) -> dict:
            return {"available": True, "adapter": {"powered": powered, "discovering": discovering}, "devices": devices}

        self.assertEqual(self.bluetooth_rows(state(False)), ["Bluetooth is off", "Bluetooth settings"])
        self.assertEqual(self.bluetooth_rows(state(True)),
                         ["Headphones", "Search for new devices", "Bluetooth settings"])
        self.assertEqual(self.bluetooth_rows(state(True, True, ())),
                         ["Searching for Bluetooth devices…", "No available or connected devices", "Stop searching",
                          "Bluetooth settings"])
        self.assertEqual(self.bluetooth_rows({"available": False, "adapter": None, "devices": []}),
                         ["BlueZ unavailable; open Bluetooth settings", "Bluetooth settings"])

    def test_wifi_list_refresh_is_coalesced(self) -> None:
        # Owner 19/12: the Wi-Fi panel was rebuilt on every NetworkManager change while it scanned
        # (12 times in 8 s on the lab PC, about 31 ms of frozen shell each), so the rows under the
        # pointer were destroyed and clicks went to nothing. Same rule as Bluetooth.
        self.assertIn("const WIFI_LIST_REFRESH_MS = ", self.source)
        changed = self._method_body("_onWifiStateChanged")
        self.assertIn("this._scheduleWifiListRefresh();", changed)
        self.assertNotIn("this._fillWifiList(this._expandedBody)", changed)
        body = self._method_body("_scheduleWifiListRefresh")
        self.assertIn("if (this._wifiRefreshId) return;", body)
        self.assertIn("Mainloop.timeout_add(WIFI_LIST_REFRESH_MS", body)
        self.assertIn("this._wifiListSignature() !== this._wifiRenderSignature", body)
        fill = self._method_body("_fillWifiList")
        self.assertIn("this._wifiRenderSignature = this._wifiListSignature();", fill)
        sig = self._method_body("_wifiListSignature")
        self.assertIn("wifiSignalIcon(network.strength, network.secure)", sig)  # strength by the icon it draws
        # So a row may outlive its network's access points and saved profiles: a click acts on the network
        # as NetworkManager has it now, found again by the key the backend groups it by
        # (test_wifi_click_uses_the_network_as_it_is_now runs it).
        build = re.search(r"\n    _buildNetworks\(device\) \{([\s\S]*?)\n    \}\n", self.source)
        self.assertIsNotNone(build)
        self.assertIn("const key = this._networkKey(ssid, ap.mode, security.key);", build.group(1))
        self.assertRegex(build.group(1), r"grouped\[key\] = \{\s*key,")
        self.assertIn("network.key === shown.key", self._method_body("_currentWifiNetwork"))
        close = self._method_body("_closeInlinePanel")
        self.assertIn("Mainloop.source_remove(this._wifiRefreshId);", close)

    def _wifi_click_runs(self, shown: dict, now: dict | None) -> dict:
        """Runs _currentWifiNetwork and _onWifiNetworkClicked in node on a stand-in for the applet: the row
        drew SHOWN, the backend's snapshot has NOW (None: gone). Returns what the click did."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        methods = []
        for name in ("_currentWifiNetwork", "_onWifiNetworkClicked"):
            match = re.search(rf"\n    {name}\(([^)]*)\) \{{([\s\S]*?)\n    \}}\n", self.source)
            self.assertIsNotNone(match, name)
            methods.append(f"applet.{name} = function ({match.group(1)}) {{{match.group(2)}\n}};")
        script = (
            "const did = { activated: null, drawn: 0, settings: 0, closed: 0 };\n"
            f"const now = {json.dumps(now)};\n"
            "const applet = {\n"
            "  _expandedBody: {},\n"
            "  _wifiBackend: {\n"
            "    snapshot: () => ({ available: true, networks: now ? [now] : [] }),\n"
            "    activate: network => { did.activated = network; return true; },\n"
            "  },\n"
            "  _fillWifiList: () => { did.drawn++; },\n"
            "  _closeInlinePanel: () => { did.closed++; },\n"
            "  _openSettings: () => { did.settings++; },\n"
            "  _setSplitTileState: () => {},\n"
            "};\n"
            + "\n".join(methods)
            + f"\napplet._onWifiNetworkClicked({json.dumps(shown)});\n"
            "process.stdout.write(JSON.stringify(did));\n"
        )
        return json.loads(subprocess.run([node, "-e", script], check=True, capture_output=True, text=True).stdout)

    def test_wifi_click_uses_the_network_as_it_is_now(self) -> None:
        base = {"key": "Nha\u00002\u0000wpa2", "ssid": "Nha", "secure": True, "saved": True, "active": False,
                "connections": ["profile"], "bestAp": {"path": "/ap/1"}}
        # The access point the row was drawn with has gone: the click uses the current one.
        did = self._wifi_click_runs(base, {**base, "bestAp": {"path": "/ap/2"}})
        self.assertEqual("/ap/2", did["activated"]["bestAp"]["path"])
        self.assertEqual(0, did["drawn"])
        # Saved since it was drawn: it connects instead of opening the network settings.
        did = self._wifi_click_runs({**base, "saved": False, "connections": []}, base)
        self.assertEqual(0, did["settings"])
        self.assertEqual(["profile"], did["activated"]["connections"])
        # A double click on a row not connected: NetworkManager marks it active at the first click, before
        # the list is drawn again. The second click draws the list and does not disconnect.
        did = self._wifi_click_runs(base, {**base, "active": True})
        self.assertIsNone(did["activated"])
        self.assertEqual(1, did["drawn"])
        # The reverse: the connection dropped just before a click on its ✓ row: no reconnect.
        did = self._wifi_click_runs({**base, "active": True}, base)
        self.assertIsNone(did["activated"])
        self.assertEqual(1, did["drawn"])
        # Gone: the list as it is now, nothing done.
        did = self._wifi_click_runs(base, None)
        self.assertIsNone(did["activated"])
        self.assertEqual(1, did["drawn"])
        # Another network with the same name (another security) is not taken for it.
        did = self._wifi_click_runs(base, {**base, "key": "Nha\u00002\u0000open", "security": "open"})
        self.assertIsNone(did["activated"])
        self.assertEqual(1, did["drawn"])

    def test_inline_panel_never_makes_the_popup_taller_than_the_screen(self) -> None:
        # Owner 19/12 ("menu cấp 2 rất lag"): the Wi-Fi panel made the popup 1112 px tall on a 1080 px
        # screen (its last rows past the edge), and the Bluetooth list moved the popup up step by step as
        # devices came. The panel's list scrolls inside the room the screen has left, and the popup is
        # placed again once the panel is in.
        body = self._method_body("_openInlinePanel")
        self.assertIn("new St.ScrollView(", body)
        self.assertIn("this._inlineListRoom(", body)
        self.assertIn("max-height: ", body)
        self.assertLess(body.index("fillFn(body);"), body.index("this._positionMenuSurface();"))
        room = self._method_body("_popupRoom")
        self.assertIn("get_work_area_for_monitor(", room)
        self.assertIn("POPUP_EDGE_MARGIN", room)

    def _low_screen_runs(self, kind: str, room: int, wanted: int, panel: int, screen: int = 520) -> dict:
        """Runs _makeRoom and _rowsBack in node: a popup 496 px high, its power button's row on top, eight rows of 56 px
        below (one of them hidden all along), 8 px between them, an open panel PANEL px high, and SCREEN px for the popup."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        methods = []
        for name in ("_makeRoom", "_rowsBack"):
            match = re.search(rf"\n    {name}\(([^)]*)\) \{{([\s\S]*?)\n    \}}\n", self.source)
            self.assertIsNotNone(match, name)
            methods.append(f"applet.{name} = function ({match.group(1)}) {{{match.group(2)}\n}};")
        script = (
            "const INLINE_LIST_MIN_ROOM = 160, global = {ui_scale: 1};\n"
            "class Actor { constructor(o) { this.visible = true; Object.assign(this, o); }\n"
            "  get_preferred_height() { return [this.height, this.height]; }\n"
            "  hide() { this.visible = false; } show() { this.visible = true; }\n"
            "  destroy() { rows.splice(rows.indexOf(this), 1); } }\n"
            "const St = {Widget: Actor};\n"
            "const header = new Actor({height: 40}), panel = new Actor({height: " + str(panel) + ", visible: false});\n"
            "const rows = [header, panel];\n"
            "for (let i = 0; i < 8; i++) rows.push(new Actor({height: 56, visible: i !== 6}));\n"
            "const high = () => rows.filter(r => r.visible).reduce((h, r) => h + r.height + 8, 0);\n"
            "const box = {get_children: () => [...rows], add_child: r => rows.push(r)};\n"
            "const applet = {_container: box, _expandedPanel: panel, _anchorRow: header, _rowsAside: [],\n"
            "  menu: {actor: {get_preferred_height: () => [high(), high()]}},\n"
            "  _brightnessRow: {actor: rows[4]}, _brightnessReady: true};\n"
            + "\n".join(methods) + "\n"
            "const before = high();\n"
            f"const list = applet._makeRoom({json.dumps(kind)}, before, {wanted}, {room}, {screen});\n"
            "panel.show(); const open = high(), seen = rows.map(r => r.visible);\n"
            "panel.hide(); applet._rowsBack();\n"
            "console.log(JSON.stringify({list, grown: open - before, seen, closed: high() - before,\n"
            "  back: rows.map(r => r.visible)}));\n"
        )
        return json.loads(subprocess.run([node, "-e", script], check=True, capture_output=True, text=True).stdout)

    def test_the_power_menu_is_whole_on_a_low_screen(self) -> None:
        # 1280x800 and 1366x768 (24/12): "Suspend" alone could be seen, "Shut down" only after scrolling.
        did = self._low_screen_runs("power", room=-130, wanted=230, panel=300)
        self.assertGreaterEqual(did["list"], 230)
        self.assertEqual(0, did["grown"], "the popup keeps its height, the button its place")
        self.assertEqual([True, True], did["seen"][:2])
        self.assertIn(False, did["seen"][2:8])
        self.assertEqual(0, did["closed"])
        self.assertEqual([True, False] + [True] * 6 + [False, True], did["back"], "a row hidden before stays hidden")

    def test_the_power_menu_of_a_popup_higher_than_the_screen_stays_on_it(self) -> None:
        # 1280x720 at 150 % with large text: the popup is higher than the screen before the menu opens.
        did = self._low_screen_runs("power", room=-190, wanted=230, panel=300, screen=440)
        self.assertEqual(440 - 496, did["grown"], "the popup is as high as the screen allows")
        # Not even all rows make room enough: the list is limited to what is left, and scrolls.
        did = self._low_screen_runs("power", room=-280, wanted=230, panel=300, screen=350)
        self.assertEqual(-280 + 7 * 64, did["list"])
        self.assertLess(did["list"], 230)

    def test_a_list_on_a_low_screen_gets_its_least_room_from_the_last_rows(self) -> None:
        did = self._low_screen_runs("wifi", room=60, wanted=160, panel=300)
        self.assertEqual(60 + 2 * 64, did["list"])
        self.assertEqual(2, did["seen"].count(False) - 1)

    def test_a_high_screen_keeps_every_row(self) -> None:
        for kind in ("power", "wifi"):
            did = self._low_screen_runs(kind, room=400, wanted=230, panel=300)
            self.assertEqual((400, 308), (did["list"], did["grown"]))

    def test_the_second_line_of_a_tile_is_measured_again(self) -> None:
        # Lab 25/12: "K…" for "Không khả dụng", in the 16 px of "Tắt". An actor of Clutter keeps its width until
        # queue_relayout(), and set_text() alone calls that only for a text that has a place on the screen.
        self.assertNotIn("subtitleLabel.set_text(", self.source)
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        helper = re.search(r"\nfunction setTileText\([\s\S]*?\n\}\n", self.source)
        self.assertIsNotNone(helper)
        script = helper.group(0) + (
            "let kept = null, asked = 0;\n"
            "const label = {text: 'Tắt', get_text() { return this.text; }, set_text(t) { this.text = t; },\n"
            "  width() { return kept ??= this.text.length; }, clutter_text: {queue_relayout() { kept = null; asked++; }}};\n"
            "const before = label.width();\n"
            "setTileText(label, 'Không khả dụng'); setTileText(label, 'Không khả dụng');\n"
            "console.log(JSON.stringify([before, label.width(), asked]));\n")
        done = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True).stdout
        self.assertEqual([3, 14, 1], json.loads(done))

    def test_power_profiles_are_shown_in_fixed_order(self) -> None:
        self.assertIn("const POWER_PROFILE_ORDER = ['performance', 'balanced', 'power-saver'];", self.source)
        refresh = re.search(r"class PowerProfilesBackend \{[\s\S]*?\n    _refresh\(\) \{([\s\S]*?)\n    \}\n", self.source)
        self.assertIsNotNone(refresh)
        self.assertIn("POWER_PROFILE_ORDER.indexOf(profile)", refresh.group(1))
        self.assertIn("profiles.sort(", refresh.group(1))

    def test_power_profile_failure_is_shown_on_tile_and_cleared(self) -> None:
        backend = re.search(r"class PowerProfilesBackend \{([\s\S]*?)\n\}\n\nclass SessionBackend", self.source)
        self.assertIsNotNone(backend)
        source = backend.group(1)
        self.assertIn("this._setError(_('Could not change the power mode'))", source)
        self.assertIn("GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, POWER_PROFILE_ERROR_SECONDS", source)
        self.assertRegex(source, r"dispose\(\) \{[\s\S]*?this\._clearErrorTimeout\(\)")
        self.assertIn("_('Change failed')", self._method_body("_onPowerProfilesStateChanged"))

    def test_selectable_rows_put_check_mark_at_trailing_edge(self) -> None:
        for helper_name in ("createPowerProfileRow", "createAudioDeviceRow"):
            helper = re.search(rf"function {helper_name}\([^)]*\) \{{([\s\S]*?)\n\}}", self.source)
            self.assertIsNotNone(helper, helper_name)
            self.assertIn(
                "const row = new St.BoxLayout({ vertical: false, x_expand: true, x_align: Clutter.ActorAlign.FILL });",
                helper.group(1),
                helper_name,
            )

    def test_referenced_style_classes_exist(self) -> None:
        referenced = set(re.findall(r"['\"](caramos-cc-[a-z0-9-]+)", self.source))
        defined = set(re.findall(r"\.((?:caramos-cc-)[a-z0-9-]+)", self.css))
        missing = sorted(referenced - defined)
        self.assertEqual([], missing, f"missing stylesheet classes: {missing}")

    def test_theme_and_focus_contracts_exist(self) -> None:
        for token in (
            "caramos-cc-light",
            "caramos-cc-dark",
            "caramos-cc-high-contrast",
            "Clutter.KEY_Escape",
            "grab_key_focus",
            "accessible_name",
        ):
            self.assertIn(token, self.source + self.css)

    def test_audio_notify_handlers_use_focused_sync(self) -> None:
        output = re.search(r"_readOutput\(\) \{([\s\S]*?)\n    \}\n\n    _readInput", self.source)
        input_ = re.search(r"_readInput\(\) \{([\s\S]*?)\n    \}\n\n    _onStreamAdded", self.source)
        self.assertIsNotNone(output)
        self.assertIsNotNone(input_)
        self.assertNotRegex(output.group(1), r"notify::(?:volume|is-muted)[^\n]*_refresh\(")
        self.assertNotRegex(input_.group(1), r"notify::(?:volume|is-muted)[^\n]*_refresh\(")
        self.assertIn("_scheduleAudioSync", output.group(1))
        self.assertIn("_scheduleAudioSync", input_.group(1))

    def test_audio_drag_has_pending_write_guards(self) -> None:
        for token in (
            "_audioSliderDragging",
            "_outputVolumePending",
            "_inputVolumePending",
            "_syncAudioUi",
            "_outputVolumeApplyId",
            "_inputVolumeApplyId",
        ):
            self.assertIn(token, self.source)
        self.assertRegex(self.source, r"if \(!this\._audioSliderDragging\.output && !this\._outputVolumeApplyId\)")
        self.assertRegex(self.source, r"if \(!this\._audioSliderDragging\.input && !this\._inputVolumeApplyId\)")

    def test_audio_selector_layout_and_close_focus_contracts_exist(self) -> None:
        for token in (
            "caramos-cc-audio-group",
            "caramos-cc-audio-disclosure",
            "detailsButton",
            "this._audioOutputGroup.add_child(this._volumeRow.actor)",
            "this._audioInputGroup.add_child(this._micRow.actor)",
            "this._volumeRow.detailsButton",
            "this._micRow.detailsButton",
            "this._restoreInlineFocus()",
            "button-press-event",
        ):
            self.assertIn(token, self.source + self.css)
        self.assertNotIn("createAudioSelector", self.source)
        self.assertNotIn("caramos-cc-audio-selector", self.source + self.css)
        self.assertIn("_focusFirstControl(body)", self.source)
        self.assertRegex(self.css, r"\.caramos-cc-audio-disclosure:(?:hover|focus|active|insensitive)")
        self.assertRegex(self.css, r"\.caramos-cc-inline-close:(?:hover|focus|active|insensitive)")

    def test_popup_uses_consistent_rounded_corners(self) -> None:
        popup_rule = re.search(
            r"\.menu\.caramos-cc-popup,[\s\S]*?\.menu\.caramos-cc-popup\.bottom,[\s\S]*?\{([^}]*)\}",
            self.css,
        )
        self.assertIsNotNone(popup_rule)
        self.assertIn("border-radius: 28px", popup_rule.group(1))
        for orientation in ("top", "bottom", "left", "right"):
            self.assertIn(f".menu.caramos-cc-popup.{orientation}", self.css)
        self.assertRegex(
            self.css,
            r"\.caramos-cc-popup \.popup-menu-content\s*\{[^}]*border-radius: 28px",
        )
        self.assertRegex(
            self.css,
            r"\.caramos-cc-popup-box\s*\{[^}]*border-radius: 28px",
        )
        self.assertNotIn("caramos-cc-boxpointer", self.source + self.css)

    def test_focusable_controls_do_not_show_focus_outline(self) -> None:
        focus_rule = re.search(
            r"\.caramos-cc-battery-pill:focus,[\s\S]*?\.caramos-cc-list-row:focus\s*\{([^}]*)\}",
            self.css,
        )
        self.assertIsNotNone(focus_rule)
        self.assertIn("outline: none", focus_rule.group(1))
        self.assertIn("box-shadow: none", focus_rule.group(1))
        for style_class in (
            "caramos-cc-battery-pill",
            "caramos-cc-round-button",
            "caramos-cc-slider-icon-button",
            "caramos-cc-audio-disclosure",
            "caramos-cc-simple-tile",
            "caramos-cc-split-main",
            "caramos-cc-split-arrow",
            "caramos-cc-inline-close",
            "caramos-cc-overlay-close",
            "caramos-cc-list-row",
        ):
            self.assertIn(f".{style_class}:focus", focus_rule.group(0))
        self.assertNotRegex(self.css, r"outline:\s*[1-9][0-9]*px")

    def test_inline_close_debug_is_opt_in_and_bounded(self) -> None:
        for token in (
            ".caramos-cc-debug",
            "const DEBUG_LIMIT = 240",
            "GLib.file_test(DEBUG_MARKER, GLib.FileTest.EXISTS)",
            "global.log(`[caramos-cc-debug:",
            "this._installMenuDebug()",
            "manager-capture",
            "manager-focus",
            "manager-close",
            "inline-x-press",
            "inline-x-clicked",
            "inline-x-release-after",
            "inline-close-before-destroy",
            "inline-focus-restore-start",
        ):
            self.assertIn(token, self.source)
        self.assertNotRegex(self.source, r"ccDebug\([^\n]*(?:ssid|password|deviceName)")

    def test_inline_close_button_traces_normal_click_flow(self) -> None:
        inline = re.search(
            r"_openInlinePanel\(kind, iconName, title, fillFn, anchorRow\) \{([\s\S]*?)\n    \}\n\n    _applyDim",
            self.source,
        )
        self.assertIsNotNone(inline)
        close = re.search(
            r"const closeBtn = new St\.Button\(\{ style_class: 'caramos-cc-inline-close'[\s\S]*?head\.add_child\(closeBtn\);",
            inline.group(1),
        )
        self.assertIsNotNone(close)
        self.assertIn("this._closeInlinePanel('inline-x-click')", close.group(0))
        self.assertIn("closeBtn.connect_after('button-release-event'", close.group(0))
        self.assertIn("event.get_button() === Clutter.BUTTON_PRIMARY", close.group(0))
        self.assertIn("primary ? Clutter.EVENT_STOP : Clutter.EVENT_PROPAGATE", close.group(0))

        close_method = re.search(
            r"_closeInlinePanel\(reason = 'unknown'\) \{([\s\S]*?)\n    \}\n\n    _updateThemeClassesOnce",
            self.source,
        )
        self.assertIsNotNone(close_method)
        close_body = close_method.group(1)
        self.assertIn("this._restoreInlineFocus()", close_body)
        self.assertLess(close_body.index("this._restoreInlineFocus()"), close_body.index("this._expandedPanel.destroy_all_children()"))
        self.assertNotIn("this.menu.close()", close_body)
        self.assertIn("closeBtn.connect('clicked', () => this._closeOverlay())", self.source)

    def test_vpn_settings_open_the_connection_editor(self) -> None:
        # The OpenConnect VPN editor builds an NmaCertChooser from libnma, which `cinnamon-settings network` has not
        # loaded: its + > OpenConnect showed "không thể tải trình chỉnh sửa kết nối VPN" (log: "Invalid object type
        # 'NmaCertChooser'", 8/12/2026). nm-connection-editor loads every VPN editor, as in the Xfce Control Center.
        # Wi-Fi and wired settings stay in cinnamon-settings network.
        self.assertIn(
            "vpnSettings: commandExists('nm-connection-editor') ? 'nm-connection-editor' : 'cinnamon-settings network',",
            self.source,
        )
        self.assertIn("networkSettings: 'cinnamon-settings network',", self.source)
        for method, call in (("_fillVpnList", "spawnAllowed('vpnSettings')"), ("_toggleVpn", "this._openSettings('vpnSettings')")):
            body = re.search(r"\n    %s\([^)]*\) \{([\s\S]*?)\n    \}\n" % method, self.source)
            self.assertIsNotNone(body, method)
            self.assertIn(call, body.group(1), method)
            self.assertNotIn("networkSettings", body.group(1), method)
        for method in ("_fillWifiList", "_fillEthernetList"):
            body = re.search(r"\n    %s\([^)]*\) \{([\s\S]*?)\n    \}\n" % method, self.source)
            self.assertIsNotNone(body, method)
            self.assertIn("spawnAllowed('networkSettings')", body.group(1), method)

    def test_audio_selection_stays_open_and_settings_closes_menu(self) -> None:
        audio = re.search(r"_fillAudioDeviceList\(body, type\) \{([\s\S]*?)\n    \}\n\n    _applyStreamVolume", self.source)
        self.assertIsNotNone(audio)
        self.assertIn("Mainloop.idle_add", self.source)
        self.assertIn("_audioDeviceRefreshIds", self.source)
        self.assertIn("createAudioDeviceRow", self.source)
        self.assertIn("PopupMenu.PopupBaseMenuItem", self.source)
        self.assertRegex(self.source, r"item\.activate = function \(event\) \{[\s\S]*?this\.emit\('activate', event, true\)")
        self.assertIn("soundSettings: 'cinnamon-settings sound'", self.source)
        self.assertIn("this.menu.close()", audio.group(1))
        self.assertIn("spawnAllowed('soundSettings')", audio.group(1))
        self.assertIn("caramos-cc-audio-pointer-selection", self.source + self.css)
        self.assertNotIn("this._closeInlinePanel();\n            spawnArgvAsync(['cinnamon-settings', 'sound'])", audio.group(1))
        self.assertRegex(self.css, r"\.caramos-cc-list-row\.caramos-cc-audio-pointer-selection:focus")
        self.assertRegex(self.css, r"\.caramos-cc-overlay-close:(?:hover|focus|active|insensitive)")


if __name__ == "__main__":
    unittest.main()
