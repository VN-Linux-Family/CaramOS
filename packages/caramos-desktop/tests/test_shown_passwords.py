"""Password boxes of Cinnamon whose text a person can show stay password boxes for the input method (1.7.0.2).

Fcitx5 keeps Lotus out of a GTK box only while its text is hidden, or while the box says that its purpose is PASSWORD.
Two of Cinnamon's boxes lose both when the person shows the text:

- System Settings, "Account details" (cs_user.py), "Change password" with "Show password" ticked: Lotus composes in
  both new-password boxes, they agree, and "dduongw 2026" is set as "đương 2026". The login screen has no Vietnamese
  typing, so the person cannot log in any more.
- The lock screen (cinnamon-screensaver, passwordEntry.py): its eye sets the purpose FREE_FORM on purpose, and the
  right password typed with the eye open is refused.

In Mint 27 the account details are a program of their own (settings_user.py of mintsysadm) with the same fault, and
Cinnamon 6.8 locks the screen itself, with a box that hidden-password-fcitx knows (patches/callers.tsv watches it).

The patches (patches/shown-password, patches/lock-screen-password, account-password in series/resolute/) are applied here
to the packages' own files of tests/data/mint-22.3 and mint-27, and the changed code runs against a stand-in for Gtk that records what the boxes are told:
GitHub's runners have no GTK of Cinnamon's. That the purpose keeps Lotus out was seen on the public 1.7.0 in the lab
(plan-small/shown-passwords-report.md of the 1.7.0 work).
"""

from __future__ import annotations

import ast
import textwrap
import unittest
from pathlib import Path

from realfiles import PRISTINE, PRISTINE_27, MintFile, apply_patch

ACCOUNT = "/usr/share/cinnamon/cinnamon-settings/modules/cs_user.py"
ACCOUNT_27 = "/usr/lib/linuxmint/mintsysadm/settings_user.py"
LOCK_SCREEN = "/usr/share/cinnamon-screensaver/passwordEntry.py"
PASSWORD, FREE_FORM = "PASSWORD", "FREE_FORM"


def item(path: str, among: list[MintFile] = PRISTINE) -> MintFile:
    return next(item for item in among if item.path == path)


def patched_source(path: str, among: list[MintFile] = PRISTINE) -> str:
    mint = item(path, among)
    result = apply_patch(mint.patch_file, mint.file.read_bytes())
    if result is None:
        raise AssertionError(f"{mint.patch_file} does not apply to the package's {path}")
    return result.decode("utf-8")


