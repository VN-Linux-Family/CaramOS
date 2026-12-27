"""Running the root helper through pkexec, off the main loop: the window stays alive while polkit asks for the
password and while the helper works."""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Callable
from typing import Any

from gi.repository import GLib

from .. import HELPER, client
from ..i18n import _

Done = Callable[[bool, dict[str, Any]], None]


def run_helper(args: list[str], done: Done, stdin: str | None = None) -> None:
    """Runs caramos-business-helper ARGS as root; done(ok, answer) in the main loop."""

    def work() -> None:
        try:
            result = subprocess.run(["pkexec", HELPER, *args], input=stdin, capture_output=True, text=True,
                                    timeout=300, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            GLib.idle_add(done, False, {"error": str(exc)})
            return
        if result.returncode in (126, 127) and not result.stdout.strip():
            GLib.idle_add(done, False, {"error": _("The password was not given.")})
            return
        try:
            answer = json.loads(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            answer = {"ok": False, "error": result.stderr.strip() or _("The helper did not answer.")}
        GLib.idle_add(done, bool(answer.get("ok")), answer)

    threading.Thread(target=work, daemon=True).start()


def in_thread(work: Callable[[], Any], done: Callable[[Any, Exception | None], None]) -> None:
    """Runs work() in a thread; done(result, error) in the main loop."""

    def run() -> None:
        try:
            result = work()
        except Exception as exc:  # noqa: BLE001 - shown to the user, whatever it is
            GLib.idle_add(done, None, exc)
            return
        GLib.idle_add(done, result, None)

    threading.Thread(target=run, daemon=True).start()


_let_in = False


def answers_row(again: Callable[[], None], tell: Callable[[str], None]) -> Any:
    """For a search that found nothing while the firewall is on: a row that lets the answers in, then searches again. None
    when the firewall is off or lets them in already. It was opened only once the machine had joined, which needs a search
    that finds something."""

    from . import common

    if _let_in or not client.firewall_on():
        return None

    def done(ok: bool, answer: dict[str, Any]) -> None:
        global _let_in
        if ok:
            _let_in = True
            again()
        else:
            button.set_sensitive(True)
            tell(answer.get("error", _("The firewall did not change.")))

    def let_in() -> None:
        button.set_sensitive(False)
        run_helper(["let-answers-in"], done)

    row = common.row(_("No admin machine answered"),
                     _("Your machine's firewall is on and may be blocking the answer. Allow it, and the search starts "
                       "again. This needs the administrator's password."))
    button = common.button(_("Allow"), let_in)
    row.add_suffix(button)
    return row
