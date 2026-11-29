"""CaramOS Ký số: check the digital signatures (chữ ký số) in PDF files, and sign PDF files with a USB token.

Two windows share this package:
- caramos-kiem-tra-chu-ky: "Kiểm tra chữ ký PDF", which reads the signatures of a file with pyHanko and checks
  them against the Vietnamese roots bundled in /usr/share/caramos-ky-so/certs (never the system's TLS trust);
- caramos-ky-pdf: "Ký PDF", which signs through PKCS#11 (python3-pykcs11) in a worker process, adds a timestamp,
  and saves a new file next to the original.

pyHanko and pyhanko-certvalidator are vendored in /usr/lib/caramos-ky-so/vendor (see VENDOR.md): Ubuntu 24.04 has
neither, and the newest pyHanko that accepts its python3-cryptography 41.0.7 is 0.21.0."""

from __future__ import annotations

import sys
from pathlib import Path

VERSION = "0.1.0"
PACKAGE = "caramos-ky-so"

_HERE = Path(__file__).resolve()
# Installed paths, or the same paths in the source tree (usr/lib/python3/dist-packages/caramos_ky_so).
_SOURCE_USR = _HERE.parents[4]
DATA = Path("/usr/share/caramos-ky-so")
VENDOR = Path("/usr/lib/caramos-ky-so/vendor")


def data_dir() -> Path:
    """The certificates, stylesheets and other data: installed, or in the source tree."""

    if (DATA / "certs").is_dir():
        return DATA
    return _SOURCE_USR / "share/caramos-ky-so"


def vendor_dir() -> Path:
    if VENDOR.is_dir():
        return VENDOR
    return _SOURCE_USR / "lib/caramos-ky-so/vendor"


def use_vendored() -> None:
    """Put the vendored pyHanko first on sys.path. Every module that imports pyhanko calls this first."""

    path = str(vendor_dir())
    if path not in sys.path:
        sys.path.insert(0, path)