class Recorder:
    """Any widget: every method can be called and returns a new Recorder; set_input_purpose and set_visibility are
    remembered."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        self.purposes: list[str] = []
        self.visible = True

    def set_input_purpose(self, purpose: str) -> None:
        self.purposes.append(purpose)

    def set_visibility(self, visible: bool) -> None:
        self.visible = visible

    def get_visibility(self) -> bool:
        return self.visible

    def get_input_purpose(self) -> str:
        return self.purposes[-1] if self.purposes else FREE_FORM

    def __getattr__(self, name: str):  # noqa: ANN204 - whatever the code calls
        return lambda *args, **kwargs: Recorder()


class Namespace:
    def __init__(self, **values: object) -> None:
        self.__dict__.update(values)

    def __getattr__(self, name: str) -> object:
        return Recorder


def fake_gtk() -> Namespace:
    return Namespace(
        Dialog=Recorder,
        Entry=Recorder,
        Label=type("Label", (Recorder,), {"new": staticmethod(Recorder)}),
        InputPurpose=Namespace(PASSWORD=PASSWORD, FREE_FORM=FREE_FORM),
        EntryIconPosition=Namespace(PRIMARY="primary", SECONDARY="secondary"),
        MessageType=Namespace(ERROR="error"),
        ResponseType=Namespace(OK="ok", CANCEL="cancel"),
        AttachOptions=Namespace(EXPAND=1, FILL=2),
        STOCK_CANCEL="cancel",
    )


def a_class(source: str, name: str) -> str:
    tree = ast.parse(source)
    node = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name)
    return ast.get_source_segment(source, node) or ""


def a_method(source: str, class_name: str, name: str) -> str:
    tree = ast.parse(a_class(source, class_name))
    node = next(node for node in tree.body[0].body if isinstance(node, ast.FunctionDef) and node.name == name)
    return textwrap.dedent(ast.get_source_segment(a_class(source, class_name), node) or "")


class AccountDetailsTests(unittest.TestCase):
    """cs_user.py, PasswordDialog: the dialog of "Change password" in System Settings, "Account details"."""

    def dialog(self, source: str) -> Recorder:
        namespace: dict[str, object] = {"Gtk": fake_gtk(), "_": lambda text: text}
        exec(compile(a_class(source, "PasswordDialog"), ACCOUNT, "exec"), namespace)  # noqa: S102 - Cinnamon's code
        dialog = namespace["PasswordDialog"]()  # type: ignore[operator]
        dialog.show_password = Namespace(get_active=lambda: True)  # "Show password" ticked
        dialog.set_passwords_visibility()
        return dialog

    def test_mint_file_lets_lotus_in(self) -> None:
        # The fault as it is: shown text, purpose never set, so Fcitx5 treats the boxes as ordinary text.
        dialog = self.dialog(item(ACCOUNT).file.read_text(encoding="utf-8"))
        for box in (dialog.new_password, dialog.confirm_password):
            self.assertTrue(box.get_visibility())
            self.assertNotEqual(box.get_input_purpose(), PASSWORD)

    def test_shown_password_stays_a_password(self) -> None:
        dialog = self.dialog(patched_source(ACCOUNT))
        for box in (dialog.new_password, dialog.confirm_password):
            self.assertTrue(box.get_visibility())
            self.assertEqual(box.purposes, [PASSWORD])

    def test_current_password_box_untouched(self) -> None:
        # Always hidden, so already a password box for Fcitx5; the patch leaves it alone.
        dialog = self.dialog(patched_source(ACCOUNT))
        self.assertFalse(dialog.current_password.get_visibility())
        self.assertEqual(dialog.current_password.purposes, [])


class AccountDetailsOf27Tests(unittest.TestCase):
    """settings_user.py of mintsysadm, PasswordDialog: the same dialog in Mint 27, where an eye in the box shows both."""

    def dialog(self, source: str) -> Recorder:
        namespace: dict[str, object] = {"Gtk": fake_gtk(), "_": lambda text: text, "DimmedTable": Recorder,
                                        "AccountsService": Namespace(UserPasswordMode=Namespace(NONE="none"))}
        exec(compile(a_class(source, "PasswordDialog"), ACCOUNT_27, "exec"), namespace)  # noqa: S102 - Mint's code
        dialog = namespace["PasswordDialog"](Recorder(), Recorder())  # type: ignore[operator]
        dialog._on_new_password_icon_released(None, None, None)  # the eye
        return dialog

    def test_mint_file_lets_lotus_in(self) -> None:
        dialog = self.dialog(item(ACCOUNT_27, PRISTINE_27).file.read_text(encoding="utf-8"))
        for box in (dialog.new_password, dialog.confirm_password):
            self.assertTrue(box.get_visibility())
            self.assertNotEqual(box.get_input_purpose(), PASSWORD)

    def test_shown_password_stays_a_password(self) -> None:
        dialog = self.dialog(patched_source(ACCOUNT_27, PRISTINE_27))
        for box in (dialog.new_password, dialog.confirm_password):
            self.assertTrue(box.get_visibility())
            self.assertEqual(box.purposes, [PASSWORD])
        self.assertFalse(dialog.current_password.get_visibility())


class LockScreenTests(unittest.TestCase):
    """passwordEntry.py of cinnamon-screensaver: the eye at the end of the lock screen's password box."""

    def press(self, source: str, times: int) -> list[tuple[bool, str]]:
        namespace: dict[str, object] = {"Gtk": fake_gtk()}
        exec(compile(a_method(source, "PasswordEntry", "on_icon_pressed"), LOCK_SCREEN, "exec"), namespace)  # noqa: S102
        entry = Recorder()
        entry.set_input_purpose(PASSWORD)  # as PasswordEntry.__init__ leaves it
        entry.set_visibility(False)
        seen = []
        for _ in range(times):
            namespace["on_icon_pressed"](entry, None, "secondary", None)  # type: ignore[operator]
            seen.append((entry.get_visibility(), entry.get_input_purpose()))
        return seen

    def test_mint_file_lets_lotus_in(self) -> None:
        self.assertEqual(self.press(Path(item(LOCK_SCREEN).file).read_text(encoding="utf-8"), 1), [(True, FREE_FORM)])

    def test_eye_shows_and_hides_a_password(self) -> None:
        for among in (PRISTINE, PRISTINE_27):
            self.assertEqual(self.press(patched_source(LOCK_SCREEN, among), 4),
                             [(True, PASSWORD), (False, PASSWORD), (True, PASSWORD), (False, PASSWORD)])


if __name__ == "__main__":
    unittest.main()
