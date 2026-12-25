"""CaramOS repository verification."""

from __future__ import annotations

import os
from pathlib import Path

from . import series
from .constants import EXIT_REPO, KEYRING_FILE, PPA_PATTERN
from .logging_utils import log_error, log_info, print_ok
from .release import trial_number

SOURCES_LIST = Path("/etc/apt/sources.list")
SOURCES_DIR = Path("/etc/apt/sources.list.d")


def keyring_present() -> bool:
    return KEYRING_FILE.is_file() and os.access(KEYRING_FILE, os.R_OK)


def ppa_listed() -> bool:
    """A file of APT's sources names the CaramOS PPA (its text only: a source switched off counts too)."""

    sources: list[Path] = []
    if SOURCES_DIR.is_dir():
        sources.extend(p for p in SOURCES_DIR.iterdir() if p.is_file())
    if SOURCES_LIST.is_file():
        sources.append(SOURCES_LIST)
    for source in sources:
        try:
            if PPA_PATTERN in source.read_text(encoding="utf-8", errors="ignore"):
                return True
        except OSError:
            continue
    return False


def verify_repo() -> None:
    """Verify that the CaramOS keyring and PPA source are present."""

    if not keyring_present():
        print("Error: CaramOS keyring not found.")
        print(f"Missing: {KEYRING_FILE}")
        print("\nThe keyring should be pre-installed in the CaramOS ISO.")
        log_error(f"Keyring not found: {KEYRING_FILE}")
        raise SystemExit(EXIT_REPO)

    if not ppa_listed():
        print("Error: CaramOS repository not found.")
        print("The CaramOS PPA should be pre-configured in /etc/apt/sources.list.d/.")
        print("\nExpected repository:")
        print(f"  deb [signed-by={KEYRING_FILE}] https://{PPA_PATTERN}/ubuntu/ {series.here().ppa_suite} main")
        log_error("CaramOS PPA not found in APT sources")
        raise SystemExit(EXIT_REPO)

    # A trial version reads the test PPA (trial.py); its log names that one.
    print_ok(f"Repository: ppa:vietnamlinuxfamily/{'caram-os-test' if trial_number() else 'caram-os'}")
    log_info("Repository verified")
