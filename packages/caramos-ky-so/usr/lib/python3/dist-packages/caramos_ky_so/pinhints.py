"""What the Ký PDF window says about a token's PIN, from its PKCS#11 token flags (no GTK here, so the tests can read it).

PKCS#11 has flags for "few tries left", "last try" and "locked", but no flag for "plenty left": a token without any of
them may have all its tries, or may simply not say. OpenSC 0.25 (Ubuntu 24.04) never reports the counter of Feitian
ePass2003 tokens, the kind many Vietnamese providers issue, so the PIN dialog then shows a neutral reminder instead of
staying silent."""

from __future__ import annotations

from .i18n import _
from .pkcs11 import pin_state

PIN_STATE = {
    "count_low": lambda: _("The token says few tries are left."),
    "final_try": lambda: _("The token says only one try is left: one more wrong PIN locks it."),
    "locked": lambda: _("The token is locked. Ask your signature provider to unlock it."),
}


def no_state_text() -> str:
    return _("Too many wrong PINs lock the token. Not every token warns you before the last try.")


def dialog_hint(flags: int) -> tuple[str, bool]:
    """The line under the PIN entry: (text, is_problem). A flag the token sets wins; without one, the reminder."""

    state = pin_state(flags)
    if state:
        return PIN_STATE[state](), True
    return no_state_text(), False


def empty_list_text(unreadable: int) -> tuple[str, str]:
    """(title, subtitle) of the certificate list when it is empty. When a library saw a token it could not read, say
    so: "no token found" would be wrong while one is plugged in."""

    if unreadable:
        return (_("A token is plugged in but cannot be read"),
                _("The computer sees the token but cannot read the certificates on it. The token may use a layout the "
                  "token software here does not support yet, or need its maker's driver (Bit4id tokens from Ban Cơ "
                  "yếu, SafeNet, Longmai). Please tell CaramOS which provider the token is from: "
                  "caramos.vietnamlinuxfamily.net/lien-he/"))
    return (_("No USB token found"),
            _("Plug in the token, then choose Look again. Bit4id tokens (Ban Cơ yếu) and SafeNet tokens need their "
              "maker's driver first."))
