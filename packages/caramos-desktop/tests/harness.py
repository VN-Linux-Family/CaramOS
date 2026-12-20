"""A fake root to install and purge the caramos-desktop packages without root (qa.md 3.2, design A6).

dpkg runs under fakeroot with --root, so the maintainer scripts run outside a chroot with DPKG_ROOT set to the fake
root (--force-script-chrootless): that is why every path in them goes through $DPKG_ROOT (dpkg_root_lint.py).
"""

from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

DEBS_VARIABLE = "CARAMOS_DESKTOP_DEBS"


def debs() -> list[Path]:
    """The .deb files in $CARAMOS_DESKTOP_DEBS (`make test` sets it); the calling test skips when it is unset."""
    folder = os.environ.get(DEBS_VARIABLE)
    if not folder:
        raise unittest.SkipTest(f"{DEBS_VARIABLE} is not set: run `make test`, which builds the .deb files")
    found = sorted(Path(folder).resolve().glob("*.deb"))
    if not found:
        raise FileNotFoundError(f"no .deb file in {DEBS_VARIABLE}={folder}")
    return found


class FakeRoot:
    """An empty system under `base`, with its own dpkg database."""

    def __init__(self, base: Path) -> None:
        self.base = base.resolve()
        self.admindir = self.base / "var/lib/dpkg"
        for folder in ("info", "updates", "triggers"):
            (self.admindir / folder).mkdir(parents=True, exist_ok=True)
        for name in ("status", "available"):
            (self.admindir / name).touch()
        (self.base / "var/log").mkdir(parents=True, exist_ok=True)
        (self.base / "tmp").mkdir(exist_ok=True)

    def argv(self, *args: str) -> list[str]:
        """The dpkg command line, for callers that wrap it (strace)."""
        return [
            "fakeroot",
            "dpkg",
            f"--root={self.base}",
            f"--admindir={self.admindir}",
            "--force-not-root",
            "--force-script-chrootless",
            "--force-depends",
            f"--log={self.base}/var/log/dpkg.log",
            *args,
        ]

    def env(self, fail_at: str | None = None) -> dict[str, str]:
        """The environment dpkg runs with; QA_FAIL_AT makes a maintainer script fail on purpose (qa.md 3.2)."""
        env = dict(os.environ, TMPDIR=str(self.base / "tmp"))
        env.pop("QA_FAIL_AT", None)
        if fail_at is not None:
            env["QA_FAIL_AT"] = fail_at
        return env

    def dpkg(self, *args: str, fail_at: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            self.argv(*args), cwd=self.base, env=self.env(fail_at), capture_output=True, text=True, check=False
        )

    def install(self, *debs: Path) -> subprocess.CompletedProcess[str]:
        return self._checked("--install", *map(str, debs))

    def purge(self, *packages: str) -> subprocess.CompletedProcess[str]:
        return self._checked("--purge", *packages)

    def status(self, package: str) -> str:
        """`${db:Status-Abbrev}` of the package ("ii", "rc"...), or "" when dpkg does not know it."""
        result = subprocess.run(
            ["dpkg-query", f"--admindir={self.admindir}", "-W", "-f", "${db:Status-Abbrev}", package],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.rstrip() if result.returncode == 0 else ""

    def _checked(self, *args: str) -> subprocess.CompletedProcess[str]:
        result = self.dpkg(*args)
        if result.returncode != 0:
            raise AssertionError(f"dpkg {' '.join(args)} failed ({result.returncode}):\n{result.stdout}{result.stderr}")
        return result
