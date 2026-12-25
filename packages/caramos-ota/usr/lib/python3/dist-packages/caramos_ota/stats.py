"""How many CaramOS computers are in use each day, and where: once a day, the daily check tells the CaramOS site that
this computer is on. The id it sends changes every day: no two days of a computer can be linked by their ids, and no id
says which computer sent it. The group number of a lab is weaker (org_id).

What is sent
    POST URL with the JSON {"id": ..., "version": "1.5.4.1", "edition": "cinnamon" | "xfce", "setting": ...,
    "role": ..., "org": ...}:
    - id is the hex SHA-256 of /etc/machine-id + ":" + the permanent address of a network card (machine.py; empty
      without one) + ":" + the day (YYYY-MM-DD, UTC) + ":caramos-active". The address is in it from 1.7.0: the computers
      of a lab installed from one disk image have one machine-id, and counted as one until then. Neither the
      machine-id nor the address can be read back from the id alone, and neither is sent, logged or saved. Someone who
      has both the id and the machine-id finds the address by trying, so the machine-id must never be sent anywhere,
      help requests included;
    - version is the CaramOS version, edition the desktop; while a handover to the packages has begun and not ended, the
      version before it (version_to_count), so that nobody takes it for a computer that has been handed over;
    - setting (from 1.5.4.1) says where the computer is used: "school" in a Computer Lab (caramos-lab's state, role
      "teacher" or "student"), "business" in CaramOS Business (/etc/caramos-business/role, "admin" or "employee"),
      "home" otherwise, with no role;
    - org is 16 hex digits of a SHA-256 that the computers of one lab, or of one business, share on that day: the lab's
      pairing code, or the business admin's key fingerprint, with the setting and the day. It tells how many computers
      one place has that day; it changes every day and names no school, company or computer. A lab's days can still be
      linked by trying every pairing code (org_id).
    - wait (from 1.5.4.2), only while a newer CaramOS version waits to install: why the last automatic try did not
      install it, one of the codes of auto_update.REASONS ("no-network": the start had no network, "in-use": someone
      was logged in, "battery", "gave-up", ...) or "failed". Computers that report an old version day after day (1.0.16
      on 2026-12-04) can then be told apart by the reason, which the counts could not show. From 1.7.0 also "rollout",
      "rollout-unreachable", "not-published", "not-downloaded", "ppa-disabled" and "held": a step of the update waits,
      or caramos-ota itself does (its turn in the rollout has not come, or somebody holds it). "half-installed" (from
      1.7.0.2): another package is, and apt installs nothing until it is repaired. "up-byhand" (from
      1.7.0.2) is sent whether a newer version waits or not: Linux Mint's own tool has moved this computer to Mint 27,
      and CaramOS does not update there (release.moved_by_mint).
    - series (from 1.7.0.3): the Ubuntu release that the computer stands on, "noble", or "resolute" on one that Mint's
      tool moved;
    - up (from 1.7.0.3), only while the site asks for it: what stands in the way of the upgrade to CaramOS 2, codes such
      as "disk" or "nvidia470" (upgrade_look.py), as the look of today or yesterday found them. An empty list: nothing;
    - upgrade (from 1.7.0.3), for 30 days after an upgrade to CaramOS 2 ended here: how, in one word ("went-back").
    Nothing else: no host name, user, network address or hardware. The site answers 204 (or 200).

When
    `caramos-ota --check`, which caramos-ota-check.service runs every day as root (and the Update Center when someone
    opens it), calls daily() first: at most once per UTC day (LAST_FILE keeps the last day that was counted), with a
    short timeout. A failure is only logged; the next check tries again. Not on the live USB, whose machine-id is new
    at every start.

The setting
    SETTINGS_FILE (/etc/caramos-ota/stats.conf) with STATS=no turns it off; `sudo caramos-ota --stats on|off` writes it,
    as `--auto-update on|off` writes /etc/caramos-ota/auto-update.conf. Without the file, or with a value it cannot
    read: on. The file says in words what is sent; one that an earlier version wrote and nobody edited gets the words
    of this version at the next check (refresh_settings_text).
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import tempfile
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .constants import STATE_DIR
from .logging_utils import log_info
from . import series
from .release import moved_by_mint

URL = "https://caramos.vietnamlinuxfamily.net/api/active"
SETTINGS_FILE = Path("/etc/caramos-ota/stats.conf")
SETTING = "STATS"
SETTINGS_TEXT = """\
# CaramOS counts the computers in use each day: the daily check sends a number that changes every day (made from this
# computer's id and the address of a network card; neither can be read back from the number alone), the CaramOS
# version, the edition, whether the computer is in a Computer Lab or in CaramOS Business, its role there and a group
# number that also changes every day, the Ubuntu release that CaramOS stands on, and in one word why a newer version is
# not installed yet: rollout, rollout-unreachable, not-published, not-downloaded, ppa-disabled, held, disk, battery,
# metered, in-use, no-network, failed and the like. Before an upgrade to CaramOS 2 also, in single words, what stands in
# its way (a disk that is too full, a graphics driver that is too old and the like), and afterwards how it ended.
# Nothing else.
# no: this count is not sent. Change it with: sudo caramos-ota --stats on|off
{key}={value}
"""
# What 1.5.2, 1.5.4.1, 1.5.4.2 and 1.7.0 wrote, byte for byte: a file with one of them gets the text above. When that text
# changes again, the one it replaces joins them.
OLD_SETTINGS_TEXTS = (
    """\
