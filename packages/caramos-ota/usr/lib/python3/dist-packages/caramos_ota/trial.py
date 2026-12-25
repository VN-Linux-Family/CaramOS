"""Is this CaramOS a trial version, and which one?

debian/rules writes FILE into a test build of caramos-ota for a series that has series/<name>/TRIAL (series/README.md there).
The release has no such file, so a computer stops being a trial version with the update that brings the release.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

FILE = Path("usr/share/caramos-ota/trial")
NUMBER = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){1,3}~test[0-9]{1,4}")


def number(root: Path = Path("/")) -> str:
    """The number of the trial version under `root`, such as 2.0.0~test2; "" when it is none. Never raises."""

    try:
        text = (Path(root) / FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return text if NUMBER.fullmatch(text) else ""


# The package's own source, a configuration file: dpkg keeps it as it is when somebody changed it, so the update that
# ends the trial would leave such a computer on the test PPA for good (series/README.md, "From the trial version to
# the release"). preinst notes that the version being replaced is a trial (BEFORE), postinst calls main().
SOURCES = Path("etc/apt/sources.list.d/caramos-ppa.sources")
BEFORE = Path("run/caramos-ota/trial-before")
TEST_PPA = re.compile(r"(?<=/vietnamlinuxfamily/caram-os)-test(?=/ubuntu(?:/|\s|$))")


def leave_the_test_ppa(root: Path = Path("/")) -> bool:
    """After the update from a trial version to one that is none: the package's own source, wherever it still names the
    test PPA, names the PPA instead; every other byte stays, an entry switched off too. True when it was written.
    Nothing happens while the new version is a trial as well, or when the file is a link."""

    path = Path(root) / SOURCES
    if number(root) or path.is_symlink() or not path.is_file():
        return False
    text = path.read_bytes().decode("utf-8", "surrogateescape")
    new = TEST_PPA.sub("", text)
    if new == text:
        return False
    like = path.stat()
    staging = path.with_name(f".{path.name}.caramos-ota")
    try:
        with open(staging, "wb") as handle:
            handle.write(new.encode("utf-8", "surrogateescape"))
            if (like.st_uid, like.st_gid) != (os.geteuid(), os.getegid()):
                os.fchown(handle.fileno(), like.st_uid, like.st_gid)
            os.fchmod(handle.fileno(), like.st_mode & 0o7777)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staging, path)
    except BaseException:
        staging.unlink(missing_ok=True)
        raise
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
    return True


def main(root: Path = Path("/")) -> int:
    """postinst: only when preinst found a trial version before this one. Never fails the update."""

    try:
        if (Path(root) / BEFORE).exists() and leave_the_test_ppa(root):
            print("caramos-ota: the update source is the CaramOS PPA again, as the trial version is over")
    except OSError as error:
        print(f"caramos-ota: the update source still names the test PPA ({error.strerror})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
