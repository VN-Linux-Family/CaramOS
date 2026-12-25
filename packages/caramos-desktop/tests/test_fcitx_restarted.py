"""Cinnamon 6.8's input method for Fcitx (js/misc/fcitxInputMethod.js) when Fcitx is replaced by another one.

The answer to a CreateInputContext can come after the Fcitx that gave it has left the bus, and after its successor was
asked too. Cinnamon then listened to both answers, and as every Fcitx names its first context the same, each word came
in twice: "nguoi dung" was "nguoi nguoi dung" in the Start menu (25/12/2026). The whole patched file runs in node, with
a bus that answers when the test says so.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from realfiles import apply_patch

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "tests/data/mint-27/cinnamon-common/usr/share/cinnamon/js/misc/fcitxInputMethod.js"
PATCH = ROOT / "series/resolute/patches/hidden-password-fcitx/6.8/fcitxInputMethod.js.patch"

HARNESS = r"""
const CANCELLED = {matches: (domain, code) => code === 'cancelled', message: 'cancelled'};
let watcher, asked = [], listeners = new Map(), number = 0, written = [], problems = [];
const connection = {
    call(name, path, iface, method, args, type, flags, timeout, cancellable, done) {
        if (method === 'CreateInputContext') asked.push({cancellable, done});
    },
    call_finish(answer) {
        if (answer.error) throw answer.error;
        return {deepUnpack: () => [answer.path, []]};
    },
    signal_subscribe(name, iface, signal, path, arg, flags, callback) {
        listeners.set(++number, {signal, path, callback});
        return number;
    },
    signal_unsubscribe: id => listeners.delete(id),
};
class InputMethod {
    _init() {}
    connect() { return 1; }
    get_focus() { return null; }
    commit(text) { written.push(text); }
    set_preedit_text() {}
}
globalThis.logError = (error, text) => problems.push(`${text}: ${error.message}`);
globalThis.imports = {
    ui: {keyboardManager: {getInputSourceManager: () => ({connect: () => 1, currentSource: {}})}},
    gi: {
        Clutter: {InputMethod, InputContentPurpose: {NORMAL: 0, PASSWORD: 8}},
        GObject: {registerClass: made => made},
        GLib: {Variant: class {}, VariantType: class {}},
        Gio: {
            BusType: {}, BusNameWatcherFlags: {}, DBusCallFlags: {}, DBusSignalFlags: {},
            IOErrorEnum: {CANCELLED: 'cancelled'},
            Cancellable: class { cancel() { this.cancelled = true; } is_cancelled() { return !!this.cancelled; } },
            bus_watch_name: (type, name, flags, appeared, vanished) => { watcher = {appeared, vanished}; return 1; },
        },
    },
};
const FcitxInputMethod = new Function(`${process.argv[1]}; return FcitxInputMethod;`)();
new FcitxInputMethod()._init();
const steps = {
    appears: () => watcher.appeared(connection, '', ''),
    leaves: () => watcher.vanished(connection, ''),
    // An answer that is there already is lost only when its call was cancelled, as in Gio.
    answers: (index, path) => {
        const {cancellable, done} = asked[index];
        done(connection, cancellable.cancelled ? {error: CANCELLED} : {path});
    },
    types: (path, word) => [...listeners.values()].filter(l => l.signal === 'CommitString' && l.path === path)
        .forEach(l => l.callback(null, '', '', '', '', {deepUnpack: () => [word]})),
};
for (const [name, ...args] of JSON.parse(require('fs').readFileSync(0, 'utf8'))) steps[name](...args);
console.log(JSON.stringify({written, listeners: listeners.size, problems}));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FcitxRestartedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        content = apply_patch(PATCH, FILE.read_bytes())
        assert content is not None
        cls.code = content.decode("utf-8")

    def after(self, *steps: tuple) -> dict:
        done = subprocess.run(["node", "-e", HARNESS, self.code], input=json.dumps(steps), capture_output=True,
                              text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_one_fcitx(self) -> None:
        self.assertEqual(self.after(("appears",), ("answers", 0, "/1"), ("types", "/1", "nguoi ")),
                         {"written": ["nguoi "], "listeners": 4, "problems": []})

    def test_the_first_answer_comes_when_the_second_fcitx_is_there(self) -> None:
        for paths in (("/1", "/1"), ("/1", "/2")):
            with self.subTest(paths):
                found = self.after(("appears",), ("leaves",), ("appears",), ("answers", 0, paths[0]),
                                   ("answers", 1, paths[1]), ("types", paths[1], "nguoi "))
                self.assertEqual(found, {"written": ["nguoi "], "listeners": 4, "problems": []})

    def test_the_answer_comes_when_no_fcitx_is_there(self) -> None:
        found = self.after(("appears",), ("leaves",), ("answers", 0, "/1"))
        self.assertEqual(found, {"written": [], "listeners": 0, "problems": []})

    def test_an_ordinary_restart(self) -> None:
        found = self.after(("appears",), ("answers", 0, "/1"), ("leaves",), ("appears",), ("answers", 1, "/1"),
                           ("types", "/1", "dung"))
        self.assertEqual(found, {"written": ["dung"], "listeners": 4, "problems": []})


if __name__ == "__main__":
    unittest.main()
