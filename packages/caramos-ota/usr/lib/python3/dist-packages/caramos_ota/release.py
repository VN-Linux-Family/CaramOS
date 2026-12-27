"""CaramOS release detection."""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import series
from .constants import EXIT_NOT_CARAMOS, RELEASE_FILE, TOOL_NAME, TOOL_VERSION
from .logging_utils import log_error, log_info, print_ok
from .models import ReleaseInfo
from .series import BY_UBUNTU

MINT_FOLDER = Path("/var/lib/linuxmint")
# The package's copy of its update source: debian/rules writes the suite of the series into it that the package is built
# for. It lies beside this module, so a package in a fake root is asked about itself. The source tree has none.
OWN_SOURCE = Path(__file__).parents[4] / "share/caramos-ota/source/caramos-ppa.sources"
# caramos-upgrade is between the yes and the first good start of the next CaramOS (its journal). What changes the base of
# this computer is then CaramOS's own upgrade, not Mint's tool, and every update waits for it.
UPGRADING = Path("/var/lib/caramos/upgrading")
UPGRADE_PROGRAM = Path("/usr/bin/caramos-upgrade")
# Held while one of its programs works or has its window open (caramos_upgrade.only_one).
UPGRADE_LOCK = Path("/run/caramos-upgrade.lock")
# The number of a trial version, written by debian/rules (trial.py). It is read here and not there: the engine names it
# at its start, before it can update itself, and may need no newer module for that (test_self_update_gate.py).
TRIAL_FILE = Path("usr/share/caramos-ota/trial")
TRIAL_NUMBER = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){1,3}~test[0-9]{1,4}")


def parse_key_value_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE file with optional double quotes."""

    values: dict[str, str] = {}
    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"')
    return values


def made_for() -> series.Series:
    """The series that this caramos-ota is made for: that of its number (1.7.0.2 is noble's, 2.0.0 resolute's), or the
    newer one that its package was built for, as a trial build for resolute has while the number is still one of 1.x."""

    try:
        suites = [line.partition(":")[2].split() for line in OWN_SOURCE.read_text(encoding="utf-8").splitlines()
                  if line.startswith("Suites:")]
    except (OSError, UnicodeDecodeError):
        suites = []
    built = [row for row in series.ALL if any(row.ppa_suite in names for names in suites)]
    return max(series.of_release(TOOL_VERSION) or series.ALL[0], *built, series.ALL[0], key=series.ALL.index)


def trial_number(root: Path = Path("/")) -> str:
    """The number of the trial version under `root`, such as 2.0.0~test2; "" when it is none. Never raises."""

    try:
        text = (Path(root) / TRIAL_FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return text if TRIAL_NUMBER.fullmatch(text) else ""


def upgrading(root: Path = Path("/")) -> bool:
    """Whether CaramOS's own upgrade to the next release is under way here: agreed to, running, or not at its good end
    yet. caramos-upgrade takes its journal away at the end, and when the upgrade is given up. A journal without that
    program is a left-over that nothing would ever take away: no update waits for it."""

    # Only that it is there: the journal itself is root's to read.
    return all(os.path.lexists(root / path.relative_to("/")) for path in (UPGRADING, UPGRADE_PROGRAM))


def waits_for_the_upgrade(root: Path = Path("/")) -> bool:
    """Whether updates wait because this computer is on its way to the next CaramOS: each package that changes after the
    trial run would call the upgrade off. Only the caramos-ota of the release before waits: the one that comes with the
    upgrade does its last part."""

    return next_series() is not None and upgrading(root)


def next_series() -> series.Series | None:
    """The series after the one that this caramos-ota is made for: what Linux Mint's own upgrade tool (mintupgrade) leads
    to. None for the newest."""

    later = series.ALL[series.ALL.index(made_for()) + 1:]
    return later[0] if later else None


def moved_by_mint(root: Path = Path("/")) -> bool:
    """Whether Linux Mint's tool has moved this computer to the next Mint (27, for CaramOS 1.x), or begun to. This
    caramos-ota is made for the base before: it installs nothing there and writes no identity (design 4.6).
    /etc/caramos-release and the diverted names still say noble, so only the original tells. Never for the caramos-ota of
    CaramOS 2.x: Mint 27 is its own base, also on a computer that Mint's tool brought there. Not while caramos-upgrade is
    at work: that is CaramOS's own way there."""

    to = next_series()
    if to is None or upgrading(root):
        return False
    return _mint_started(root, to).exists() or _base_is_new(root)


