"""CaramOS release detection."""

from __future__ import annotations

from pathlib import Path

from .constants import EXIT_NOT_CARAMOS, RELEASE_FILE, TOOL_NAME
from .logging_utils import log_error, log_info, print_ok
from .models import ReleaseInfo
from .series import BY_UBUNTU

# Linux Mint's own upgrade tool (mintupgrade) to Mint 27: the Ubuntu base it leads to, and the file it makes right before
# it changes the package sources. Only this name: a computer that was Mint 21 has the file of that upgrade still.
MOVED_TO = "resolute"
MINT_STARTED = Path("/var/lib/linuxmint/mintupgrade-adrien.started")
# base-files' file: beside CaramOS's own once caramos-branding has diverted it, else at the path itself.
OS_RELEASE_ORIGINAL = Path("/usr/lib/os-release.distrib")
OS_RELEASE = Path("/usr/lib/os-release")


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


def moved_by_mint(root: Path = Path("/")) -> bool:
    """Whether Linux Mint's tool has moved this computer to Mint 27, or begun to. This caramos-ota is made for the base
    before: it installs nothing there and writes no identity (design 4.6). /etc/caramos-release and the diverted names
    still say noble, so only the original tells."""

    return (root / MINT_STARTED.relative_to("/")).exists() or _base_is_new(root)


def _base_is_new(root: Path) -> bool:
    releases = (root / path.relative_to("/") for path in (OS_RELEASE_ORIGINAL, OS_RELEASE))
    original = next((path for path in releases if path.is_file()), None)
    try:
        return original is not None and parse_key_value_file(original).get("UBUNTU_CODENAME") == MOVED_TO
    except (OSError, UnicodeDecodeError):
        return False


def upgrade_unfinished(root: Path = Path("/")) -> bool:
    """Whether Mint's tool has begun to move this computer to Mint 27 and not finished: it runs now, or was given up."""

    return moved_by_mint(root) and not _base_is_new(root)


def between_two_bases(root: Path = Path("/")) -> bool:
    """Whether Mint's tool changed the package sources to Mint 27 and did not go on: each package that apt installs now
    would be one of Mint 27 on the system before it. Not once somebody has put the sources back."""

    if not upgrade_unfinished(root):
        return False
    apt = root / "etc/apt"
    sources = [apt / "sources.list", *apt.glob("sources.list.d/*.list"), *apt.glob("sources.list.d/*.sources")]
    return any(MOVED_TO in path.read_text(encoding="utf-8", errors="replace") for path in sources if path.is_file())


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
