"""Cinnamon 6.8 (Mint 27) without a working graphics driver: what a person is told, and when (patch driver-notice).

Mint's main.js warns at every login, in a virtual machine too, and its button opens Mint's Driver Manager. The patched
functions run here in node with stand-ins for Cinnamon's libraries, as Cinnamon calls them at a login.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from realfiles import PRISTINE_27, apply_patch

MAIN_JS = "/usr/share/cinnamon/js/ui/main.js"
MINT = next(item for item in PRISTINE_27 if item.path == MAIN_JS)

# A login after the other on one computer: `files` is its disk. Each row of `logins` is what differs there.
HARNESS = """
const _ = text => text;
const CHECKED = '/home/a/.config/caramos-driver-check/state.json';  // Driver Check has looked at this computer once
const files = new Set(['/usr/bin/cinnamon-driver-manager', '/usr/bin/caramos-driver-check', CHECKED]);
// The programs that start at login: Driver Check's, and a person's own copy of it in ~/.config/autostart.
const AUTOSTART = '/etc/xdg/autostart/caramos-driver-check.desktop', OWN = '/home/a/.config/autostart/caramos-driver-check.desktop';
const texts = { [AUTOSTART]: '[Desktop Entry]\\nType=Application\\nExec=caramos-driver-check --autostart\\n' };
let computer, shown, buttons, started;
const GLib = {
    FileTest: { EXISTS: 0 }, file_test: path => files.has(path) || path in texts, unlink: path => files.delete(path) ? 0 : -1,
    file_get_contents: path => { if (!(path in texts)) throw new Error('no such file'); return [true, new TextEncoder().encode(texts[path])]; },
    getenv: name => name == 'XDG_SEAT' ? 'seat0' : null, get_user_state_dir: () => '/home/a/.local/state',
    get_user_config_dir: () => '/home/a/.config',
    build_filenamev: parts => parts.join('/'), path_get_dirname: path => path.replace(/[/][^/]*$/, ''),
    mkdir_with_parents: () => 0, get_language_names: () => [computer.language || 'vi_VN.UTF-8', 'C'],
    file_set_contents: path => { if (computer.full) throw new Error('no space'); files.add(path); },
};
const Gio = { SubprocessFlags: { NONE: 0 }, Subprocess: { new: argv => {
    if (computer.no_tool) throw new Error('no such file');
    if (argv.join(' ') != 'systemd-detect-virt --vm --quiet') throw new Error(argv.join(' '));
    // GIO's order: wait_finish() with the result, then get_successful().
    let finished = false;
    const process = {
        get_successful: () => { if (!finished) throw new Error('get_successful before wait_finish'); return !!computer.virtual; },
        wait_finish: result => { if (result !== 'result') throw new Error('wait_finish without the result'); finished = true; return true; },
    };
    process.wait_async = (cancellable, done) => done(process, 'result');
    return process;
} } };
class Icon { constructor(values) { Object.assign(this, values); } }
const St = { Icon, IconType: { FULLCOLOR: 1 } };
const MessageTray = { Urgency: { CRITICAL: 3 } };
const Util = { spawnCommandLineAsync: line => started.push(line) };
const global = { logError: () => {} };
function launchDriverManager() { Util.spawnCommandLineAsync('cinnamon-driver-manager', null, null); }
globalThis.launchDriverManager = launchDriverManager;
function createSystemNotification(title, body, icon) {
    const notification = { addButton: (id, label) => buttons.push(label), connect: (signal, open) => notification.open = open };
    notification.source = { notify: () => { shown.push([title, body, icon.icon_name]); if (notification.open) notification.open(); } };
    return notification;
}
%(functions)s
function login(software_rendering, cinnamon_2d, live) {
%(call)s
}
const logins = JSON.parse(require('fs').readFileSync(0, 'utf-8'));
console.log(JSON.stringify(logins.map(row => {
    computer = row; shown = []; buttons = []; started = [];
    if (row.without) files.delete(row.without);
    if (row.first) files.delete(CHECKED); else files.add(CHECKED);
    if (row.own) texts[OWN] = row.own; else delete texts[OWN];
    login.call(globalThis, !row.accelerated, !!row.chosen, !!row.live);
    return { shown, buttons, started };
})));
"""
REAL, VIRTUAL, ACCELERATED = {}, {"virtual": True}, {"accelerated": True}


def in_use() -> str:
    """main.js as a computer with CaramOS 2 has it."""
    if MINT.patch is None:
        return MINT.file.read_text(encoding="utf-8")
    content = apply_patch(MINT.patch_file, MINT.file.read_bytes())
    assert content is not None, MINT.patch_file
    return content.decode()


def between(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1 and end in text.split(start)[1], (start, end)
    return start + text.split(start)[1].split(end)[0]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DriverNoticeTests(unittest.TestCase):
    def logins(self, *rows: dict[str, object]) -> list[dict[str, list]]:
        text = in_use()
        script = HARNESS % {
            "functions": between(text, "function notifyCinnamon2d() {", "function notifyXletStartupError()"),
            "call": between(text, "        let seatless = ", "        if (xlet_startup_error)"),
        }
        done = subprocess.run(["node", "-e", script], input=json.dumps(rows), capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_nothing_in_a_virtual_machine(self) -> None:
        for login in self.logins(VIRTUAL, VIRTUAL):
            self.assertEqual(login["shown"], [])

    def test_a_real_computer_is_told_in_our_words_and_the_button_opens_driver_check(self) -> None:
        for language, title, button in (("vi_VN.UTF-8", "Máy chưa dùng được card đồ họa", "Mở Kiểm tra driver"),
                                        ("en_US.UTF-8", "Your graphics card is not in use", "Open Driver Check")):
            with self.subTest(language=language):
                login, = self.logins({"language": language})
                (shown, _, icon), = login["shown"]
                self.assertEqual((shown, icon), (title, "caramos-driver-check"))
                self.assertEqual(login["buttons"], [button])
                self.assertEqual(login["started"], ["caramos-driver-check"])

    def test_once_and_again_only_after_the_card_has_worked(self) -> None:
        told = [len(login["shown"]) for login in self.logins(REAL, REAL, REAL, ACCELERATED, ACCELERATED, REAL, REAL)]
        self.assertEqual(told, [1, 0, 0, 0, 0, 1, 0])

    def test_nothing_at_the_first_login_where_driver_check_comes_by_itself(self) -> None:
        told = [len(login["shown"]) for login in self.logins({"first": True}, REAL, ACCELERATED, REAL)]
        self.assertEqual(told, [0, 0, 0, 1])

    def test_the_first_login_with_driver_check_switched_off_at_login(self) -> None:
        """Driver Check's autostart off: Cinnamon left the first login to Driver Check, which did not come, so nobody told the person."""
        off = "[Desktop Entry]\nType=Application\nExec=caramos-driver-check --autostart\n"
        for own in (off + "X-GNOME-Autostart-enabled=false\n", off + "Hidden=true\n"):
            with self.subTest(own=own):
                told = [len(login["shown"]) for login in self.logins({"first": True, "own": own}, REAL)]
                self.assertEqual(told, [1, 0])
        told = [len(login["shown"]) for login in self.logins({"first": True, "own": off + "X-GNOME-Autostart-enabled=true\n"})]
        self.assertEqual(told, [0], "a copy that starts it is no reason")

    def test_who_asks_for_software_rendering_or_tries_the_live_system_is_told_nothing(self) -> None:
        for row in ({"chosen": True}, {"live": True, "accelerated": True}):
            with self.subTest(row):
                self.assertEqual(self.logins(row)[0]["shown"], [])

    def test_something_is_missing(self) -> None:
        """Without systemd-detect-virt, or on a full disk, a person is told rather than not; without Driver Check with
        Mint's words, as nothing of ours could help."""
        for row in ({"no_tool": True}, {"full": True}):
            with self.subTest(row):
                self.assertEqual(self.logins(row)[0]["started"], ["caramos-driver-check"])
        login, = self.logins({"without": "/usr/bin/caramos-driver-check"})
        self.assertEqual(login["started"], ["cinnamon-driver-manager"])

    def test_animations_stay_off_without_a_card(self) -> None:
        """Cinnamon's own switch, which the patch leaves alone."""
        self.assertIn("animations_enabled = (!software_rendering) && settings_enabled;", in_use())


if __name__ == "__main__":
    unittest.main()
