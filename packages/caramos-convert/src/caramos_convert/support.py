"""What support.sh says of a computer: it is the only place that knows the releases of Linux Mint (design 4.6)."""

from __future__ import annotations

import subprocess
from pathlib import Path

_HERE = Path(__file__).resolve().parent
SUPPORT = _HERE.parents[1] / "support/support.sh" if _HERE.parent.name == "src" else Path("/usr/lib/caramos-convert/support.sh")


def ask(root: Path, call: str) -> str:
    """What a function of support.sh prints; `$1` in the call is the folder of the computer."""
    command = ["sh", "-c", f'. "$0"; {call}', str(SUPPORT), "" if root == Path("/") else str(root)]
    return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, check=False).stdout.strip()


def release(root: Path) -> tuple[str, str]:
    """The release of the Linux Mint that this is, and its codename: `22.1`, `xia`. Not from /etc/linuxmint/info alone,
    which a caramos-ota 1.x has written on."""
    number, _, codename = ask(root, 'caramos_convert_release "$1"').partition(" ")
    return number, codename
