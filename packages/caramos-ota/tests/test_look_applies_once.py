"""CaramOS Looks applies a change by itself once, also for an account whose wallpaper was changed outside it."""

import json
import types
import unittest
from unittest import mock

from test_look_bar_sizes import download, engine, of_window


class AppliesOnce(unittest.TestCase):
    def applies(self, hand):
        """How many times the engine runs after one move of the apps' size in the CaramOS look."""
        timers, runs = [], []
        glib = types.SimpleNamespace(timeout_add=lambda _ms, call: timers.append(call) or len(timers),
                                     source_remove=lambda _id: None, idle_add=lambda _call: None)
        window = of_window("_changed", "_schedule_auto", "_new_since", "_missing_sets", "_waits_for_button", "_auto_apply",
                           "_needs_apply", "_apply", "_check_hand", "_kept", "_data",
                           GLib=glib, json=json, autodark=types.SimpleNamespace(settings=lambda _conf: None), XFCE=False,
                           SLOT_INFO={slot: (slot,) for slot in engine.HAND}, tr=lambda text: text, listing=",".join)
        preset, window.mods = engine.load_preset("caramos"), engine.load_modules()
        window.presets = {"caramos": preset}
        window.state = {"preset": "caramos", "variant": "light", "modules": json.loads(json.dumps(preset["modules"])),
                        "edited": False}
        window._sel = lambda: engine.resolve(window.mods, window.state["modules"], "light")
        window.applied = {"preset": "caramos", "variant": "light", "modules": window._sel()}
        window._active_record, window._initial_state = lambda: window.applied, lambda: {"edited": False}
        window.locked = window.applying = window.auto_applying = False
        window.keep_timer = window.auto_timer = 0
        window.hand = {}
        for name in ("_refresh_sidebar", "_sync_buttons", "_rerender", "_applied_toast", "_ask_keep"):
            setattr(window, name, lambda *_args: None)
        window._dirty_text = lambda: ""
        window.hand_banner = window.file_banner = window.status = window.sidebar = mock.MagicMock()

        def run_engine(_args, data, _status, done):
            runs.append(json.loads(data))
            done(0, "")
        window._run_engine = run_engine
        with mock.patch.object(engine, "by_hand", lambda: hand), mock.patch.object(download, "here", return_value=True):
            window._check_hand()
            window.state["modules"]["taskbar"]["apps_icon"] = 48
            window._changed()
            while timers and len(runs) < 5:
                timers.pop()()
        self.assertEqual(48, runs[0]["modules"]["taskbar"]["apps_icon"])
        return len(runs)

    def test_one_move_of_a_slider_is_one_apply(self):
        self.assertEqual(1, self.applies({}))

    def test_also_with_a_wallpaper_changed_by_hand(self):
        self.assertEqual(1, self.applies({"wallpaper": "file:///home/me/me.jpg"}))


if __name__ == "__main__":
    unittest.main()
