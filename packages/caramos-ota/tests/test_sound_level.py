"""caramos-sound-level: sound comes out at the level the volume slider shows, also after a start with the speakers on
HDMI or USB (PipeWire kept the level but played at 100 % until it changed once). Run with pactl and sleep replaced by
fakes that write down how they were called."""

from __future__ import annotations

import configparser
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
HELPER = ROOT / "usr/share/caramos-ota/sound/caramos-sound-level"
UNIT = ROOT / "usr/lib/systemd/user/caramos-sound-level.service"

SINKS = (
    "46\talsa_output.pci-0000_00_1f.3.hdmi-stereo\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n"
    "52\tbluez_output.00_11_22_33_44_55.1\tPipeWire\ts16le 2ch 48000Hz\tIDLE\n"
    "57\talsa_output.usb-Generic_USB_Audio-00.analog-stereo\tPipeWire\ts16le 2ch 48000Hz\tIDLE\n"
)

# What pactl get-sink-volume says (LC_ALL=C): output 46 is balanced to the right.
LEVELS = {
    "46": "Volume: front-left: 30000 /  46% / -20.33 dB,   front-right: 34000 /  52% / -17.05 dB\n        balance 0.12\n",
    "57": "Volume: front-left: 32768 /  50% / -18.06 dB,   front-right: 32768 /  50% / -18.06 dB\n        balance 0.00\n",
}
EXACT = {"46": ["30000", "34000"], "57": ["32768", "32768"]}

# A fake pactl: "subscribe" prints the events, "list sinks short" the outputs, "get-sink-volume" their levels; every
# call is written down with its LC_ALL.
FAKE_PACTL = """#!/usr/bin/env python3
import json, os, sys
open(os.environ["CALLS"], "a").write(json.dumps({"args": sys.argv[1:], "lc_all": os.environ.get("LC_ALL")}) + "\\n")
if sys.argv[1:] == ["subscribe"]:
    sys.stdout.write(open(os.environ["EVENTS"]).read())
elif sys.argv[1:] == ["list", "sinks", "short"]:
    sys.stdout.write(os.environ["SINKS"])
elif sys.argv[1] == "get-sink-volume":
    levels = json.loads(os.environ["LEVELS"])
    if sys.argv[2] not in levels:
        sys.exit("Failed to get sink information: No such entity")
    sys.stdout.write(levels[sys.argv[2]])
"""


def unit_file(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser


class SoundLevelHelperTests(unittest.TestCase):
    def run_helper(self, events: list[str], *, with_pactl: bool = True,
                   sinks: str = SINKS) -> tuple[subprocess.CompletedProcess, list[dict]]:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            calls = Path(tmp) / "calls.jsonl"
            events_file = Path(tmp) / "events"
            events_file.write_text("".join(line + "\n" for line in events), encoding="utf-8")
            (bin_dir / "sleep").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            (bin_dir / "sleep").chmod(0o755)
            if with_pactl:
                (bin_dir / "pactl").write_text(FAKE_PACTL, encoding="utf-8")
                (bin_dir / "pactl").chmod(0o755)
                path = f"{bin_dir}:{os.environ['PATH']}"
            else:
                path = str(bin_dir)
            env = dict(os.environ, PATH=path, CALLS=str(calls), EVENTS=str(events_file), SINKS=sinks,
                       LEVELS=json.dumps(LEVELS), LC_ALL="vi_VN.UTF-8")
            result = subprocess.run(["/bin/sh", str(HELPER)], env=env, text=True, capture_output=True, timeout=30)
            lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
            return result, [json.loads(line) for line in lines]

    @staticmethod
    def volume_calls(calls: list[dict]) -> list[list[str]]:
        return [call["args"][1:] for call in calls if call["args"][:1] == ["set-sink-volume"]]

    def test_sound_card_outputs_change_one_step_and_back_at_start_and_when_new(self) -> None:
        result, calls = self.run_helper([
            "Event 'new' on sink #57",
            "Event 'change' on sink #46",
            "Event 'new' on sink #52",
            "Event 'new' on source #60",
            "Event 'change' on card #40",
            "Event 'remove' on sink #46",
            "Event 'new' on sink-input #70",
        ])
        # pactl ended (lost PipeWire): the service starts the helper again.
        self.assertEqual(1, result.returncode, result.stderr)
        volume = self.volume_calls(calls)
        # Each output goes up one step and straight back to the exact level of each channel, balance kept.
        self.assertEqual(0, len(volume) % 2, volume)
        for up, back in zip(volume[::2], volume[1::2]):
            self.assertEqual([up[0], "+1%"], up)
            self.assertEqual([up[0], *EXACT[up[0]]], back)
        # At start every sound card output; then the new USB output. Never Bluetooth, changes, sources or streams.
        self.assertEqual(["46", "57", "57"], sorted(up[0] for up in volume[::2]))

    def test_events_are_read_in_english(self) -> None:
        _, calls = self.run_helper(["Event 'new' on sink #46"])
        self.assertTrue(calls)
        self.assertEqual({"C"}, {call["lc_all"] for call in calls})

    def test_a_new_output_that_is_gone_again_is_left(self) -> None:
        _, calls = self.run_helper(["Event 'new' on sink #99"])
        self.assertEqual(["46", "57"], sorted(up[0] for up in self.volume_calls(calls)[::2]))

    def test_an_output_without_a_level_is_left(self) -> None:
        sinks = SINKS + "61\talsa_output.platform-gone.hdmi-stereo\tPipeWire\ts16le 2ch 48000Hz\tIDLE\n"
        _, calls = self.run_helper(["Event 'new' on sink #61"], sinks=sinks)
        self.assertNotIn("61", [args[0] for args in self.volume_calls(calls)])

    def test_without_pactl_it_ends_quietly(self) -> None:
        result, calls = self.run_helper(["Event 'new' on sink #46"], with_pactl=False)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stdout + result.stderr)
        self.assertEqual([], calls)


class SoundLevelPackagingTests(unittest.TestCase):
    def test_package_installs_it(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        for line in (
            "usr/share/caramos-ota/sound usr/share/caramos-ota/",
            "usr/lib/systemd/user/caramos-sound-level.service usr/lib/systemd/user/",
        ):
            self.assertIn(line + "\n", install)
        self.assertTrue(HELPER.stat().st_mode & 0o111)
        self.assertTrue(HELPER.read_text(encoding="utf-8").startswith("#!/bin/sh\n"))

    def test_service_runs_with_pipewire_for_desktop_users(self) -> None:
        unit = unit_file(UNIT)
        self.assertEqual("/usr/share/caramos-ota/sound/caramos-sound-level", unit["Service"]["ExecStart"])
        self.assertEqual("on-failure", unit["Service"]["Restart"])
        self.assertEqual("!@system", unit["Unit"]["ConditionUser"])
        self.assertEqual("pipewire-pulse.service", unit["Unit"]["PartOf"])
        self.assertEqual({"pipewire-pulse.service", "wireplumber.service"}, set(unit["Unit"]["After"].split()))
        # Enabled for every user by dh_installsystemduser, which only enables units with an [Install] section.
        self.assertEqual("pipewire-pulse.service", unit["Install"]["WantedBy"])
        self.assertNotIn("dh_installsystemduser", (ROOT / "debian/rules").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
