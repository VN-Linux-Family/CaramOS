"""Command-line interface for CaramOS OTA."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from .apt import (
    apt_busy_exit,
    apt_update,
    broken_packages,
    candidate_version,
    configure_once,
    detect_updates,
    drive_full,
    downgrade_package,
    finish_interrupted_dpkg,
    install_packages,
    install_alone,
    installed_version,
    is_installed,
    mend_package_scripts,
    package_status,
    print_repair_result,
    remove_package,
    repair_apt,
    repair_dpkg,
    repairable_packages,
    say_drive_full,
    version_ge,
)
from caramos_ota_update import zalo_update
from caramos_ota_update.desktop import applies
from caramos_ota_update.registry import version_lt

from . import auto_update, stats, system_update
from .app_center import update_installed_app_center
from .look_sets import update_look_sets
from .own_apps import auto_installed, held_packages, mark_auto, update_installed_own_apps
from .constants import (EXIT_APT, EXIT_APT_BUSY, EXIT_CANCEL, EXIT_ERROR, EXIT_LATER, EXIT_LOCK, EXIT_OK, EXIT_PENDING,
                        TOOL_NAME, TOOL_VERSION)
from .errors import OtaError
from .logging_utils import current_log_file, init_log, log_error, log_info, log_warn, now_iso
from .manifest import resolve_update_plan, validate_package_name
from .models import Manifest, ReleaseInfo, UpdatePackage
from .privilege import acquire_lock, current_lock_fd, require_root
from .release import detect_caramos, moved_by_mint, trial_number, upgrade_unfinished, waits_for_the_upgrade
from .release_metadata import PRODUCT_VERSION
from . import repo
from .repo import verify_repo
from .stopping import finishing_before_stopping
from .state import (
    default_state,
    latest_success_transaction,
    load_state,
    save_state,
    state_field,
    update_transaction_status,
    sweep_staging,
)

# Where Linux says which service a process belongs to, and the one of CaramOS Business's agent.
OWN_CGROUP = Path("/proc/self/cgroup")
AGENT_SERVICE = "caramos-business-agent.service"
# Set by this engine for the engine it restarts into after its self-update (self_update_ota_if_needed): the version it
# was. An engine before 1.7 does not set it, and neither its automatic update nor its Update Center knows exit code 11.
PARENT_ENV = "CARAMOS_OTA_PARENT"
# Hidden argument of an Update Center from 1.7 on: it knows exit code 11 (EXIT_PENDING). A window of 1.6.0 that is open
# since before the self-update starts this engine directly, without it (run_migration_update).
KNOWS_PENDING = "--knows-pending"


def tool_version() -> str:
    """TOOL_VERSION, or on a trial version its own number beside it: the source's number is the release's, which a
    test build (2.0.0~test1) does not change."""

    number = trial_number()
    return f"{TOOL_VERSION} (trial version {number})" if number else TOOL_VERSION


def banner() -> None:
    """Print the CLI banner."""

    title = f"CaramOS OTA Updater v{tool_version()}"
    border = "═" * (len(title) + 8)
    print(f"╔{border}╗")
    print(f"║    {title}    ║")
    print(f"╚{border}╝")
    print()


def show_updates(updates: list[UpdatePackage]) -> None:
    """Print the migration update summary table."""

    if not updates:
        print("No CaramOS migration updates are available.")
        return
    print("Available CaramOS migration update:\n")
    print(f"  {'Item':35} {'Current':12} Target")
    print("  ─────────────────────────────────────────────────────")
    for update in updates:
        print(f"  {update.name:35} {update.current_version:12} {update.available_version}")
    print(f"\nTarget release: {updates[-1].available_version}")


# How long a question to the rollout gate may take. The request to the site ends after 20 seconds (rollout.py); the rest
# is for a slow disk, because a stop that arrives too late does not hold.
GATE_SECONDS = 180
GATE_THREAD = "caramos-ota-gate"


def gate(name: str, *args: Any, default: Any, **kwargs: Any) -> Any:
    """What this function of caramos_ota.rollout says, or default when the gate is broken in any way: it cannot be
    loaded, it raises, or it does not end within GATE_SECONDS. Never raises.

    Nothing else here may use that module: an error in it must never stop the self-update that brings its fix. The
    question runs in a thread of its own because the check has no time limit: one that never ends would keep every later
    check from starting. While one still runs, the next ones get their default at once. (A thread that hangs inside the
    kernel, as on a dead disk, still keeps this program from ending, though not from updating caramos-ota.)"""

    said: list[Any] = []
    broken: list[str] = []

    def ask() -> None:
        try:
            from . import rollout

            said.append(getattr(rollout, name)(*args, **kwargs))
        except BaseException as error:   # noqa: BLE001 - SystemExit too
            # Not the words of the error: they could hold something that must not be in the log.
            broken.append(type(error).__name__)

    if any(thread.name == GATE_THREAD for thread in threading.enumerate()):
        log_warn(f"Rollout: {name} was not asked (an earlier question has no answer yet)")
        return default
    try:
        thread = threading.Thread(target=ask, name=GATE_THREAD, daemon=True)
        thread.start()
        thread.join(GATE_SECONDS)
    except RuntimeError as error:   # no thread can be started
        broken.append(type(error).__name__)
    if said:
        return said[0]
    log_warn(f"Rollout: {name} failed ({broken[0] if broken else 'no answer in time'})")
    return default


# How long the repair of what a power cut left unfinished may take (unfinished.py): a --fix-broken install of a whole
# set on a slow computer takes minutes. Its module has to load within GATE_SECONDS. Then the check goes on without it,
# so that a repair that hangs does not keep the self-update away; but not while apt or dpkg is still at work, because
# systemd kills what is left of the unit when this program ends. The unit's 12 hours are the last limit.
REPAIR_SECONDS = 3600
# How often it looks whether apt is still at work, and how long the repair has to end once apt has.
REPAIR_GRACE_SECONDS = 10
REPAIR_THREAD = "caramos-ota-repair"


def repair_unfinished(*, downloaded_only: bool) -> tuple[bool, dict[str, str]]:
    """unfinished.repair: (whether to look again later in this check, what goes in with caramos-ota's next version).
    (False, {}) when that module is broken in any way: it cannot be loaded, it raises or ends the program, its answer
    is not of that form, it does not load within GATE_SECONDS or does not end within REPAIR_SECONDS (while apt or dpkg
    is at work it is waited for longer). Never raises. A shutdown meanwhile waits until it is done (stopping.py), as
    for every install."""

    said: list[tuple[bool, dict[str, str]]] = []
    broken: list[str] = []
    loaded = threading.Event()

    def run() -> None:
        try:
            from . import unfinished

            loaded.set()
            found, result = unfinished.repair(downloaded_only=downloaded_only)
            result = dict(result)
            if not all(isinstance(text, str) for item in result.items() for text in item):
                raise TypeError("a name or a version is not text")
            said.append((bool(found), result))
        except BaseException as error:   # noqa: BLE001 - SystemExit too
            broken.append(type(error).__name__)
        finally:
            loaded.set()

    if any(thread.name == REPAIR_THREAD for thread in threading.enumerate()):
        log_warn("Unfinished packages were not looked at (an earlier repair has not ended)")
        return False, {}
    with finishing_before_stopping("repairing unfinished packages"):
        try:
            thread = threading.Thread(target=run, name=REPAIR_THREAD, daemon=True)
            thread.start()
            if loaded.wait(GATE_SECONDS):
                thread.join(REPAIR_SECONDS)
                if thread.is_alive() and auto_update.apt_busy():
                    log_warn("The repair of unfinished packages takes long, and apt or dpkg is still at work: "
                             "waiting for it")
                    while thread.is_alive() and auto_update.apt_busy():
                        thread.join(REPAIR_GRACE_SECONDS)
                    thread.join(REPAIR_GRACE_SECONDS)
        except RuntimeError as error:   # no thread can be started
            broken.append(type(error).__name__)
    if said:
        return said[0]
    log_warn(f"Unfinished packages were not repaired ({broken[0] if broken else 'no end in time'})")
    return False, {}


def self_update_gate(installed: str, *, repair: bool = False) -> tuple[str, bool, str]:
    """(the version of caramos-ota to install, whether to install it now, why not). No version when there is nothing
    newer than the installed one. Only a gate that says wait holds it: one that cannot answer lets it through.

    repair: packages that a power cut broke go in with this version (unfinished.py). Such a computer does not wait for
    its turn, as an update started by hand (rollout.decide's manual), but a stop holds it: until the fixed release is
    there, apt refuses everything else on it, security updates included."""

    candidate = candidate_version("caramos-ota")
    if candidate in ("", "(none)"):
        return "", True, ""    # APT could not say: what the gate remembers stays
    if version_ge(installed, candidate):
        gate("up_to_date", default=None)    # the version that waited was installed by hand, or taken off the PPA
        return "", True, ""
    decision = gate("decide", candidate, asker="self-update", manual=repair, default=None)
    go = getattr(decision, "go", None)
    if go is False:
        return candidate, False, str(getattr(decision, "reason", ""))
    if go is not True:
        log_warn(f"Rollout: no answer about caramos-ota {candidate}, so it is installed")
    return candidate, True, ""


def ota_on_hold() -> bool:
    """A hold on caramos-ota is someone's choice (a school lab frozen for its exams). dpkg's own state counts too:
    apt-mark can fail."""

    return "caramos-ota" in held_packages() or package_status("caramos-ota")[0].startswith("h")


def _(message: str) -> str:
    """i18n's, loaded only when there is something to translate: a broken i18n must not keep the next caramos-ota out."""

    try:
        from .i18n import _ as translated

        return translated(message)
    except Exception:   # noqa: BLE001 - the English words
        return message


def why_it_waits(reason: str, detail: str = "") -> str:
    """The sentence for a wait, in the language of whoever runs this (wait_words.py); "" when there is none, or when it
    cannot be said: words never stop a check."""

    try:
        from .wait_words import sentence

        return sentence(reason, detail)
    except Exception as error:   # noqa: BLE001
        log_warn(f"Could not word why the update waits ({reason}): {error}")
        return ""


def moved_sentence() -> str:
    """For a computer that Linux Mint's tool moved to Mint 27, or began to (release.moved_by_mint)."""

    if upgrade_unfinished():
        return _("Linux Mint's own tool has started moving this computer to Mint 27 but has not finished, so CaramOS "
                 "updates are paused here for now. To go back, open Timeshift and restore a snapshot from before the "
                 "upgrade. If there is none, write to us in Feedback & Help.")
    return _("CaramOS 1.7 does not support Linux Mint 27, so CaramOS does not update here any more. Your own files are "
             "still there. To get CaramOS back, open Timeshift and restore a snapshot from before the upgrade. If "
             "there is none, write to us in Feedback & Help.")


def upgrade_sentence() -> str:
    """For a computer that caramos-upgrade is taking to the next CaramOS (release.waits_for_the_upgrade)."""

    return _("This computer is about to be upgraded to CaramOS 2, so other updates are paused. They resume once the "
             "upgrade is finished or called off.")


def upgrade_offer_command(word: str) -> int:
    """`--upgrade-offer on|off|ask`. ask ends with 0 when this computer may go to the next CaramOS now, else with 1:
    caramos-upgrade asks before it gets the computer ready for the restart."""

    from . import upgrade_offer

    init_log()
    if word == "ask":
        is_open = upgrade_offer.is_open()
        print("This computer is invited to CaramOS 2." if is_open else "This computer is not invited to CaramOS 2 now.")
        return EXIT_OK if is_open else EXIT_ERROR
    upgrade_offer.set_volunteer(word == "on")
    log_info(f"Early invitation to CaramOS 2 turned {word} by {auto_update.caller()}")
    print(f"The early invitation to CaramOS 2 is {word}.")
    return EXIT_OK


def get_upgrade() -> int:
    """`--get-upgrade`, the lock held: install caramos-upgrade, which upgrades nothing by itself."""

    from . import upgrade_offer

    if moved_by_mint():
        print(moved_sentence())
        return EXIT_ERROR
    if waits_for_the_upgrade():
        return EXIT_OK    # it is here, and at work
    verify_repo()
    apt_update()
    ended = upgrade_offer.get_program()
    log_info(f"caramos-upgrade: {ended}")
    if ended == upgrade_offer.READY:
        print("caramos-upgrade is ready.")
        return EXIT_OK
    if ended == upgrade_offer.NOT_INVITED:    # closed since the Update Center drew its row: nothing went wrong
        print("This computer is not invited to CaramOS 2 now.")
        return EXIT_PENDING
    if auto_update.apt_busy():
        return EXIT_APT_BUSY
    print(f"caramos-upgrade was not installed ({ended}).")
    return EXIT_APT


def open_upgrade() -> int:
    """`--get-upgrade --open`: the window of caramos-upgrade, for the person whose password pkexec has just asked for
    (PKEXEC_UID). It opens from a unit of its own, so this command ends at once."""

    from . import upgrade_offer

    try:
        opened = subprocess.run([upgrade_offer.PROGRAM, "--window"], stdin=subprocess.DEVNULL, check=False).returncode == 0
    except OSError:
        opened = False
    if not opened:
        print("The window of caramos-upgrade did not open.")
    return EXIT_OK if opened else EXIT_ERROR


def self_update_waits(candidate: str, reason: str) -> None:
    """The check of a computer whose turn for this caramos-ota has not come, or where somebody holds it. What installing
    it did on the way is done without it: a package that dpkg left unfinished is finished, or every later install would
    fail."""

    release = gate("release_of", candidate, default=candidate)
    gate("remember_wait", release, reason, default=None)
    if reason == auto_update.HELD:
        log_info(f"caramos-ota is on hold: CaramOS {release} waits, and the other CaramOS packages update only as far "
                 "as this version lists them")
        print(_("caramos-ota is on hold, so CaramOS %s cannot be installed, and the other CaramOS packages update "
                "only as far as the version you have allows. To release it, run: "
                "sudo apt-mark unhold caramos-ota") % release)
    else:
        # Not inside the f-string, where xgettext does not look.
        words = _("CaramOS %s is not installed yet.") % release
        print(f"{words} {why_it_waits(reason)}".rstrip())
    with finishing_before_stopping("finishing an unfinished install"):
        finish_interrupted_dpkg()
        repairs = repairable_packages()
        if repairs:
            log_info(f"Installing {', '.join(repairs)}: dpkg could not finish its installed version")
            if not install_packages(repairs):
                log_warn(f"Could not repair {', '.join(repairs)}; the next check tries again")
        elif broken_packages():
            configure_once()
        update_installed_app_center()


def auto_marks(names: list[str]) -> list[str]:
    """Those of the names that APT marked as automatically installed, so that the marks can be put back after an
    install that names them; none when apt-mark cannot say (the install goes on)."""

    if not names:
        return []
    try:
        return sorted(auto_installed(names))
    except Exception as error:   # noqa: BLE001
        log_warn(f"Could not read the automatic marks of {', '.join(names)}: {error}")
        return []


def install_ota(decided: str, *, second_look: bool, together: dict[str, str] | None = None) -> str:
    """apt-get install of caramos-ota in the version the gate decided on ("": whatever APT has), of the packages
    that only a newer version repairs, and of `together`: what a power cut broke and this version repairs
    (unfinished.py), only with a decided version. The caller keeps a shutdown waiting meanwhile.

    "" when that worked. When the decided version is gone from the PPA, the one that is there now, for a second look;
    in the second look, and whatever else goes wrong, the program ends. Before it ends, caramos-ota goes in with dpkg
    alone (apt.install_alone) when apt refused it: whatever state the other packages are in, its next version must be
    able to come, or their fix never does."""

    repairs = repairable_packages()
    if repairs:
        log_info(f"Also installing {', '.join(repairs)}: dpkg could not finish its installed version")
    extra = [f"{name}={version}" for name, version in sorted((together or {}).items())
             if decided and name != "caramos-ota" and name not in repairs]
    # caramos-ota that dpkg left half-installed, with nothing newer: apt says it is the newest version already.
    reinstall = not decided and package_status("caramos-ota")[0][2:3] == "R"
    # Without the repair, the command is the one of 1.6.
    options = {**({"no_remove": True} if extra else {}), **({"reinstall": True} if reinstall else {})}
    was_auto = auto_marks([spec.partition("=")[0] for spec in extra])
    # The version by name, whatever another program does to APT's lists meanwhile.
    try:
        if install_packages([f"caramos-ota={decided}" if decided else "caramos-ota", *repairs, *extra], **options):
            return ""
    finally:
        if was_auto:
            mark_auto(was_auto)
    # apt-get also configures every package dpkg left unfinished; one that keeps failing (a driver whose
    # module does not build) fails each install, though caramos-ota itself was installed.
    offered = candidate_version("caramos-ota")
    candidate = decided or offered
    if candidate not in ("", "(none)") and is_installed("caramos-ota", candidate):
        broken = ", ".join(broken_packages()) or "?"
        log_warn(f"caramos-ota is up to date, but dpkg could not finish these packages: {broken}")
        print(f"Warning: these packages are not fully installed and need a repair: {broken}")
        return ""
    if auto_update.apt_busy():
        # Another program kept dpkg's lock longer than apt waited for it (ticket H-1272).
        apt_busy_exit()
    if decided and not second_look and offered not in ("", "(none)", decided):
        return offered
    if candidate not in ("", "(none)"):
        if ota_on_hold():
            # Since the check asked (self_update_ota_if_needed). dpkg would overrule it.
            log_info("caramos-ota is on hold: it is not installed with dpkg alone")
        elif install_alone("caramos-ota", candidate):
            broken = ", ".join(broken_packages()) or "?"
            log_warn(f"apt refused the update, and caramos-ota {candidate} went in with dpkg alone; "
                     f"these packages are broken: {broken}")
            print(f"Warning: caramos-ota was updated, but these packages are not fully installed: {broken}")
            return ""
    if candidate not in ("", "(none)"):
        gate("remember_failed", gate("release_of", candidate, default=candidate), default=None)    # the daily count
    log_error("OTA self-update failed")
    if drive_full():
        say_drive_full()
    print("Error: Failed to update caramos-ota before checking/running migrations.")
    print(f"Log: {current_log_file()}")
    raise SystemExit(EXIT_APT)


def self_update_ota_if_needed(*, skip_self_update: bool, reexec_args: list[str], running: str | None = None,
                              repair: bool = False) -> None:
    """Upgrade caramos-ota first and re-exec into the new code when changed, once its turn in the rollout has come.

    running: only for the second look, when the version that was decided is gone from the PPA: the version this program
    was started from. Another program may have installed the new one meanwhile. repair: the repair at the start of the
    check found CaramOS packages broken, or could not look; it runs again here, with the network, and what only the
    next release repairs goes in with it."""

    if skip_self_update:
        log_info("Skipping OTA self-update because --skip-self-update is set")
        return
    together = repair_unfinished(downloaded_only=False)[1] if repair else {}

    installed = installed_version("caramos-ota")
    before = installed if running is None else running
    print("Updating CaramOS OTA engine first...")
    log_info(f"OTA self-update before version: {installed or '(not installed)'}")
    decided, go, reason = self_update_gate(installed, repair=bool(together))
    if go and decided and ota_on_hold():
        go, reason = False, auto_update.HELD    # no error, and the other packages go on, as far as its list has them
        if together:
            broken = (f"Not completely installed, and only the caramos-ota that is held back repairs them: "
                      f"{', '.join(sorted(together))}")
            log_warn(broken)
            print(f"Warning: {broken}")
    if not go:
        self_update_waits(decided, reason)
        return
    if decided:
        gate("forget_wait", default=None)
    # A shutdown now waits for apt and dpkg to finish (stopping.py); dpkg left half-way by an earlier one, or by a
    # power cut, is finished first, or APT would refuse this install and every later one (tickets H-1218, H-1221).
    with finishing_before_stopping("installing the update engine"):
        finish_interrupted_dpkg()
        replacement = install_ota(decided, second_look=running is not None, together=together)
        if not replacement:
            update_installed_app_center()
    if replacement:
        # The PPA keeps one version of caramos-ota. While apt-get waited for dpkg's lock, the program that held it
        # (Linux Mint's Update Manager) fetched the lists again, and they have another version now: a new question for
        # the gate. Out here a shutdown can stop it.
        log_info(f"caramos-ota {decided} is gone from the PPA, which has {replacement} now")
        self_update_ota_if_needed(skip_self_update=False, reexec_args=reexec_args, running=before, repair=repair)
        return
    after = installed_version("caramos-ota")
    log_info(f"OTA self-update after version: {after or '(not installed)'}")
    if decided and after == decided:
        gate("up_to_date", default=None)
    if before == after:
        print("CaramOS OTA engine is already up to date.")
        return

    print(f"CaramOS OTA engine updated: {before or '(none)'} → {after}")
    print("Restarting updater with the new OTA engine...")
    log_info("Re-execing caramos-ota after self-update: " + " ".join(reexec_args))
    # execv drops what Python still buffers: the Update Center reads this output through a pipe, where
    # everything printed before the restart (a broken package's warning too) was lost.
    sys.stdout.flush()
    sys.stderr.flush()
    # The new engine may end with EXIT_PENDING only for a caller that knows it (run_migration_update).
    os.environ[PARENT_ENV] = TOOL_VERSION
    os.execv("/usr/bin/caramos-ota", reexec_args)


def in_terminal() -> bool:
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):   # no stdin, or a closed one
        return False


def from_the_agent() -> bool:
    """Whether this process runs in the service of caramos-business's agent."""

    try:
        return f"/{AGENT_SERVICE}" in OWN_CGROUP.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def started_by_hand(args: argparse.Namespace) -> bool:
    """Whether somebody started this check or update, and not the timer or the automatic update. The Update Center
    checks through pkexec, a terminal has sudo; the restart after a self-update keeps the environment. A root shell has
    its terminal, and the agent of CaramOS Business, which updates when the company's administrator says so, its
    service."""

    if selected_action(args) == "check":
        return bool(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or in_terminal() or from_the_agent())
    return not args.unattended


ON_PACKAGES_THREAD = "caramos-ota-on-packages"


def on_packages() -> bool:
    """Whether this computer runs on the CaramOS packages (seed.runs_on_packages): not one of 1.x, nor one whose
    handover has begun and not ended. False when that cannot be told: its module is missing, raises, ends the program or
    does not answer within GATE_SECONDS (as gate(): a module that hangs must not keep later checks from starting).
    Never raises."""

    said: list[Any] = []

    def ask() -> None:
        try:
            from caramos_ota_update.seed import runs_on_packages   # not above: the engine starts without it

            said.append(bool(runs_on_packages()))
        except BaseException as error:   # noqa: BLE001 - SystemExit too
            said.append(error)

    if any(thread.name == ON_PACKAGES_THREAD for thread in threading.enumerate()):
        log_warn("Cannot tell whether this computer runs on packages: an earlier question has no answer yet")
        return False
    try:
        thread = threading.Thread(target=ask, name=ON_PACKAGES_THREAD, daemon=True)
        thread.start()
        thread.join(GATE_SECONDS)
    except RuntimeError as error:   # no thread can be started
        said.append(error)
    if said and isinstance(said[0], bool):
        return said[0]
    # Then everything goes as up to 1.7.0.
    why = f"{type(said[0]).__name__}: {said[0]}" if said else "no answer in time"
    log_warn(f"Cannot tell whether this computer runs on packages: {why}")
    return False


def desktop_waits(args: argparse.Namespace, version: str) -> bool:
    """Whether the packages of caramos-desktop wait until somebody clicks Update: automatic updates are off, and this
    run is the timer's check or that of an Update Center, which looks for a version and then offers it. An
    administrator's own `caramos-ota --check` in a terminal and that of CaramOS Business's agent install as before.

    Only while the computer's version (`version`, /etc/caramos-release, which caramos-branding writes) is older than
    this caramos-ota's: that is when the Update Center has something to offer. A rebuild of the same version, or what an
    Update left out, would wait unseen for good. And only on a computer that runs on packages: a handover that has begun
    ends by itself."""

    if auto_update.is_enabled():
        return False
    from_window = selected_action(args) == "check" and bool(os.environ.get("PKEXEC_UID")) and not in_terminal()
    if started_by_hand(args) and not from_window:
        return False
    return on_packages() and version_lt(version, PRODUCT_VERSION)


def release_now(before: ReleaseInfo) -> ReleaseInfo:
    """The release after the packages went in: caramos-branding writes the new number. With the one from the start of
    this run, the update that just went in would be offered again. Only on a computer that runs on packages."""

    from . import notices

    changed = notices.release_version(notices.RELEASE_FILE) not in ("", before.version) and on_packages()
    return detect_caramos() if changed else before


def update_own_apps(*, repair: bool = False, by_hand: bool = False, desktop_waits: bool = False,
                    update: bool = False, unattended: bool = False, old_parent: bool = False,
                    knows_pending: bool = False) -> dict[str, Any]:
    """Every installed package whose newer version comes from the CaramOS PPA updates with CaramOS (own_apps.py); so do
    CaramOS Looks' sets installed for every account (look_sets.py).

    Called after self_update_ota_if_needed, not inside it, so that it runs in the engine the self-update just
    installed: the one before 1.5.4 re-execs into it with --skip-self-update and has no such step, so the first check
    that brings 1.5.4 would otherwise leave the apps for the next day's check. repair: the repair at the start found
    CaramOS packages broken, or could not look; it runs again first, where this caramos-ota's list counts. by_hand:
    started_by_hand(). desktop_waits: desktop_waits(); never while the set needs its repair, which a newer version may
    be (a set cut between two of its packages leaves all of them `ii`). update: this run is the update, not a check;
    when the desktop packages could not be installed it ends as failed, and when they wait (the rollout gate, its
    silence, the moment) it ends as waiting (desktop_waits_in_update), or the version would rise without them; except
    when caramos-branding went in and another of them did not: branding writes the version, and the next check
    installs the rest. unattended, old_parent, knows_pending: as for run_migration_update.

    Returns why the packages of caramos-desktop were not tried (own_apps' `held`): a check hands its "turn" to
    auto_update.record_turn."""

    if repair:
        repair_unfinished(downloaded_only=False)
    with finishing_before_stopping("updating the CaramOS packages"):
        left_out: list[str] = []
        held: dict[str, Any] = {}
        update_installed_own_apps(by_hand=by_hand, desktop_waits=desktop_waits and not repair, left_out=left_out,
                                  held=held)
    update_look_sets(by_hand=by_hand)
    if not update or not (left_out or held) or not on_packages():
        return held
    if left_out or "error" in held:
        if auto_update.apt_busy():
            apt_busy_exit()
        what = ", ".join(left_out) or "the CaramOS packages"
        log_error(f"The update failed: {what} could not be installed{'' if left_out else ': ' + str(held['error'])}")
        print(f"Error: could not install {what}.")
        print(f"Log: {current_log_file()}")
        raise SystemExit(EXIT_APT)
    desktop_waits_in_update(str(held.get("reason") or ""), str(held.get("detail") or ""), held.get("names") or [],
                            unattended=unattended, old_parent=old_parent, knows_pending=knows_pending)
    return held   # not reached: it ends the run


def desktop_waits_in_update(reason: str, detail: str, names: list[str], *, unattended: bool, old_parent: bool,
                            knows_pending: bool) -> None:
    """An Update in which the packages of caramos-desktop wait (the rollout gate said wait, also at 0 %, or did not
    answer; the moment is not right): nothing of the version changed, so it ends as a migration that waits does, and the
    runner does not write the new version. The wait goes into state.json as the runner writes one
    (mark_transaction_pending), where the Update Center and the automatic update read why (auto_update.pending_wait).
    What the rest of an Update does after the packages is done here too: Zalo's resume and last_check.

    With automatic updates off, a wait at the rollout gate (the release stopped, or the gate without an answer) is no
    "part" of anything and nothing installs it by itself: the words say that nothing was installed and that the Update
    Center tells when it comes (wait_words.until_a_click), and the wait is recorded for the login
    (auto_update.record_turn), which then does not open the Update Center for it at every login."""

    log_info(f"The update waits: {', '.join(names) or 'the CaramOS packages'} ({reason or 'no reason known'}); "
             "the version stays")
    try:
        from caramos_ota_update.state import mark_transaction_pending, start_transaction

        transaction = start_transaction(target_version=PRODUCT_VERSION, migration_ids=[])
        mark_transaction_pending(transaction_id=transaction, pending=[
            {"id": name, "reason": reason, "detail": detail} for name in names or ["caramos-desktop"]])
    except Exception as error:   # noqa: BLE001 - only the reason's words are lost; it still waits
        log_warn(f"Could not write why the update waits: {type(error).__name__}: {error}")
    zalo_update.resume_in_background()
    try:
        state = load_state()
        state["last_check"] = now_iso()
        save_state(state)
    except Exception as error:   # noqa: BLE001 - the next check writes it
        log_warn(f"Could not write the time of this check: {type(error).__name__}: {error}")
    whole = reason in (auto_update.ROLLOUT, auto_update.ROLLOUT_UNREACHABLE) and not auto_update.is_enabled()
    end_waiting(reason, detail, unattended=unattended, old_parent=old_parent, knows_pending=knows_pending,
                turn=reason, whole=whole)


def until_a_click(reason: str) -> str:
    """The words of an Update that installed nothing and waits for a click (wait_words.until_a_click); "" when they
    cannot be said."""

    try:
        from .wait_words import until_a_click as words

        return " ".join(words(reason))
    except Exception as error:   # noqa: BLE001
        log_warn(f"Could not word why the update waits ({reason}): {error}")
        return ""


def end_waiting(reason: str, detail: str, *, unattended: bool, old_parent: bool, knows_pending: bool,
                turn: str = "", whole: bool = False) -> None:
    """End an update of which a part waits: its words, what is left offered, and EXIT_PENDING for a caller that knows
    it (run_migration_update). whole: nothing of it went in, and only a click installs it (desktop_waits_in_update).
    turn: as for offer_what_is_left."""

    words = until_a_click(reason) if whole else ""
    if words:
        print(words)
    elif reason:
        print(f"{_('Part of this update is not installed yet.')} {why_it_waits(reason, detail)}".rstrip())
    else:
        print(_("Part of this update is not installed yet."))
    offer_what_is_left(unattended=unattended, turn=turn)
    code = EXIT_PENDING
    if old_parent:
        code = EXIT_LOCK if unattended else EXIT_OK
        log_info(f"Started by an engine before 1.7 ({PARENT_ENV} is not set): exit code {code} instead of "
                 f"{EXIT_PENDING}")
    elif not unattended and not knows_pending:
        code = EXIT_OK
        log_info(f"Started without {KNOWS_PENDING}: exit code {code} instead of {EXIT_PENDING}")
    raise SystemExit(code)


def finish_outside_packages() -> None:
    """WPS Office left half-configured by its own scripts (ticket H-1252) failed every apt-get run: repaired and
    finished, after self_update_ota_if_needed for the same reason as update_own_apps."""

    with finishing_before_stopping("finishing an unfinished install"):
        mend_package_scripts()


def offer_what_is_left(*, unattended: bool, turn: str = "") -> None:
    """After a run in which part of the update waits or was left out: state.json offers only what is left, detected
    again from what the runner wrote there (this process holds an older copy). A run by hand also settles a failed
    automatic try, also one that a later check has only recorded as FAILED_BEFORE: it got past the failure, or the step
    that failed now waits, and the automatic update tries the rest again. An automatic run records its own try
    (auto_update.install). turn: why the packages of caramos-desktop wait at the rollout gate, for record_turn."""

    try:
        state = load_state()
        detect_updates(detect_caramos(), state)
    except (Exception, SystemExit) as exc:   # noqa: BLE001 - the run itself is over; the next check detects again
        log_warn(f"Could not detect what is left of the update: {exc}")
        return
    if not unattended:
        auto_update.record_turn(turn)   # this run wrote last_check too, as a check does
    last = state.get(auto_update.STATUS_KEY)
    left = state.get("available_update")
    if unattended or not isinstance(last, dict) or not auto_update.has_failed(last):
        return
    if isinstance(left, dict):
        auto_update.record(auto_update.SKIPPED, left, *auto_update.pending_wait(state), step_failed=False,
                           failed=False)
        log_info("The failed automatic try is settled: part of the update waits")


def run_migration_update(target_version: str, *, dry_run: bool, unattended: bool = False,
                         old_parent: bool = False, knows_pending: bool = False, only: str = "") -> None:
    """Invoke caramos-ota-update for the target CaramOS version (only: for this one migration).

    When part of the update waits, the exit code is EXIT_PENDING only for a caller that knows it. An automatic update
    does, unless old_parent: this engine was restarted after its self-update by one before 1.7. That one hears
    EXIT_LOCK instead ("another run is busy", tried again in 15 minutes by the new engine). A run by hand hears
    EXIT_PENDING only with knows_pending (KNOWS_PENDING) and without old_parent, else EXIT_OK: an Update Center up to
    1.6 would say "Could not update". The next check offers what is left."""

    command = ["/usr/bin/caramos-ota-update", "--target", target_version]
    run_options: dict[str, Any] = {"check": False, "text": True}
    if unattended:
        command.append("--unattended")
    if dry_run:
        command.append("--dry-run")
    else:
        lock_fd = current_lock_fd()
        command.extend(["--lock-fd", str(lock_fd)])
        run_options["pass_fds"] = (lock_fd,)
    if only:
        command.extend(["--only", only])
    log_info("Running updater: " + " ".join(command))
    result = subprocess.run(command, **run_options)
    if result.returncode == EXIT_LATER:
        # The update at start-up reached its time limit between two migrations.
        log_info("caramos-ota-update stopped at the time limit; the rest runs at the next start")
        print("The rest of the update runs at the next start.")
        raise SystemExit(EXIT_LATER)
    if result.returncode == EXIT_PENDING:
        # A step waits: not a failure; the next check runs it again. Whether it then goes depends on why: a hold or a
        # switched-off source waits for the person, so the reason is said, never a promise (plan 4b, Task 8).
        try:
            reason, detail = auto_update.pending_wait(load_state())
        except Exception as exc:   # the words only: the exit code stays EXIT_PENDING whatever state.json holds
            log_warn(f"Could not read why the update waits: {exc}")
            reason = detail = ""
        log_info(f"caramos-ota-update: part of the update waits ({reason or 'no reason known'}); "
                 "the next check tries again")
        end_waiting(reason, detail, unattended=unattended, old_parent=old_parent, knows_pending=knows_pending)
    if result.returncode != 0:
        log_error(f"caramos-ota-update failed with exit code {result.returncode}")
        print("Error: Migration update failed.")
        print(f"Log: {current_log_file()}")
        raise SystemExit(result.returncode)


def do_upgrade(
    manifest: Manifest,
    updates: list[UpdatePackage],
    auto_yes: bool,
    unattended: bool = False,
    old_parent: bool = False,
    knows_pending: bool = False,
) -> None:
    """Run the migration-driven OTA upgrade (old_parent, knows_pending: run_migration_update)."""

    target_version = manifest.release
    print(f"CaramOS target version: {target_version}")
    if updates:
        show_updates(updates)
        print()
    if not auto_yes:
        answer = input(f"Update CaramOS to {target_version}? [Y/n] ")
        if answer.lower().startswith("n"):
            print("Update cancelled.")
            log_info("User cancelled update")
            raise SystemExit(EXIT_CANCEL)

    run_migration_update(target_version, dry_run=False, unattended=unattended, old_parent=old_parent,
                         knows_pending=knows_pending)
    print("\nUpdate complete.")
    print(f"CaramOS is now on version {target_version}.")


def do_offline_step(release_info: ReleaseInfo) -> None:
    """`--upgrade --yes --unattended --offline`: the handover's step alone, without a network, at a start before anyone
    can log in (auto_update.boot_run). What a cut left is repaired with the files apt has, then the step runs. Nothing
    asks the PPA, updates caramos-ota or an app, or counts as a check; the other changes of the plan stay offered.
    The start's own repair was left out or did not end (auto_update.NO_REPAIR_ENV): the same is not started again."""

    if os.environ.get(auto_update.NO_REPAIR_ENV) == "1":
        log_warn("--offline: the repair of this start did not end; the step configures what it needs itself")
    else:
        repair_unfinished(downloaded_only=True)
    plan = resolve_update_plan(release_info)
    # Here: nothing that this module loads at its start may need the handover's module.
    from . import handover

    step = handover.step_in(plan)
    if step is None:
        print("Error: --offline is only for the handover to the CaramOS packages, which this update does not have.")
        log_error("--offline: the handover's step is not in the update")
        raise SystemExit(EXIT_ERROR)
    run_migration_update(plan.target_version, dry_run=False, unattended=True, only=step.migration_id)
    # One for the other edition went along with the step (runner --only): the version rose as when nothing else was.
    if all(item is step or not applies(item.desktops) for item in plan.migrations):
        print("\nUpdate complete.")
        print(f"CaramOS is now on version {plan.target_version}.")
        return
    print("\nThis part of the update is complete.")
    offer_what_is_left(unattended=True)


def note_missing_source(state: dict[str, Any]) -> None:
    """H9 of plan 4b: with the CaramOS PPA's source gone, verify_repo() ends the check before any step could say why
    the waiting update does not come. Record it as the wait ppa-disabled first, so that the Update Center shows it with
    its button (caramos_ota.ppa_source). Not without the keyring: verify_repo() stops on that, and the button would not
    help. A source switched off is still listed: the step says so itself (plan 4b Task 1)."""

    update = state.get("available_update")
    if not isinstance(update, dict) or not update.get("packages"):
        return
    try:
        if not repo.keyring_present() or repo.ppa_listed():
            return
        auto_update.record(auto_update.SKIPPED, update, auto_update.PPA_DISABLED)
    except Exception as error:   # a note before the check: it never changes how the check ends
        log_warn(f"The wait for a missing CaramOS source was not recorded: {error}")
        return
    log_info(f"The update to {update.get('release')} waits: the source of the CaramOS PPA is gone "
             f"({auto_update.PPA_DISABLED})")


def do_status(release_info: ReleaseInfo, state: dict[str, Any]) -> None:
    """Print the current OTA status."""

    print("CaramOS OTA Status")
    print("──────────────────")
    print(f"CaramOS version:      {release_info.version}")
    print(f"OTA tool version:     {tool_version()}")
    if moved_by_mint():
        print(moved_sentence())
    if waits_for_the_upgrade():
        print(upgrade_sentence())
    held = gate("waiting", default=None)
    if held:
        print(f"Next version:         {held[0]} waits ({held[1]})")
        why = why_it_waits(held[1], "caramos-ota" if held[1] == auto_update.HELD else "")
        if why:
            print(f"                      {why}")
    print(f"Last check:           {state_field(state, 'last_check')}")
    print(f"Last upgrade:         {state_field(state, 'last_successful_upgrade')}")
    print(f"Installed release:    {state_field(state, 'installed_release')}")
    for line in auto_update.status_lines(state):
        print(line)
    for line in stats.status_lines():
        print(line)
    print()

    txn = latest_success_transaction(state)
    if not txn:
        print("No successful OTA transactions recorded.")
        return
    print("Latest successful transaction:")
    print(f"  ID:      {txn.get('id', '?')}")
    print(f"  Release: {txn.get('target_version', txn.get('manifest_release', '?'))}")
    print(f"  Date:    {txn.get('finished_at', '?')}")
    migrations = txn.get("completed_migrations", [])
    if migrations:
        print("  Applied migrations:")
        for migration_id in migrations:
            print(f"    {migration_id}")
        return
    print("  Package changes:")
    for package in txn.get("packages", []):
        if not isinstance(package, dict):
            continue
        old = package.get("old_version") or "(previous)"
        print(f"    {package.get('name', '?')}  {old} → {package.get('new_version', '?')}")


def left_unfinished() -> tuple[dict[str, bool], bool]:
    """(package that dpkg did not finish or whose dependencies are not met → whether it has to be installed again,
    whether apt is content). Without unfinished.py, broken in some way, only what dpkg did not finish."""

    try:
        from . import unfinished

        found = {name: unfinished.needs_reinstall(status) for name, (status, _version) in unfinished.states().items()}
        whole, named = unfinished.dependencies()
        return {**dict.fromkeys(named, False), **found}, whole
    except Exception as error:   # noqa: BLE001
        log_warn(f"Could not look at every unfinished package: {type(error).__name__}")
        return dict.fromkeys(broken_packages(), False), True


def go_on_with_repair(left: dict[str, bool], *, skip_self_update: bool) -> None:
    """What dpkg and apt could not finish with the files they have: fresh lists of software, then the self-update for
    caramos-ota (its turn in the rollout and a hold count, as in a check) and the repair of the CaramOS packages. After
    the restart into the new engine (skip_self_update) only the repair. Ends the program where a check would, without a
    network for example."""

    if not skip_self_update:
        verify_repo()
        apt_update()
        if "caramos-ota" in left:
            self_update_ota_if_needed(skip_self_update=False, reexec_args=["caramos-ota", "--repair",
                                                                           "--skip-self-update"], repair=True)
            return
    repair_unfinished(downloaded_only=False)
    if any(left_unfinished()[0].values()):
        repair_apt()    # a package of somebody else, whose file the lists of before did not have


def free_kernel() -> bool:
    """After a dpkg --configure -a that failed: a kernel that a driver keeps unfinished can be finished without it now, as
    in the background run of the system updates, and dpkg is worth asking again (old_kernel.free). Not while another
    program installs: the kernel is then in the middle of that program's work."""

    if auto_update.apt_busy() or moved_by_mint():
        return False
    try:
        from . import old_kernel

        return old_kernel.free(system_update.run_command)
    except Exception as error:   # noqa: BLE001
        log_warn(f"Could not look for a driver that keeps the kernel unfinished: {type(error).__name__}: {error}")
        return False


def do_repair(*, skip_self_update: bool = False) -> None:
    """Repair APT and dpkg. EXIT_APT, with what is left, when something is still not installed at the end: up to 1.7.0
    it ended with 0, and could print a tick, while caramos-ota itself was half installed after a power cut.
    EXIT_APT_BUSY while another program installs: then nothing could run here, and a package that is not whole is in
    the middle of that program's work."""

    print("CaramOS OTA Repair")
    print("──────────────────\n")
    log_info("Starting repair")

    # WPS Office's scripts stopped dpkg --configure -a too (ticket H-1252).
    mend_package_scripts()
    print("Running dpkg --configure -a ...")
    configured = repair_dpkg()
    if not configured and free_kernel():
        configured = repair_dpkg()
    print_repair_result(configured, "dpkg configure completed", "dpkg configure had errors")

    print("\nRunning apt-get --fix-broken install ...")
    # It waits for dpkg's lock; dpkg above does not. Where a check installs nothing (below), it fetches nothing either.
    repaired = repair_apt(download=False) if moved_by_mint() or waits_for_the_upgrade() else repair_apt()
    print_repair_result(repaired, "apt fix-broken install completed", "apt fix-broken install had errors")
    if not repaired and auto_update.apt_busy():
        apt_busy_exit()

    left, whole = left_unfinished()
    if left:
        print("\n" + _("Still not completely installed: %s.") % ", ".join(sorted(left)))
        # Where a check installs nothing, the repair fetches nothing either: it would bring a caramos-ota made for the
        # base before onto Mint 27, or change a package after the trial run of the upgrade.
        if moved_by_mint():
            print(moved_sentence())
        elif waits_for_the_upgrade():
            print(upgrade_sentence())
        else:
            print(_("Looking for new files to finish the repair…"), flush=True)
            go_on_with_repair(left, skip_self_update=skip_self_update)
            left, whole = left_unfinished()
    if left or not whole:
        if auto_update.apt_busy():
            apt_busy_exit()
        names = ", ".join(sorted(left))
        log_error(f"The repair did not finish: {names or 'apt-get check reports an error'}")
        if left:
            print("\n" + _("The repair is not finished. Still not completely installed: %s.") % names)
        else:
            print("\n" + _("The repair is not finished: apt still reports an error."))
        if drive_full():
            say_drive_full()
        print(_("To see the error: %s.") % ("sudo dpkg --audit" if left else "sudo apt-get check"))
        print(f"Log: {current_log_file()}")
        raise SystemExit(EXIT_APT)

    if not moved_by_mint() and not auto_update.apt_busy():
        try:
            from . import old_kernel

            # "RELEASE_UPGRADE_IN_PROGRESS=1 dpkg --configure -a", told on forums, finishes a kernel without its driver.
            old_kernel.hold(system_update.run_command)
        except Exception as error:   # noqa: BLE001 - the repair itself is done
            log_warn(f"Could not look for a driver that the newest kernel lacks: {type(error).__name__}: {error}")
    print("\nRepair finished. Check log for details:")
    print(f"  {current_log_file()}")


def do_rollback(state: dict[str, Any]) -> None:
    """Rollback the latest successful transaction on a best-effort basis."""

    print("CaramOS OTA Rollback (best-effort)")
    print("───────────────────────────────────\n")
    txn = latest_success_transaction(state)
    if not txn:
        print("No successful OTA transaction found to roll back.")
        return

    txn_id = str(txn.get("id", "?"))
    packages = [p for p in txn.get("packages", []) if isinstance(p, dict)]
    if not packages and not txn.get("planned_migrations"):
        # A version that is packages only: the PPA keeps no older version of them to go back to.
        print(_("There is nothing to undo: the last update did not keep the older versions. Nothing was changed on "
                "this computer."))
        log_info(f"Nothing to roll back in transaction {txn_id}")
        return
    print(f"Transaction to rollback: {txn_id}\n")
    print("Packages to rollback:")
    if not packages and txn.get("planned_migrations"):
        print("Automatic rollback is unavailable for filesystem migrations.")
        print("Use transaction log and a migration-specific recovery procedure.")
        return
    for package in packages:
        old = package.get("old_version")
        new = package.get("new_version", "?")
        if package.get("action") == "install" or not old:
            print(f"  {package.get('name', '?')}  {new} → remove")
        else:
            print(f"  {package.get('name', '?')}  {new} → {old}")

    answer = input("\nRollback these changes? [Y/n] ")
    if answer.lower().startswith("n"):
        print("Rollback cancelled.")
        log_info("User cancelled rollback")
        raise SystemExit(EXIT_CANCEL)

    log_info(f"Starting rollback of transaction {txn_id}")
    for package in reversed(packages):
        name = str(package.get("name", ""))
        if not validate_package_name(name):
            log_error(f"Rollback skipped invalid package name: {name}")
            continue
        old_version = package.get("old_version")
        if package.get("action") == "install" or not old_version:
            print(f"Removing: {name}")
            if remove_package(name):
                print(f"[✓] Removed {name}")
            else:
                print(f"[✗] Failed to remove {name}")
        else:
            print(f"Downgrading: {name} to {old_version}")
            if downgrade_package(name, str(old_version)):
                print(f"[✓] Downgraded {name} to {old_version}")
            else:
                print(f"[✗] Failed to downgrade {name} to {old_version}")
    update_transaction_status(state, txn_id, "rolled_back", now_iso())
    log_info(f"Rollback of transaction {txn_id} completed")
    print("\nRollback finished.")
    print("Note: Rollback is best-effort. Some changes may not be fully reversible.")
    print(f"Check log: {current_log_file()}")


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""

    parser = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description=f"CaramOS OTA Updater v{TOOL_VERSION}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  sudo caramos-ota               Check and install updates
  sudo caramos-ota --check       Check only
  sudo caramos-ota --yes         Install without asking
  sudo caramos-ota --dry-run     Preview changes
  sudo caramos-ota --status      Show OTA status
  sudo caramos-ota --repair      Fix broken packages
  sudo caramos-ota --rollback    Rollback last update
  sudo caramos-ota --auto-update off   Ask before installing updates (on: install them by themselves)
  sudo caramos-ota --stats off         Stop counting this computer among the CaramOS computers in use each day

Exit codes:
  0  Success / no updates available
  1  General error
  2  Root privileges required
  3  Not running on CaramOS
  4  Repository/keyring error
  5  APT/dpkg error
  6  Manifest/state error
  7  Another operation is running
  8  User cancelled
  9  Time limit of the update at start-up: the rest runs at the next start
  10 APT or dpkg is busy with another program
  11 Part of an automatic update waits (not its turn yet, packages not ready): the next check tries again.
     An update started by hand prints that and ends with 0""",
    )
    parser.add_argument("--check", action="store_true", help="Check for updates only (do not install)")
    parser.add_argument("--upgrade", action="store_true", help="Explicitly upgrade (same as default)")
    parser.add_argument("--yes", "-y", action="store_true", help="Skip interactive confirmation")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be installed without installing")
    parser.add_argument("--status", action="store_true", help="Show current CaramOS OTA status")
    parser.add_argument("--repair", action="store_true", help="Fix broken package state")
    parser.add_argument("--rollback", action="store_true", help="Rollback the latest successful OTA transaction")
    parser.add_argument(
        "--auto-update",
        choices=("on", "off"),
        help="Turn automatic updates on or off (on: new CaramOS versions install automatically; the default)",
    )
    parser.add_argument(
        "--system-updates",
        choices=("on", "off"),
        help="Turn background system updates on or off (on: security and bug fixes install in the background while "
             "plugged in; the default)",
    )
    parser.add_argument(
        "--stats",
        choices=("on", "off"),
        help="Turn the daily count of CaramOS computers in use on or off (on, the default: the daily check sends a "
             "number that changes every day, the CaramOS version, the edition, whether the computer is in a Computer "
             "Lab or in CaramOS Business, its role there and a group number that also changes every day, the "
             "Ubuntu release that CaramOS stands on, and why a newer version is not installed yet. Before an upgrade to CaramOS 2 also, in single words, what stands in "
             "its way, and afterwards how it ended; nothing else)",
    )
    parser.add_argument(
        "--upgrade-offer",
        choices=("on", "off", "ask"),
        help="on: this computer may be among the first that are invited to CaramOS 2; off, the default: it waits for its "
             "turn. ask: is it invited now?",
    )
    # The button of the invitation in the Update Center: caramos-upgrade from the CaramOS PPA.
    parser.add_argument("--get-upgrade", action="store_true", help=argparse.SUPPRESS)
    # With --get-upgrade: and open its window, so that the person types the password only once.
    parser.add_argument("--open", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--auto-upgrade",
        action="store_true",
        help="Install a waiting update when automatic updates are on and nothing stops it "
             "(caramos-ota-auto-update.service runs it after each daily check)",
    )
    parser.add_argument(
        "--boot-update",
        action="store_true",
        help="Install, at a start before anyone can log in, the update that waited because someone was logged in "
             "(caramos-ota-boot-update.service runs it)",
    )
    parser.add_argument(
        "--system-update",
        action="store_true",
        help="Install waiting background system updates when system updates are on and nothing stops it "
             "(caramos-ota-system-update.service runs it daily)",
    )
    # The update an automatic update runs: no questions, open desktops change from their next login.
    parser.add_argument("--unattended", action="store_true", help=argparse.SUPPRESS)
    # With --upgrade --yes --unattended: the handover's step alone, without a network (do_offline_step).
    parser.add_argument("--offline", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(KNOWS_PENDING, action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--skip-self-update",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--version", "-V", action="version", version=f"{TOOL_NAME} {TOOL_VERSION}")
    return parser


def selected_action(args: argparse.Namespace) -> str:
    """Return the single requested action or the default action."""

    actions = [
        name
        for name in ("check", "upgrade", "status", "repair", "rollback", "auto_update", "system_updates", "stats",
                     "auto_upgrade", "boot_update", "system_update", "upgrade_offer", "get_upgrade")
        if getattr(args, name)
    ]
    if len(actions) > 1:
        print("Error: Please choose only one action.")
        raise SystemExit(EXIT_ERROR)
    return actions[0] if actions else "default"


def main(argv: list[str] | None = None) -> int:
    """Run the CaramOS OTA CLI."""

    parser = build_parser()
    args = parser.parse_args(argv)
    action = selected_action(args)

    if args.offline and (action != "upgrade" or args.dry_run or not (args.yes and args.unattended)):
        print("Error: --offline goes only with --upgrade --yes --unattended.")
        raise SystemExit(EXIT_ERROR)

    require_root()
    if action == "auto_update":
        # Only the setting file: no lock, so it can change while an update runs.
        init_log()
        auto_update.change_setting(args.auto_update == "on", f"{auto_update.caller()} (caramos-ota --auto-update)")
        print(f"Automatic updates are {args.auto_update}.")
        return EXIT_OK
    if action == "system_updates":
        # Only the setting file, like --auto-update.
        init_log()
        system_update.change_setting(
            args.system_updates == "on", f"{auto_update.caller()} (caramos-ota --system-updates)"
        )
        print(f"Background system updates are {args.system_updates}.")
        return EXIT_OK
    if action == "stats":
        # Only the setting file, like --auto-update.
        init_log()
        stats.change_setting(args.stats == "on", f"{auto_update.caller()} (caramos-ota --stats)")
        print(f"The daily count of this computer is {args.stats}.")
        return EXIT_OK
    if action == "upgrade_offer":
        return upgrade_offer_command(args.upgrade_offer)
    if action in ("auto_upgrade", "boot_update"):
        # The update it starts (caramos-ota --upgrade --yes --unattended) takes the lock itself.
        init_log()
        log_info(f"Starting {TOOL_NAME} {tool_version()} action={action}")
        if moved_by_mint():
            log_info("Linux Mint's own tool moved this computer to Mint 27, or began to: CaramOS does not update here")
            # Left from before: with it the unit of the start would run at every start, for nothing.
            auto_update.clear_boot_flag()
            return EXIT_OK
        if waits_for_the_upgrade():
            log_info("This computer is about to be upgraded to the next CaramOS: the update waits")   # the flag stays
            return EXIT_OK
        try:
            return auto_update.boot_run() if action == "boot_update" else auto_update.run()
        except OtaError as exc:
            print(str(exc))
            log_error(f"Automatic update: {exc}")
            return exc.exit_code
    if action == "system_update":
        init_log()
        log_info(f"Starting {TOOL_NAME} {tool_version()} action={action}")
        return system_update.run()
    if not args.dry_run:
        init_log()
        acquire_lock()
    log_info(f"Starting {TOOL_NAME} {tool_version()} action={action}"
             + (" (automatic update)" if args.unattended else ""))
    state = default_state() if args.dry_run else load_state()
    release_info = detect_caramos()

    if action in ("check", "upgrade", "default") and moved_by_mint():
        if action == "check":
            stats.run_from_check(release_info.version)   # it counts, with the word up-byhand
        log_warn("Linux Mint's own tool moved this computer to Mint 27, or began to: CaramOS does not update here")
        print(moved_sentence())
        return EXIT_OK if action == "check" else EXIT_ERROR
    if action in ("check", "upgrade", "default") and waits_for_the_upgrade():
        if action == "check":
            stats.run_from_check(release_info.version)
        log_info("This computer is about to be upgraded to the next CaramOS: nothing else is installed meanwhile")
        print(upgrade_sentence())
        return EXIT_OK if action == "check" else EXIT_ERROR

    if action == "get_upgrade":
        ended = get_upgrade()
        return open_upgrade() if ended == EXIT_OK and args.open else ended
    if action == "status":
        do_status(release_info, state)
    elif action == "repair":
        do_repair(skip_self_update=args.skip_self_update)
    elif action == "rollback":
        do_rollback(state)
    elif action == "check":
        banner()
        # Once a day, before anything that needs the CaramOS PPA: a computer that cannot reach it counts too.
        stats.run_from_check(release_info.version)
        # What a power cut left unfinished, with the files apt already has: apt_update needs the network.
        broken = repair_unfinished(downloaded_only=True)[0]
        note_missing_source(state)
        verify_repo()
        apt_update()
        self_update_ota_if_needed(
            skip_self_update=args.skip_self_update,
            reexec_args=["caramos-ota", "--check", "--skip-self-update"],
            repair=broken,
        )
        finish_outside_packages()
        started_at, restart_before = now_iso(), auto_update.reboot_marker()
        held = update_own_apps(repair=broken, by_hand=started_by_hand(args),
                               desktop_waits=desktop_waits(args, release_info.version))
        auto_update.keep_desktop_packages()
        sweep_staging()
        zalo_update.resume_in_background()
        state["last_check"] = now_iso()
        save_state(state)
        before, release_info = release_info, release_now(release_info)
        _, updates = detect_updates(release_info, state)
        if (version_lt(before.version, release_info.version) and not updates
                and not args.dry_run and auto_update.is_enabled()):
            # When something is left, the automatic update after this check installs it and tells of all.
            auto_update.tell_after_check(before, started_at, restart_before)
        if updates and not args.dry_run:
            # After last_check: a check that leaves the record of a wait for its turn as it was has ended the wait.
            auto_update.record_turn(str(held.get("turn") or "") if isinstance(held, dict) else "")
        print()
        if updates:
            print(f"{len(updates)} update(s) available. Run 'sudo {TOOL_NAME}' to install.")
        else:
            print("No CaramOS OTA updates are available.")
    elif args.offline:
        banner()
        do_offline_step(release_info)
    else:
        banner()
        broken = False if args.dry_run else repair_unfinished(downloaded_only=True)[0]
        verify_repo()
        if args.dry_run:
            log_info("Skipping APT refresh and OTA self-update in dry-run mode")
        else:
            apt_update()
            if args.yes:
                reexec_args = ["caramos-ota", "--upgrade", "--yes", "--skip-self-update"]
            else:
                reexec_args = ["caramos-ota", "--upgrade", "--skip-self-update"]
            if args.unattended:
                reexec_args.append("--unattended")
            if args.knows_pending:
                reexec_args.append(KNOWS_PENDING)
            self_update_ota_if_needed(
                skip_self_update=args.skip_self_update,
                reexec_args=reexec_args,
                repair=broken,
            )
            finish_outside_packages()
            update_own_apps(repair=broken, by_hand=started_by_hand(args), update=True,
                            desktop_waits=desktop_waits(args, release_info.version), unattended=args.unattended,
                            old_parent=args.skip_self_update and not os.environ.get(PARENT_ENV),
                            knows_pending=args.knows_pending)
            zalo_update.resume_in_background()
            state["last_check"] = now_iso()
            save_state(state)
            before, release_info = release_info, release_now(release_info)
        manifest, updates = detect_updates(
            release_info,
            state,
            persist_ledger=not args.dry_run,
            persist_state=not args.dry_run,
        )
        print()
        if args.dry_run:
            show_updates(updates)
            print(f"\n(dry-run: would run /usr/bin/caramos-ota-update --target {manifest.release} --dry-run)")
            run_migration_update(manifest.release, dry_run=True)
        elif updates:
            do_upgrade(manifest, updates, args.yes, unattended=args.unattended,
                       old_parent=args.skip_self_update and not os.environ.get(PARENT_ENV),
                       knows_pending=args.knows_pending)
        elif version_lt(before.version, release_info.version):
            print("Update complete.")   # the packages were all of it
            print(f"CaramOS is now on version {release_info.version}.")
        else:
            print("No CaramOS OTA updates are available.")

    log_info(f"Finished {TOOL_NAME} action={action}")
    return EXIT_OK
