"""Two patches for programs of Mint 27: the windows for a password hold the keyboard (modal-dialogs), and a terminal in the
home folder has a name (home-title)."""

from __future__ import annotations

import ast
import re
import types
import unittest

from realfiles import PRISTINE_27, MintFile, apply_patch

UI = "/usr/share/cinnamon/js/ui"
DIALOGS = {"polkitAuthenticationAgent": "AuthenticationDialog", "networkAgent": "NetworkSecretDialog",
           "keyringPrompt": "KeyringDialog", "endSessionDialog": "EndSessionDialog"}


def item_of(path: str) -> MintFile:
    [item] = [item for item in PRISTINE_27 if item.path == path]
    return item


def in_use(path: str) -> str:
    """The file as a computer with CaramOS 2 has it."""
    item = item_of(path)
    content = apply_patch(item.patch_file, item.file.read_bytes())
    assert content is not None, path
    return content.decode()


class ModalDialogTests(unittest.TestCase):
    def test_each_password_window_holds_the_keyboard(self) -> None:
        for name, dialog in DIALOGS.items():
            with self.subTest(name):
                text = in_use(f"{UI}/{name}.js")
                self.assertRegex(text, rf"class {dialog} extends ModalDialog\.ModalDialog {{")
                self.assertIn("const ModalDialog = imports.ui.modalDialog;", text)
                self.assertNotIn("extends PopupDialog", text)

    def test_they_ask_the_modal_window_for_nothing_it_does_not_have(self) -> None:
        """Both kinds of window come from BaseDialog. What only the popup has must not be used."""
        modal = item_of(f"{UI}/modalDialog.js").file.read_text(encoding="utf-8")
        known = set(re.search(r"Params\.parse\(params, {(.*?)}\);", modal, re.S)[1].replace(",", " ").split()) - {"null"}
        for name in DIALOGS:
            text = in_use(f"{UI}/{name}.js")
            with self.subTest(name):
                [params] = re.findall(r"super\._init\({(.*?)}\);", text.partition("extends ModalDialog.ModalDialog")[2], re.S)[:1]
                for param in re.findall(r"(\w+):", params):
                    self.assertIn(f"{param}:", known)
                self.assertNotRegex(text, r"_takesFocus|_chromeParams|_centerOnMonitor|_stopCentering|_placeOnOpen|_onDragEnd")

    def test_cancel_closes_the_question_before_a_shutdown(self) -> None:
        """The Control Center asks it through ShowEndSessionDialog, not through the session, which then closes nothing."""
        text = in_use(f"{UI}/endSessionDialog.js")
        [cancel] = re.findall(r"_addCancel\(\) {(.*?)\n    }", text, re.S)
        self.assertIn("this._dialogProxy.CancelRemote();", cancel)
        self.assertIn("Main.closeEndSessionDialog();", cancel)
        self.assertIn("key: Clutter.KEY_Escape", cancel)

    def test_enter_twice_does_not_lose_unsaved_work(self) -> None:
        """The first Enter says "Log Out"; the second, in the question about unsaved work, says "Cancel"."""
        text = in_use(f"{UI}/endSessionDialog.js")
        busy = text.partition("_presentInhibitorInfo(inhibitorInfos) {")[2].partition("\n    }\n")[0]
        self.assertIn("const cancel = this._addCancel();", busy)
        self.assertIn("return this.addButton({", text.partition("_addCancel() {")[2].partition("\n    }\n")[0])
        self.assertEqual(["cancel"], re.findall(r"(\w+)\.grab_key_focus\(\)", busy))
        self.assertNotIn("default: true", busy)


class HomeTitleTests(unittest.TestCase):
    def titles(self, title: str | None, *, command: str = "", custom: str = "") -> tuple[str, str, str]:
        text = in_use("/usr/lib/python3/dist-packages/velocitty/tab.py")
        [method] = [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.FunctionDef) and node.name == "update_title"]
        names = {"_": {"Terminal": "Trình dòng lệnh"}.get, "strip_local_host": lambda shown: shown.removeprefix("lan@may:").lstrip(),
                 "untrim_path": lambda shown, _pid: shown, "shorten_path": lambda shown, _keep: shown}
        exec(compile(ast.Module([method], []), "tab.py", "exec"), names)  # noqa: S102 - Mint's file with our patch
        tab = types.SimpleNamespace(
            terminal=types.SimpleNamespace(get_window_title=lambda: title), kind="active" if command else "idle", shell_pid=1,
            command_line=command, custom_title=custom, settings=types.SimpleNamespace(get_int=lambda _key: 1),
            window=types.SimpleNamespace(title_changed=lambda _tab: None))
        names["update_title"](tab)
        return tab.auto_title, tab.title, tab.window_title

    def test_the_home_folder_is_no_name(self) -> None:
        self.assertEqual(self.titles("lan@may: ~"), ("Trình dòng lệnh",) * 3)
        self.assertEqual(self.titles(None), ("Trình dòng lệnh",) * 3)
        self.assertEqual(self.titles("lan@may: ~", command="top"), ("Trình dòng lệnh — top",) * 3)

    def test_every_other_title_stays(self) -> None:
        self.assertEqual(self.titles("lan@may: ~/Tải về"), ("~/Tải về",) * 3)
        self.assertEqual(self.titles("lan@may: ~", custom="Việc nhà"), ("Trình dòng lệnh", "Việc nhà", "Việc nhà"))


if __name__ == "__main__":
    unittest.main()