def _mint_started(root: Path, to: series.Series) -> Path:
    """The file that mintupgrade makes right before it changes the package sources. Only this name: a computer that was
    Mint 21 has the file of that upgrade still."""

    return root / MINT_FOLDER.relative_to("/") / f"mintupgrade-{to.mint}.started"


def _base_is_new(root: Path) -> bool:
    return series.base(root) == next_series()


def upgrade_unfinished(root: Path = Path("/")) -> bool:
    """Whether Mint's tool has begun to move this computer to Mint 27 and not finished: it runs now, or was given up."""

    return moved_by_mint(root) and not _base_is_new(root)


def names_the_next_series(root: Path = Path("/")) -> bool:
    """Whether a package source of this computer is one of the next Ubuntu."""

    to, apt = next_series(), root / "etc/apt"
    sources = [apt / "sources.list", *apt.glob("sources.list.d/*.list"), *apt.glob("sources.list.d/*.sources")]
    return to is not None and any(to.ubuntu in path.read_text(encoding="utf-8", errors="replace")
                                  for path in sources if path.is_file())


def between_two_bases(root: Path = Path("/")) -> bool:
    """Whether Mint's tool changed the package sources to Mint 27 and did not go on: each package that apt installs now
    would be one of Mint 27 on the system before it. Not once somebody has put the sources back."""

    return upgrade_unfinished(root) and names_the_next_series(root)


def detect_caramos() -> ReleaseInfo:
    """Validate /etc/caramos-release and return parsed release information."""

    if not RELEASE_FILE.exists():
        print("Error: CaramOS not detected.")
        print("This updater can only run on CaramOS.")
        print(f"Missing: {RELEASE_FILE}")
        log_error(f"Release file not found: {RELEASE_FILE}")
        raise SystemExit(EXIT_NOT_CARAMOS)

    values = parse_key_value_file(RELEASE_FILE)
    info = ReleaseInfo(
        name=values.get("NAME", ""),
        version=values.get("VERSION", ""),
        codename=values.get("UBUNTU_CODENAME", ""),
        channel=values.get("CHANNEL", ""),
    )

    if info.name != "CaramOS":
        print("Error: CaramOS not detected.")
        print("This updater can only run on CaramOS.")
        print(f'Found NAME="{info.name}" in {RELEASE_FILE}')
        log_error(f"Wrong OS name: {info.name}")
        raise SystemExit(EXIT_NOT_CARAMOS)
    if info.codename not in BY_UBUNTU:
        print(f"Error: Unsupported CaramOS codename: {info.codename}")
        print(f"This version of {TOOL_NAME} only supports codename {' and '.join(map(repr, BY_UBUNTU))}.")
        log_error(f"Unsupported codename: {info.codename}")
        raise SystemExit(EXIT_NOT_CARAMOS)
    if info.channel != "stable":
        print(f"Error: Unsupported CaramOS channel: {info.channel}")
        print(f"This version of {TOOL_NAME} only supports channel 'stable'.")
        log_error(f"Unsupported channel: {info.channel}")
        raise SystemExit(EXIT_NOT_CARAMOS)

    print_ok(f"CaramOS detected: {info.version}")
    log_info(f"CaramOS detected: {info.version} {info.codename} {info.channel}")
    return info
