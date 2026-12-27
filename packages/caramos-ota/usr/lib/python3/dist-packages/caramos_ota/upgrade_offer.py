"""Is this computer invited to the next CaramOS (2, on Ubuntu 26.04) now? And the program that takes it there.

Nobody is, until the CaramOS site says so (GET /api/upgrade-offer?to=2). The answer holds for the moment it is given: it
is asked for again right before the Update Center shows the invitation, and before caramos-upgrade gets the computer
ready for the restart (`caramos-ota --upgrade-offer ask`). No answer, or one that is not of the right form, is a no,
and no earlier answer is kept: the upgrade is an offer, never an update that somebody waits for.

Who is invited:
- a computer whose owner asked for it (`sudo caramos-ota --upgrade-offer on`), while the site takes volunteers;
- any other one whose number of the rollout, 0 to 99 (rollout.bucket), is below the percentage of the site;
- a computer of a Computer Lab only when somebody has asked for it there: the percentage alone never opens a lab. A lab
  with Veyon 4.11 goes one computer at a time, for computers on 2.0 and on 1.7 work together in one room. The teacher's
  computer is then invited; a pupil's computer never is, nor does anything start there by itself: whoever looks after
  the room takes it up with the administrator's password (`sudo caramos-ota --upgrade-offer on`, then caramos-upgrade).
The site hears nothing about the computer: the question is the same from every one.

The invitation changes nothing. Only when a person clicks it does get_program() install caramos-upgrade from the CaramOS
PPA. That program looks at the computer, says what the upgrade would do, and asks.

Nothing that caramos_ota.cli loads at its start may import this module: an error in here must never stop the self-update
that brings its fix (tests/test_self_update_gate.py)."""

from __future__ import annotations

import functools
import json
import os
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .auto_update import read_setting
from .logging_utils import log_info
from .release import moved_by_mint, next_series, upgrading

URL = "https://caramos.vietnamlinuxfamily.net/api/upgrade-offer"
URL_ENV = "CARAMOS_OTA_OFFER_URL"      # test computers: another address
TIMEOUT_SECONDS, TOTAL_SECONDS = 5, 10
MAX_BYTES = 4096
SCHEMA = 1

SETTINGS_FILE = Path("/etc/caramos-ota/upgrade.conf")
SETTING = "ASK_ME_EARLY"
SETTINGS_TEXT = """\
# yes: this computer may be among the first that are invited to the next CaramOS, while CaramOS takes volunteers.
# Nothing is upgraded without a click. Change it with: sudo caramos-ota --upgrade-offer on|off
{key}={value}
"""

LAB_STATE = Path("var/lib/caramos-ota/lab/state.json")      # caramos_lab: {"role": "teacher" or "student", ...}
VEYON_KEYS = Path("etc/veyon/keys")                         # a lab that somebody set up by hand
TEACHER, STUDENT = "teacher", "student"

PACKAGE = "caramos-upgrade"
PROGRAM = "/usr/bin/caramos-upgrade"
# Who is invited (invitation()).
NOBODY, THIS_COMPUTER, THE_LAB = "", "computer", "lab"
# How get_program() ended.
READY, NOT_INVITED, NOT_THERE, NOT_ALONE, NOT_INSTALLED = "ready", "not-invited", "not-there", "not-alone", "not-installed"


@dataclass(frozen=True)
class Offer:
    """look: the site wants to know what stands in the way of the upgrade on the computers (upgrade_look.py)."""

    look: bool = False
    volunteers: bool = False
    percent: int = 0


CLOSED = Offer()


# The question to the site -----------------------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object) -> None:
        return None


@functools.cache
def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect)


def read(body: bytes, to: str) -> Offer:
    """The site's answer; ValueError when it is not of the right form."""

    said = json.loads(body.decode("utf-8")) if len(body) <= MAX_BYTES else None
    if not isinstance(said, dict) or type(said.get("schema")) is not int or said["schema"] != SCHEMA or said.get("to") != to:
        raise ValueError("not the expected form")
    look, volunteers, percent = said.get("look"), said.get("volunteers"), said.get("percent")
    # type(), not isinstance(): JSON's true is a whole number to Python.
    if type(look) is not bool or type(volunteers) is not bool or type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("not the expected form")
    return Offer(look, volunteers, percent)


def _request(to: str, opener: Callable | None) -> Offer:
    address = os.environ.get(URL_ENV) or URL
    request = urllib.request.Request(f"{address}?to={to}",
                                     headers={"User-Agent": "caramos-ota", "Accept": "application/json"})
    with (opener or _opener().open)(request, timeout=TIMEOUT_SECONDS) as response:
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        return read(response.read(MAX_BYTES + 1), to)