# CaramOS counts the computers in use each day: the daily check sends a number that changes every day, the CaramOS
# version and the edition, nothing else. no: send nothing. Change it with: sudo caramos-ota --stats on|off
{key}={value}
""",
    """\
# CaramOS counts the computers in use each day: the daily check sends a number that changes every day, the CaramOS
# version, the edition, and whether the computer is in a Computer Lab or in CaramOS Business with a group number that
# also changes every day, nothing else. no: send nothing. Change it with: sudo caramos-ota --stats on|off
{key}={value}
""",
    """\
# CaramOS counts the computers in use each day: the daily check sends a number that changes every day, the CaramOS
# version, the edition, whether the computer is in a Computer Lab or in CaramOS Business with a group number that
# also changes every day, and why a waiting update did not install, nothing else. no: send nothing.
# Change it with: sudo caramos-ota --stats on|off
{key}={value}
""",
    """\
# CaramOS counts the computers in use each day: the daily check sends a number that changes every day (made from this
# computer's id and the address of a network card; neither can be read back from the number alone), the CaramOS
# version, the edition, whether the computer is in a Computer Lab or in CaramOS Business, its role there and a group
# number that also changes every day, and in one word why a newer version is not installed yet: rollout,
# rollout-unreachable, not-published, not-downloaded, ppa-disabled, held, disk, battery, metered, in-use, no-network,
# failed and the like. Nothing else.
# no: this count is not sent. Change it with: sudo caramos-ota --stats on|off
{key}={value}
""",
)
LAST_FILE = STATE_DIR / "stats.json"
UPDATE_STATE = STATE_DIR / "state.json"   # caramos_ota.state's file, only read here
MACHINE_ID = Path("/etc/machine-id")
SALT = "caramos-active"
TIMEOUT_SECONDS = 5
COUNT_SECONDS = 120        # the longest that the whole count may hold the daily check
EDITIONS = ("cinnamon", "xfce")

# Where the computer is used (relative to the root, so that tests give a folder of their own).
LAB_STATE = Path("var/lib/caramos-ota/lab/state.json")              # caramos_lab: {"role", "code", ...}
BUSINESS_ROLE = Path("etc/caramos-business/role")                   # "admin" or "employee"
BUSINESS_ADMIN_KEY = Path("etc/caramos-business/admin-key.pem")      # the admin's Ed25519 key (root only)
BUSINESS_EMPLOYEE = Path("var/lib/caramos-business/agent/admin.json")  # an employee's admin: {"fingerprint", ...}
BUSINESS_HANDED_OVER = Path("var/lib/caramos-business/handed-over.json")  # an old admin, about to stop
HOME, SCHOOL, BUSINESS = "home", "school", "business"
ORG_SALT = "caramos-org"
FINGERPRINT = re.compile(r"^[0-9a-f]{16}$")
LAB_CODE = re.compile(r"^[0-9]{6}$")
ACCEPTED = (200, 201, 202, 204)
REFUSED = 400

# How daily() ended.
OFF = "off"
LIVE = "live"
ALREADY = "already"
SENT = "sent"
FAILED = "failed"
NO_ID = "no-machine-id"
OTHER_DESKTOP = "other-desktop"
UPGRADED = Path("var/lib/caramos/upgraded.json")   # caramos-upgrade: {"code", "time", ...}, how an upgrade ended
UPGRADE_CODE = re.compile(r"[a-z][a-z0-9-]{0,31}")
UPGRADE_DAYS = 30
UP_BYHAND = "up-byhand"         # the word of `wait` for a computer that Linux Mint's tool moved to Mint 27
HANDING_OVER = "handing-over"   # a handover was cut, and nobody knows the version before it

Post = Callable[[str, bytes, float], int]


# The setting ------------------------------------------------------------------------------------------------------


def read_setting(path: Path | None = None) -> bool | None:
    """STATS of the settings file: True, False, or None without the file or a clear value."""

    try:
        text = (path or SETTINGS_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    value = None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw = line.split("=", 1)
        if key.strip() != SETTING:
            continue
        word = raw.strip().strip("\"'").strip().lower()
        value = True if word in ("yes", "true", "on", "1") else False if word in ("no", "false", "off", "0") else None
    return value


def is_enabled(path: Path | None = None) -> bool:
    return read_setting(path) is not False


def set_enabled(enabled: bool, path: Path | None = None) -> None:
    """Write the setting (root): a new file renamed over the old one, readable by everyone."""

    path = path or SETTINGS_FILE
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o644)
            handle.write(SETTINGS_TEXT.format(key=SETTING, value="yes" if enabled else "no"))
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def refresh_settings_text(path: Path | None = None) -> bool:
    """Write a settings file that an earlier version wrote again with this version's words and the same value: True when
    it was one. A file that someone edited stays, and none is made."""

    try:
        written = (path or SETTINGS_FILE).read_bytes()
    except FileNotFoundError:
        return False
    for enabled, value in ((True, "yes"), (False, "no")):
        if any(written == text.format(key=SETTING, value=value).encode("utf-8") for text in OLD_SETTINGS_TEXTS):
            set_enabled(enabled, path)
            return True
    return False


def change_setting(enabled: bool, by: str, path: Path | None = None) -> None:
    set_enabled(enabled, path)
    log_info(f"Daily count of computers in use turned {'on' if enabled else 'off'} by {by}")


# The count --------------------------------------------------------------------------------------------------------


def today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%d")


def machine_id(path: Path | None = None) -> str:
    try:
        return (path or MACHINE_ID).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def daily_id(machine: str, day: str) -> str:
    """The id of this computer for one day: the next day's cannot be told from another computer's."""

    return hashlib.sha256(f"{machine}:{day}:{SALT}".encode("utf-8")).hexdigest()


def _read(root: Path, path: Path) -> str:
    try:
        return (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _json(root: Path, path: Path) -> dict:
    try:
        data = json.loads(_read(root, path) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def admin_fingerprint(pem: bytes) -> str:
    """The CaramOS Business admin's fingerprint, as its machines know it: the first 16 hex digits of the SHA-256 of the
    raw Ed25519 public key (caramos_business.protocol.fingerprint)."""

    from cryptography.hazmat.primitives import serialization

    key = serialization.load_pem_private_key(pem, password=None)
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(public).hexdigest()[:16]


def place(root: Path | None = None) -> tuple[str, str | None, str | None]:
    """Where this computer is used: (setting, role, what its group shares), e.g. ("business", "employee", "<admin
    fingerprint>"), ("school", "student", "<pairing code>") or ("home", None, None). The group is None when it cannot
    be read."""

    root = root or Path("/")
    role = _read(root, BUSINESS_ROLE).strip()
    if role == "admin" and not (root / BUSINESS_HANDED_OVER).exists():
        try:
            group = admin_fingerprint((root / BUSINESS_ADMIN_KEY).read_bytes())
        except Exception:   # noqa: BLE001 - no key file, no cryptography, a broken key: the setting still counts
            group = None
        return BUSINESS, "admin", group
    if role == "employee":
        group = str(_json(root, BUSINESS_EMPLOYEE).get("fingerprint") or "")
        return BUSINESS, "employee", group if FINGERPRINT.match(group) else None
    lab = _json(root, LAB_STATE)
    if lab.get("role") in ("teacher", "student"):
        code = str(lab.get("code") or "")
        return SCHOOL, str(lab["role"]), code if LAB_CODE.match(code) else None
    return HOME, None, None


def org_id(setting: str, group: str, day: str) -> str:
    """The id the computers of one place share on one day; the next day's is another. A lab's group is its pairing code,
    six digits: whoever tries the million codes finds the one behind a lab's number and can link the lab's days. A
    business's group is the fingerprint of its admin's key, 64 bits, too many to try: by this number, only someone who
    knows it (anyone on the company's network can) links the business's days."""

    return hashlib.sha256(f"{setting}:{group}:{day}:{ORG_SALT}".encode("utf-8")).hexdigest()[:16]


def waiting(version: str, path: Path | None = None, rollout_file: Path | None = None) -> str | None:
    """Why the newest update waits: what the last automatic try says, else what caramos-ota's own update waits for;
    None when nothing newer than this computer's version waits or it cannot be read."""

    return _last_try(version, path) or _turn(version, rollout_file)


def version_to_count(version: str, root: Path | None = None) -> str:
    """The version to report. caramos-branding writes the new number into /etc/caramos-release in the middle of the
    handover: until the step has ended, the computer counts at the version before, which the record of the handover
    keeps (handover.begin). "" when the record does not say it. waiting() gets this same version: the update that the
    handover belongs to is then newer than it, so its reason is named also once the packages are in and only the last
    part is left (a check can have repaired them)."""

    from .notices import version_key

    root = root or Path("/")
    try:
        from .handover import begun, begun_record

        if not begun(root):
            return version
        before = (begun_record(root) or {}).get("from")
    except Exception:   # noqa: BLE001 - a broken module does not take the computer out of the count
        from .auto_update import HANDOVER_BEGUN

        before = _json(root, HANDOVER_BEGUN.relative_to("/")).get("from") or version    # the record alone answers
    return before if isinstance(before, str) and version_key(before) is not None else ""


def _last_try(version: str, path: Path | None) -> str | None:
    """The reason of the last automatic try (auto_update.record), or "failed", while the version it was for is newer
    than the one that is counted (version_to_count)."""

    from .auto_update import FAILED as TRY_FAILED, REASONS, SKIPPED, STATUS_KEY, failed_try
    from .notices import version_key

    try:
        state = json.loads((path or UPDATE_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    last = state.get(STATUS_KEY) if isinstance(state, dict) else None
    if not isinstance(last, dict):
        return None
    target, current = version_key(str(last.get("release") or "")), version_key(version)
    if target is None or current is None or target <= current:
        return None    # installed since (also from the Update Center), or an old try
    if failed_try(last):
        return TRY_FAILED    # also through the checks that skip it since
    reason = last.get("reason")
    return reason if last.get("outcome") == SKIPPED and reason in REASONS else None


def _turn(version: str, rollout_file: Path | None) -> str | None:
    """What the rollout gate holds caramos-ota for, or "failed" when its own install failed, while that version is newer
    than this computer's. The gate is imported here: a broken one hides neither the last automatic try nor the count."""

    from .auto_update import REASONS
    from .notices import version_key

    try:
        from .rollout import failed, waiting as held

        release, reason = held(state_file=rollout_file) or ("", "")
        if not release:
            release = failed(state_file=rollout_file) or ""
            reason = FAILED    # caramos-ota's own install failed: no automatic try notes that
    except Exception:   # noqa: BLE001 - nothing to report
        return None
    target, current = version_key(release.split("~")[0]), version_key(version)
    if target is None or current is None or target <= current:
        return None    # installed since
    return reason if reason in REASONS or reason == FAILED else None


def body(machine: str, day: str, version: str, edition: str,
         where: tuple[str, str | None, str | None] | None = None, wait: str | None = None,
         upgrade: dict[str, object] | None = None) -> bytes:
    """The report; without where (it could not be read), the site counts the computer with an unknown setting. Every
    field has its words in SETTINGS_TEXT."""

    data = {"id": daily_id(machine, day), "version": version, "edition": edition}
    if wait:
        data["wait"] = wait
    data.update(upgrade or {})
    if where is None:
        return json.dumps(data, separators=(",", ":")).encode("utf-8")
    setting, role, group = where
    data["setting"] = setting
    if setting != HOME:
        data["role"] = role
        if group:
            data["org"] = org_id(setting, group, day)
    return json.dumps(data, separators=(",", ":")).encode("utf-8")


def about_the_upgrade(root: Path, now: datetime | None = None, look: Path | None = None) -> dict[str, object]:
    """series, up and upgrade, each only when it is known and wanted. None of them ever costs the count."""

    fields: dict[str, object] = {"series": series.base(root).ubuntu}
    try:
        from .upgrade_look import last

        codes = last(now=now, file=look)
        if codes is not None and not moved_by_mint(root):
            fields["up"] = codes
    except Exception:   # noqa: BLE001
        pass
    ended = _json(root, UPGRADED)
    code, at = ended.get("code"), ended.get("time")
    # caramos-upgrade's word for the way back is "returned"; the site knows it as "went-back".
    code = "went-back" if code == "returned" else code
    seconds = (now or datetime.now(timezone.utc)).timestamp()
    if isinstance(code, str) and UPGRADE_CODE.fullmatch(code) and type(at) in (int, float) \
            and 0 <= seconds - at <= UPGRADE_DAYS * 86400:
        fields["upgrade"] = code
    return fields


def last_day(path: Path | None = None) -> str:
    try:
        data = json.loads((path or LAST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return ""
    return str(data.get("last_sent") or "") if isinstance(data, dict) else ""


def remember(day: str, path: Path | None = None) -> None:
    path = path or LAST_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o644)
            json.dump({"last_sent": day}, handle)
            handle.write("\n")
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def url() -> str:
    """The address; CARAMOS_OTA_STATS_URL replaces it in tests on a test computer."""

    return os.environ.get("CARAMOS_OTA_STATS_URL") or URL


def post(address: str, data: bytes, timeout: float) -> int:
    """POST the JSON, without cookies or anything about the computer in the headers: the HTTP status."""

    request = urllib.request.Request(address, data=data, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "caramos-ota"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def daily(version: str, edition: str, *, now: datetime | None = None, sender: Post | None = None,
          settings: Path | None = None, last: Path | None = None, machine: Path | None = None,
          live: Callable[[], bool] | None = None, root: Path | None = None, update_state: Path | None = None,
          rollout_file: Path | None = None, mac: Callable[[], str] | None = None, look: Path | None = None) -> str:
    """Count this computer for today, once (the daily check): how it ended (SENT, ALREADY, OFF, FAILED...)."""

    if not is_enabled(settings):
        return OFF
    if live is None:
        from .auto_update import live_session as live
    if live():
        return LIVE
    day = today(now)
    if last_day(last) == day:
        return ALREADY
    if edition not in EDITIONS:
        return OTHER_DESKTOP
    identity = machine_id(machine)
    if not identity:
        return NO_ID
    try:
        if mac is None:
            from .machine import permanent_mac as mac
        card = mac()
    except Exception:   # noqa: BLE001 - without the card's address the computer still counts, by its machine-id
        card = ""
    computer = f"{identity}:{card}"
    version = version_to_count(version, root)
    if not version:
        log_info("Daily count: a handover has begun here and not ended; counted once it has")
        return HANDING_OVER
    try:
        where = place(root)
    except Exception:   # noqa: BLE001 - a file that cannot be read never stops the count
        where = None
    try:
        wait = UP_BYHAND if moved_by_mint(root or Path("/")) else waiting(version, update_state, rollout_file)
    except Exception:   # noqa: BLE001 - the reason is a detail: the count goes without it
        wait = None
    try:   # a trial version counts under its own number, 2.0.0~test2, and so apart from the release
        from .trial import number
        counted = number(root or Path("/")) or version
    except Exception:   # noqa: BLE001 - a broken module does not take the computer out of the count
        counted = version
    try:
        report = functools.partial(body, computer, day, counted, edition, where, wait)
        status = (sender or post)(url(), report(about_the_upgrade(root or Path("/"), now, look)), TIMEOUT_SECONDS)
        if status == REFUSED:
            # The site refuses a whole report for one field that it does not know: this caramos-ota came before it, or
            # it was put back. The computer still counts, with what every site knows.
            log_info("Daily count: the site does not take the fields about the upgrade; sent without them")
            status = (sender or post)(url(), report(), TIMEOUT_SECONDS)
    except Exception as exc:   # noqa: BLE001 - no network, a timeout, a broken answer: the next check tries again
        log_info(f"Daily count: not sent ({exc.__class__.__name__}); the next check tries again")
        return FAILED
    if status not in ACCEPTED:
        log_info(f"Daily count: the site answered {status}; the next check tries again")
        return FAILED
    try:
        remember(day, last)
    except OSError:
        pass
    log_info(f"Daily count: this computer counted for {day}")
    return SENT


def run_from_check(version: str) -> None:
    """daily() for `caramos-ota --check`: never stops the check, nor holds it longer than COUNT_SECONDS. The check has
    no time limit of its own and updates caramos-ota after this: a count that hangs would keep out its own fix. First
    the words of the settings file, also when the count is off: they say what turning it on would send."""

    thread = threading.Thread(target=_count, args=(version,), name="caramos-ota-count", daemon=True)
    try:
        thread.start()
        thread.join(COUNT_SECONDS)
        if thread.is_alive():
            log_info(f"Daily count: not done after {COUNT_SECONDS} seconds; the check goes on")
    except RuntimeError as exc:   # no thread can be started
        log_info(f"Daily count: skipped ({exc.__class__.__name__})")


def _count(version: str) -> None:
    try:
        refresh_settings_text()
    except Exception as exc:   # noqa: BLE001 - only words: neither the count nor the check waits for them
        log_info(f"Daily count: the text of its settings file was not renewed ({exc.__class__.__name__})")
    try:
        from caramos_ota_update.desktop import current_desktop

        sent = daily(version, current_desktop()) == SENT
    except BaseException as exc:   # noqa: BLE001 - counting must never cost the check; SystemExit too
        log_info(f"Daily count: skipped ({exc.__class__.__name__})")
        return
    if sent:
        # Once a day, and never with the count switched off.
        try:
            from .upgrade_look import after_count

            after_count()
        except BaseException as exc:   # noqa: BLE001 - nor may this
            log_info(f"The look before an upgrade: skipped ({exc.__class__.__name__})")


def status_lines() -> list[str]:
    """For `caramos-ota --status`."""

    sent = last_day()
    return [f"Daily count:          {'on' if is_enabled() else 'off'}" + (f", last counted {sent}" if sent else "")]