def ask(*, opener: Callable | None = None) -> Offer:
    """What the site says now; CLOSED without a usable answer. Never raises. In a thread of its own, as the question about
    the rollout: neither a name server without an answer nor a slow site is under a socket's timeout."""

    to = next_series()
    if to is None:
        return CLOSED
    answers: list[Offer] = []
    why = ["no reply"]

    def run() -> None:
        try:
            answers.append(_request(to.caramos, opener))
        except Exception as error:   # noqa: BLE001 - whatever went wrong, there is no answer
            why[0] = type(error).__name__

    try:
        thread = threading.Thread(target=run, name="caramos-ota-offer", daemon=True)
        thread.start()
        thread.join(TOTAL_SECONDS)
    except RuntimeError:   # no thread can be started
        pass
    if not answers:
        log_info(f"The offer of CaramOS {to.caramos}: no usable answer ({why[0]}), so there is none")
    return answers[0] if answers else CLOSED


# This computer ----------------------------------------------------------------------------------------------------


def volunteers(path: Path | None = None) -> bool:
    return read_setting(path or SETTINGS_FILE, SETTING) is True


def set_volunteer(wanted: bool, path: Path | None = None) -> None:
    """Write the setting (root), readable by everyone: the Update Center runs as the person."""

    from caramos_ota_update.ledger import replace_file

    path = path or SETTINGS_FILE
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    replace_file(path, SETTINGS_TEXT.format(key=SETTING, value="yes" if wanted else "no").encode("utf-8"), ".caramos-ota")


def lab_role(root: Path = Path("/")) -> str:
    """The part of this computer in a lab, or "": what the lab program wrote, else Veyon's keys. A pupil's computer that
    cannot be told from one at home would be the worst mistake, so a file that cannot be read makes it a pupil's."""

    path = root / LAB_STATE
    try:
        role = json.loads(path.read_text(encoding="utf-8")).get("role")
        if role in (TEACHER, STUDENT):
            return role
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        return STUDENT
    for role, folder in ((TEACHER, "private"), (STUDENT, "public")):
        if any((root / VEYON_KEYS / folder).glob("*")):   # what is in it is for the lab's group alone
            return role
    return ""


def is_open(*, root: Path = Path("/"), opener: Callable | None = None, settings: Path | None = None) -> bool:
    """Whether the site lets this computer go now. Not whether anything on it stands in the way."""

    role = lab_role(root)
    offer = ask(opener=opener)
    if offer.volunteers and volunteers(settings):
        return True
    if role or not offer.percent:
        return False
    try:
        from .rollout import bucket

        return bucket() < offer.percent
    except Exception:   # noqa: BLE001 - a computer without a number has no turn
        return False


def invitation(*, root: Path = Path("/"), opener: Callable | None = None, settings: Path | None = None) -> str:
    """Whom the Update Center invites here, now: NOBODY, THIS_COMPUTER or THE_LAB."""

    # A pupil's computer may go when its administrator says so (is_open), but nobody is invited there: not even the site
    # is asked.
    if next_series() is None or moved_by_mint(root) or upgrading(root) or lab_role(root) == STUDENT \
            or not is_open(root=root, opener=opener, settings=settings):
        return NOBODY
    from .upgrade_look import look

    stops = set(look(root))
    if lab_role(root) == TEACHER:
        return NOBODY if stops else THE_LAB
    return NOBODY if stops else THIS_COMPUTER


# The program ------------------------------------------------------------------------------------------------------


def program_is_ready() -> bool:
    """caramos-upgrade is here in the newest version that apt knows of. Asked without root."""

    from .apt import candidate_version, installed_version, package_status

    installed = installed_version(PACKAGE)
    return package_status(PACKAGE)[0] == "ii" and installed == candidate_version(PACKAGE)


def get_program() -> str:
    """Install caramos-upgrade, or its newer version, from the CaramOS PPA (root, holding the lock, after apt-get update).
    Nothing else changes: what has to be removed or updated for it is a no."""

    if not is_open():
        return NOT_INVITED
    from .apt import install_packages, package_status
    from .own_apps import candidate_from_ppa, simulate

    version = candidate_from_ppa(PACKAGE)
    if version is None:
        log_info(f"{PACKAGE} is not in the CaramOS PPA")
        return NOT_THERE
    wanted = f"{PACKAGE}={version}"
    simulation = simulate([wanted])
    others = [name for name in simulation.installs if name != PACKAGE and package_status(name)[0]]
    if not simulation.ok or simulation.removes or others:
        log_info(f"{wanted} would change more than itself: removes {sorted(simulation.removes)}, updates {sorted(others)}")
        return NOT_ALONE
    return READY if install_packages([wanted], no_remove=True) else NOT_INSTALLED
