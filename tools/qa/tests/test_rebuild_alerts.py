"""Tests of rebuild_alerts.py. Launchpad and Mint are fakes: nothing here touches the network."""

from __future__ import annotations

import gzip
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import mint_archive
import rebuild_alerts
from rebuild_alerts import Row

REPO = Path(rebuild_alerts.__file__).resolve().parents[2]
OPENSC = Row("opensc", ("opensc", "opensc-pkcs11"), "0.25.0~rc1-1ubuntu0.2", "packages/opensc/Makefile")
DESKTOP_RESOLUTE = REPO / "packages/caramos-desktop/series/resolute"
XFDESKTOP = Row("xfdesktop4", ("xfdesktop4", "xfdesktop4-data"), "4.18.1-1build3", "packages/xfdesktop4/Makefile")
MINT_FIELDS = {"Origin": "linuxmint", "Label": "linuxmint", "Suite": "zena", "Codename": "zena"}
PINS = rebuild_alerts.pins(rebuild_alerts.PREF.read_text(encoding="utf-8"))


def _packages(*stanzas: tuple[str, str]) -> str:
    """A Packages text with one stanza per (package, version)."""

    return "\n".join(f"Package: {package}\nVersion: {version}\nArchitecture: amd64\n" for package, version in stanzas)


def _mint(**components: str) -> mint_archive.Dist:
    """Mint's zena with the given Packages texts (component -> text); the other components are empty."""

    packages = {component: components.get(component, "") for component in mint_archive.COMPONENTS}
    return mint_archive.Dist("FINGERPRINT", dict(MINT_FIELDS), packages)


def _source(version: str, pocket: str, component: str = "universe") -> rebuild_alerts.UbuntuSource:
    return rebuild_alerts.UbuntuSource(version, pocket, component)


class UbuntuTest(unittest.TestCase):
    def test_ubuntu_newer_alerts(self) -> None:
        ubuntu = {"opensc": [_source("0.25.0~rc1-1build2", "Release"), _source("0.25.0~rc1-1ubuntu0.3", "Updates")]}
        alerts = rebuild_alerts.check([OPENSC], ubuntu=ubuntu, mint=_mint(), pins=PINS)
        self.assertEqual(
            alerts,
            [
                "opensc: Ubuntu noble-updates has 0.25.0~rc1-1ubuntu0.3, newer than the base 0.25.0~rc1-1ubuntu0.2 "
                "(packages/opensc/Makefile)"
            ],
        )

    def test_ubuntu_newer_in_security_and_backports_alerts(self) -> None:
        ubuntu = {
            "opensc": [_source("0.25.0~rc1-1ubuntu0.2.1", "Security"), _source("0.26.0-1~bpo24.04", "Backports")]
        }
        alerts = rebuild_alerts.check([OPENSC], ubuntu=ubuntu, mint=_mint(), pins=PINS)
        self.assertEqual(len(alerts), 2, alerts)
        self.assertIn("Ubuntu noble-security has 0.25.0~rc1-1ubuntu0.2.1", alerts[0] + alerts[1])
        self.assertIn("Ubuntu noble-backports has 0.26.0-1~bpo24.04", alerts[0] + alerts[1])

    def test_a_package_of_our_pin(self) -> None:
        """On Mint 27 caramos-settings-xfce puts the PPA's xfdesktop4 above Mint's component "upstream": Mint's build
        does not win any more, and is still named once it is newer than the one CaramOS's was made of."""
        mint = _mint(upstream=_packages(("xfdesktop4", "4.18.1-1build3")))
        for series, count in (("noble", 1), ("resolute", 0)):
            with self.subTest(series):
                found = rebuild_alerts.check([XFDESKTOP], {}, mint, rebuild_alerts.committed_pins(series), series)
                self.assertEqual(len(found), count, found)
        newer = _mint(upstream=_packages(("xfdesktop4", "4.18.2-1")))
        found = rebuild_alerts.check([XFDESKTOP], {}, newer, rebuild_alerts.committed_pins("resolute"), "resolute")
        self.assertIn("newer than the base", " ".join(found))

    def test_ubuntu_same_or_older_silent(self) -> None:
        ubuntu = {"opensc": [_source("0.25.0~rc1-1build2", "Release"), _source("0.25.0~rc1-1ubuntu0.2", "Updates")]}
        self.assertEqual(rebuild_alerts.check([OPENSC], ubuntu=ubuntu, mint=_mint(), pins=PINS), [])

    def test_proposed_reported_not_alerting(self) -> None:
        ubuntu = {"opensc": [_source("0.25.0~rc1-1ubuntu0.2", "Updates"), _source("0.25.0~rc1-1ubuntu0.3", "Proposed")]}
        self.assertEqual(rebuild_alerts.check([OPENSC], ubuntu=ubuntu, mint=_mint(), pins=PINS), [])
        self.assertEqual(
            rebuild_alerts.proposed([OPENSC], ubuntu=ubuntu),
            [
                "opensc: Ubuntu noble-proposed has 0.25.0~rc1-1ubuntu0.3, newer than the base 0.25.0~rc1-1ubuntu0.2 "
                "(proposed, machines never use it)"
            ],
        )
        status, output = _run_main(_Archives(ubuntu={"opensc": ubuntu["opensc"]}), rows=[OPENSC])
        self.assertEqual(status, 0, output)
        self.assertIn("noble-proposed has 0.25.0~rc1-1ubuntu0.3", output)
        self.assertIn("(proposed, machines never use it)", output)


class MintTest(unittest.TestCase):
    def test_pins_parsed(self) -> None:
        self.assertEqual(PINS, [rebuild_alerts.Pin(("*",), {"o": "linuxmint", "c": "upstream"}, 700)])
        fields = {"o": "linuxmint", "l": "linuxmint", "a": "zena", "n": "zena"}
        self.assertEqual(rebuild_alerts.priority(PINS, {**fields, "c": "upstream"}, "xfdesktop4"), 700)
        for component in ("main", "import", "backport"):
            self.assertEqual(rebuild_alerts.priority(PINS, {**fields, "c": component}, "xfdesktop4"), 500)
        ubuntu = {"o": "Ubuntu", "l": "Ubuntu", "a": "noble-updates", "n": "noble", "c": "universe"}
        self.assertEqual(rebuild_alerts.priority(PINS, ubuntu, "opensc"), 500)

    def test_pins_of_one_package_and_comments(self) -> None:
        text = (
            "# a comment\nExplanation: why\nPackage: opensc opensc-*\nPin: release o=linuxmint,c=import\n"
            "Pin-Priority: 990\n\nPackage: *\nPin: release o=linuxmint,c=upstream\nPin-Priority: 700\n"
        )
        pins = rebuild_alerts.pins(text)
        fields = {"o": "linuxmint", "c": "import"}
        self.assertEqual(rebuild_alerts.priority(pins, fields, "opensc-pkcs11"), 990)
        self.assertEqual(rebuild_alerts.priority(pins, fields, "xfdesktop4"), 500)

    def test_the_pin_of_caramos_xfdesktop4(self) -> None:
        """caramos-settings-xfce of 2.x: the PPA and the test PPA, not another archive whose name begins the same
        (caram-os-demo). apt reads a value between slashes as a regular expression, and this file must too."""
        pref = DESKTOP_RESOLUTE / "payload/caramos-settings-xfce/etc/apt/preferences.d/caramos-xfdesktop4.pref"
        pins = rebuild_alerts.pins(pref.read_text(encoding="utf-8"))
        for archive, expected in (("caram-os", 701), ("caram-os-test", 701), ("caram-os-demo", 500),
                                  ("caram-os-testing", 500)):
            with self.subTest(archive):
                fields = {"o": f"LP-PPA-vietnamlinuxfamily-{archive}"}
                self.assertEqual(rebuild_alerts.priority(pins, fields, "xfdesktop4"), expected)
        self.assertEqual(rebuild_alerts.priority(pins, {"o": "LP-PPA-vietnamlinuxfamily-caram-os"}, "xfdesktop4-data"), 701)

    def test_pin_of_another_kind_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            rebuild_alerts.pins("Package: *\nPin: origin packages.linuxmint.com\nPin-Priority: 700\n")
        with self.assertRaises(ValueError):
            rebuild_alerts.pins("Package: *\nPin: release o=linuxmint\n")

    def test_mint_upstream_present_alerts_any_version(self) -> None:
        mint = _mint(upstream=_packages(("xfdesktop4-data", "4.16.0-1")))
        alerts = rebuild_alerts.check([XFDESKTOP], ubuntu={"xfdesktop4": []}, mint=mint, pins=PINS)
        self.assertEqual(
            alerts,
            [
                "xfdesktop4: Mint zena upstream has xfdesktop4-data 4.16.0-1, pinned at 700: it wins at any version "
                "(base 4.18.1-1build3, packages/xfdesktop4/Makefile)"
            ],
        )

    def test_mint_main_newer_alerts(self) -> None:
        for component in ("main", "import", "backport"):
            with self.subTest(component=component):
                text = _packages(("xfdesktop4", "4.18.1-1build4"), ("xfdesktop4-data", "4.18.1-1"))
                mint = _mint(**{component: text})
                alerts = rebuild_alerts.check([XFDESKTOP], ubuntu={"xfdesktop4": []}, mint=mint, pins=PINS)
                self.assertEqual(
                    alerts,
                    [
                        f"xfdesktop4: Mint zena {component} has xfdesktop4 4.18.1-1build4, newer than the base "
                        "4.18.1-1build3 (packages/xfdesktop4/Makefile)"
                    ],
                )

    def test_mint_other_binary_silent(self) -> None:
        mint = _mint(upstream=_packages(("xfdesktop4-extra", "1.0"), ("opensc-tools", "1.0")))
        self.assertEqual(rebuild_alerts.check([XFDESKTOP, OPENSC], ubuntu={}, mint=mint, pins=PINS), [])


class _Archives:
    """A fake fetch(): Launchpad answers from ubuntu (source -> UbuntuSource list), Mint from a zena dist made of
    mint_packages (component -> Packages text) with a Release listing their hashes."""

    def __init__(self, ubuntu=None, mint_packages=None, launchpad_error=None, mint_error=None, tamper=None,
                 dist="zena"):
        self.ubuntu = ubuntu or {}
        self.launchpad_error = launchpad_error
        self.mint_error = mint_error
        self.files = {}
        packages = {component: "" for component in mint_archive.COMPONENTS} | (mint_packages or {})
        listed = {}
        for component, text in packages.items():
            data = gzip.compress(text.encode())
            listed[f"{component}/binary-amd64/Packages.gz"] = data
            self.files[f"{MIRROR}/dists/{dist}/{component}/binary-amd64/Packages.gz"] = data
        lines = [f"{key}: {value.replace('zena', dist)}" for key, value in MINT_FIELDS.items()] + ["SHA256:"]
        lines += [f" {hashlib.sha256(data).hexdigest()} {len(data)} {path}" for path, data in listed.items()]
        self.files[f"{MIRROR}/dists/{dist}/Release"] = ("\n".join(lines) + "\n").encode()
        self.files[f"{MIRROR}/dists/{dist}/Release.gpg"] = b"signature"
        if tamper:
            self.files[f"{MIRROR}/dists/{dist}/{tamper}/binary-amd64/Packages.gz"] = gzip.compress(b"Package: x\n")

    def __call__(self, url: str) -> bytes:
        if url.startswith(rebuild_alerts.API):
            if self.launchpad_error:
                raise self.launchpad_error
            source = re.search(r"source_name=([^&]+)", url).group(1)
            entries = [
                {
                    "source_package_name": source,
                    "source_package_version": entry.version,
                    "pocket": entry.pocket,
                    "component_name": entry.component,
                    "status": "Published",
                }
                for entry in self.ubuntu.get(source, [_source("0.1-1", "Release")])
            ]
            return json.dumps({"total_size": len(entries), "start": 0, "entries": entries}).encode()
        if self.mint_error:
            raise self.mint_error
        return self.files[url]


MIRROR = "http://mirror.invalid"


def _accept(release: bytes, signature: bytes, keyring: Path) -> str:
    return "FINGERPRINT"


def _refuse(release: bytes, signature: bytes, keyring: Path) -> str:
    raise mint_archive.ReleaseError("Release: bad signature (signer 0123456789ABCDEF: BADSIG)")


def _run_main(fetch, rows=None, argv=(), verify=_accept) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        status = rebuild_alerts.main(
            ["--mirror", MIRROR, *argv], fetch=fetch, verify=verify, rows=rows or [OPENSC, XFDESKTOP]
        )
    return status, out.getvalue()


class MainTest(unittest.TestCase):
    def test_nothing_newer_exits_0(self) -> None:
        status, output = _run_main(_Archives(ubuntu={"opensc": [_source("0.25.0~rc1-1ubuntu0.2", "Updates")]}))
        self.assertEqual(status, 0, output)
        self.assertIn("Mint zena Release signed by FINGERPRINT", output)
        self.assertIn("nothing newer", output)

    def test_alerts_exit_1(self) -> None:
        archives = _Archives(mint_packages={"upstream": _packages(("opensc", "0.24.0-1"))})
        status, output = _run_main(archives)
        self.assertEqual(status, 1, output)
        self.assertIn("opensc: Mint zena upstream has opensc 0.24.0-1, pinned at 700", output)

    def test_unreadable_exits_2(self) -> None:
        broken = {
            "Launchpad down": _Archives(launchpad_error=urllib.error.URLError("refused")),
            "Launchpad cut short": _Archives(launchpad_error=http.client.IncompleteRead(b"{", 10)),
            "Mint down": _Archives(mint_error=TimeoutError("timed out")),
            "Mint hash mismatch": _Archives(tamper="import"),
        }
        for name, archives in broken.items():
            with self.subTest(name):
                status, output = _run_main(archives)
                self.assertEqual(status, 2, output)
                self.assertRegex(output, r"(?m)^error: \S")
        for name, archives, verify in (
            ("Mint bad signature", _Archives(), _refuse),
            ("Launchpad not JSON", _NotJson(), _accept),
            ("Launchpad lists nothing", _Archives(ubuntu={"opensc": []}), _accept),
        ):
            with self.subTest(name):
                status, output = _run_main(archives, verify=verify)
                self.assertEqual(status, 2, output)
                self.assertRegex(output, r"(?m)^error: \S")

    def test_launchpad_pages_are_followed(self) -> None:
        pages = {
            "first": {"entries": [_entry("1.0-1", "Release")], "next_collection_link": f"{rebuild_alerts.API}?page=2"},
            "second": {"entries": [_entry("9.0-1", "Updates")]},
        }

        def fetch(url: str) -> bytes:
            return json.dumps(pages["second" if url.endswith("page=2") else "first"]).encode()

        self.assertEqual(
            rebuild_alerts.ubuntu_sources("opensc", fetch),
            [_source("1.0-1", "Release", "main"), _source("9.0-1", "Updates", "main")],
        )

    def test_launchpad_link_elsewhere_is_refused(self) -> None:
        page = {"entries": [_entry("1.0-1", "Release")], "next_collection_link": "https://elsewhere.invalid/?x"}
        with self.assertRaises(rebuild_alerts.LaunchpadError):
            rebuild_alerts.ubuntu_sources("opensc", lambda url: json.dumps(page).encode())

    def test_probe_lists_every_rebuilt_package(self) -> None:
        archives = _Archives(mint_packages={"backport": _packages(("fastfetch", "2.40.0-1"))})
        status, output = _run_main(archives, argv=["--probe"])
        self.assertEqual(status, 0, output)
        for row in rebuild_alerts.rebuilt_rows():
            self.assertIn(f"{row.source} (", output)
        self.assertIn("Mint zena backport: fastfetch 2.40.0-1", output)


def _entry(version: str, pocket: str) -> dict[str, str]:
    return {"source_package_version": version, "pocket": pocket, "component_name": "main", "status": "Published"}


class _NotJson(_Archives):
    def __call__(self, url: str) -> bytes:
        return b"<html>maintenance</html>" if url.startswith(rebuild_alerts.API) else super().__call__(url)


class BorrowedTest(unittest.TestCase):
    """The files of Ubuntu 24.04 that caramos-canon-capt-libs carries to Ubuntu 26.04: nobody else updates them there."""

    def test_the_versions_are_those_of_the_makefile(self) -> None:
        found = {one.source: one.version for one in rebuild_alerts.borrowed()}
        self.assertEqual(sorted(found), ["icu", "libxml2"])
        makefile = (REPO / rebuild_alerts.BORROWING).read_text(encoding="utf-8")
        self.assertIn(f"/libxml2_{found['libxml2']}_i386.deb", makefile)
        self.assertIn(f"/libicu74_{found['icu']}_i386.deb", makefile)

    def test_a_makefile_without_the_list_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "Makefile").write_text("PACKAGE := x\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                rebuild_alerts.borrowed(Path(temp) / "Makefile")

    def test_a_security_update_of_noble_alerts(self) -> None:
        one = rebuild_alerts.Borrowed("libxml2", "2.9.14+dfsg-1.3ubuntu3.10")
        for version, pocket, count in (("2.9.14+dfsg-1.3ubuntu3.10", "Security", 0), ("2.9.14+dfsg-1.3ubuntu3", "Release", 0),
                                       ("2.9.14+dfsg-1.3ubuntu3.11", "Security", 1), ("2.9.14+dfsg-1.3ubuntu3.11", "Updates", 1),
                                       ("2.9.14+dfsg-1.3ubuntu3.11", "Proposed", 0)):
            with self.subTest(version=version, pocket=pocket):
                lines = rebuild_alerts.behind([one], {"libxml2": [_source(version, pocket, "main")]})
                self.assertEqual(len(lines), count, lines)
        self.assertEqual(rebuild_alerts.behind([one], {"libxml2": [_source("2.9.14+dfsg-1.3ubuntu3.11", "Security", "main")]}), [
            "libxml2: Ubuntu noble-security has 2.9.14+dfsg-1.3ubuntu3.11, newer than the 2.9.14+dfsg-1.3ubuntu3.10 that "
            "packages/caramos-canon-capt-libs/Makefile carries to CaramOS 2.x"])

    def test_the_daily_run_looks_at_it(self) -> None:
        """Of the two runs of the workflow, the one for Mint 27: Ubuntu 24.04 has its own libxml2."""
        def main(dist: str, version: str) -> tuple[int, str]:
            archives = _Archives(ubuntu={"libxml2": [_source(version, "Security", "main")]}, dist=dist)
            return _run_main(archives, argv=["--dist", dist])

        status, output = main("adrien", "2.9.14+dfsg-1.3ubuntu3.99")
        self.assertEqual(status, 1, output)
        self.assertIn("libxml2: Ubuntu noble-security has 2.9.14+dfsg-1.3ubuntu3.99", output)
        self.assertEqual(main("adrien", "2.9.14+dfsg-1.3ubuntu3")[0], 0)
        self.assertEqual(main("zena", "2.9.14+dfsg-1.3ubuntu3.99")[0], 0)


class RowsTest(unittest.TestCase):
    def test_base_read_from_makefile(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            rebuilt = Path(temp, "rebuilt")
            rebuilt.mkdir()
            (rebuilt / "Makefile").write_text("PACKAGE := opensc\nUBUNTU_VERSION := 0.25.0~rc1-1ubuntu0.2\n")
            self.assertEqual(rebuild_alerts.base_of(rebuilt / "Makefile"), "0.25.0~rc1-1ubuntu0.2")
            own = Path(temp, "own")
            (own / "debian").mkdir(parents=True)
            (own / "Makefile").write_text("VERSION := $(shell dpkg-parsechangelog -S Version)\n")
            (own / "debian/changelog").write_text("fastfetch (2.71.0-0caramos1) noble; urgency=medium\n\n  * x\n")
            self.assertEqual(rebuild_alerts.base_of(own / "Makefile"), "2.71.0-0caramos1")

    def test_xfce4_settings_is_watched_on_resolute_alone(self) -> None:
        self.assertNotIn("xfce4-settings", {row.source for row in rebuild_alerts.rebuilt_rows()})
        row = {row.source: row for row in rebuild_alerts.alert_rows("resolute")}["xfce4-settings"]
        self.assertEqual((row.base, row.binaries), ("4.20.1-1ubuntu2", ("xfce4-settings", "xfce4-helpers")))
        self.assertIn(row, rebuild_alerts.rebuilt_rows("resolute"))

    def test_xfce4_taskmanager_is_watched_on_resolute_alone(self) -> None:
        self.assertNotIn("xfce4-taskmanager", {row.source for row in rebuild_alerts.rebuilt_rows()})
        row = {row.source: row for row in rebuild_alerts.alert_rows("resolute")}["xfce4-taskmanager"]
        self.assertEqual((row.base, row.binaries), ("1.5.8-1build1", ("xfce4-taskmanager",)))

    def test_rows_read_their_base(self) -> None:
        rows = {row.source: row for row in rebuild_alerts.alert_rows()}
        self.assertEqual(list(rows)[:2], ["opensc", "xfdesktop4"])
        self.assertLessEqual(set(rebuild_alerts.alert_rows()), set(rebuild_alerts.rebuilt_rows()))
        self.assertEqual(rows["opensc"].makefile, "packages/opensc/Makefile")
        self.assertEqual(rows["xfdesktop4"].binaries, ("xfdesktop4", "xfdesktop4-data"))
        for row in rebuild_alerts.rebuilt_rows():
            with self.subTest(row.source):
                self.assertEqual(row.base, rebuild_alerts.base_of(REPO / row.makefile))
        opensc = (REPO / "packages/opensc/Makefile").read_text(encoding="utf-8")
        self.assertIn(f"\nUBUNTU_VERSION := {rows['opensc'].base}\n", opensc)
        # Their base is the top of their changelog without +caramosN, as their Makefiles say too.
        for name in ("xfdesktop4", "xfce4-panel"):
            with self.subTest(name):
                top = (REPO / f"packages/{name}/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
                version = re.match(r"\S+ \((\S+)\)", top).group(1)
                self.assertEqual(re.sub(r"\+caramos\d+$", "", version), rows[name].base)

    def test_resolute_watches_what_sorts_just_above_ubuntu(self) -> None:
        """Our fcitx5 and xfce4-docklike-plugin of 26.04 are Ubuntu's revision with caramos1 behind it: Ubuntu's next
        revision replaces them on every 2.x computer, so the daily alert must look at them there."""

        rows = {row.source: row for row in rebuild_alerts.alert_rows("resolute")}
        self.assertEqual((rows["fcitx5"].base, rows["xfce4-docklike-plugin"].base), ("5.1.19-1", "0.5.1-2"))
        probed = [row.source for row in rebuild_alerts.rebuilt_rows("resolute")]
        self.assertEqual(len(probed), len(set(probed)))

    def test_a_row_is_for_the_series_that_its_package_is_built_for(self) -> None:
        """In the other series computers have Ubuntu's package as it is: an alert about it would never end."""

        noble, resolute = ({row.source for row in rebuild_alerts.alert_rows(series)} for series in ("noble", "resolute"))
        self.assertEqual(noble - resolute, set())
        self.assertEqual(resolute - noble, {"broadcom-sta", "evdi", "fcitx5", "xfce4-docklike-plugin", "xfce4-settings",
                                            "xfce4-taskmanager"})
        for source, _, makefile in rebuild_alerts.ALERTED:
            with self.subTest(source):
                alone = "\nSERIES_DEFAULT := resolute\n" in (REPO / makefile).read_text(encoding="utf-8")
                self.assertEqual(source not in noble, alone)

    def test_the_next_ubuntu_update_of_the_panel_alerts(self) -> None:
        row = {row.source: row for row in rebuild_alerts.alert_rows()}["xfce4-panel"]
        for version, alerts in (("4.18.4-1build2", 0), (row.base, 0), ("4.18.4-1ubuntu0.2", 1)):
            with self.subTest(version):
                ubuntu = {"xfce4-panel": [_source(version, "Security")]}
                self.assertEqual(len(rebuild_alerts.check([row], ubuntu=ubuntu, mint=_mint(), pins=PINS)), alerts)
                # What the alert stands for: apt takes the higher version, so such an update replaces the rebuild.
                self.assertEqual(rebuild_alerts._newer(version, f"{row.base}+caramos1"), bool(alerts))

    def test_an_ubuntu_change_of_the_drivers_alerts(self) -> None:
        # broadcom-sta and evdi are Debian's newer revision for resolute, numbered <Debian's>caramos1: an Ubuntu sync of
        # the same revision stays below it, an Ubuntu change of it or Debian's next revision is above (packages/README.md).
        rows = {row.source: row for row in rebuild_alerts.alert_rows("resolute")}
        for name, ubuntu_now in (("broadcom-sta", "6.30.223.271-29ubuntu1"), ("evdi", "1.14.15+dfsg-0ubuntu1")):
            row = rows[name]
            makefile = (REPO / row.makefile).read_text(encoding="utf-8")
            ours = re.search(r"^VERSION := (\S+)$", makefile, re.MULTILINE).group(1)
            self.assertEqual(ours, f"{row.base}caramos1")
            for version, alerts in ((ubuntu_now, 0), (row.base, 0), (f"{row.base}build1", 1), (f"{row.base}ubuntu1", 1)):
                with self.subTest(name, version=version):
                    ubuntu = {name: [_source(version, "Release")]}
                    found = rebuild_alerts.check([row], ubuntu=ubuntu, mint=_mint(), pins=PINS)
                    self.assertEqual(len(found), alerts)
            for version, wins in ((ubuntu_now, False), (row.base, False), (f"{row.base}build1", False),
                                  (f"{row.base}ubuntu1", True)):
                with self.subTest(name, apt=version):
                    self.assertEqual(rebuild_alerts._newer(version, ours), wins)

    def test_the_panel_of_resolute_has_a_base_of_its_own(self) -> None:
        row = {row.source: row for row in rebuild_alerts.alert_rows("resolute")}["xfce4-panel"]
        self.assertEqual(row.base, "4.20.7-1")
        # An update of Ubuntu wins over ours, and the alert says so.
        self.assertTrue(rebuild_alerts._newer("4.20.7-1ubuntu0.1", "4.20.7-1caramos1"))

    def test_veyon_row_follows_its_own_build(self) -> None:
        # The probe of 21/12/2026: noble carries veyon 4.7.5, below the 4.11 build CaramOS ships, so it gets a row whose
        # base is that build's version, not Ubuntu's (research/rebuild-alerts.md).
        rows = {row.source: row for row in rebuild_alerts.alert_rows()}
        self.assertEqual(list(rows), ["opensc", "xfdesktop4", "xfce4-panel", "veyon"])
        veyon = rows["veyon"]
        self.assertEqual(veyon.makefile, "packages/veyon/4.11/Makefile")
        top = (REPO / "packages/veyon/4.11/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(veyon.base, re.match(r"veyon \((\S+)\)", top).group(1))
        ubuntu = {
            "veyon": [_source("4.7.5+repack1-1ubuntu5", "Release"), _source("4.7.5+repack1-1ubuntu5.1", "Security")]
        }
        self.assertEqual(rebuild_alerts.check([veyon], ubuntu=ubuntu, mint=_mint(), pins=PINS), [])
        ubuntu = {"veyon": [_source("4.12.0+repack1-1~bpo24.04", "Backports")]}
        self.assertEqual(len(rebuild_alerts.check([veyon], ubuntu=ubuntu, mint=_mint(), pins=PINS)), 1)

    def test_binaries_match_debian_control(self) -> None:
        for row in rebuild_alerts.rebuilt_rows():
            control = (REPO / row.makefile).parent / "debian/control"
            if control.is_file():
                with self.subTest(row.source):
                    names = re.findall(r"^Package:\s*(\S+)", control.read_text(encoding="utf-8"), re.MULTILINE)
                    self.assertEqual(sorted(row.binaries), sorted(names))


# A fetch that a bug makes raise what main() does not expect, appended to a copy of mint_archive.py.
CRASHING_FETCH = "\n\ndef fetch(url, user_agent):\n    raise RuntimeError('a bug in fetch')\n"


class CrashTest(unittest.TestCase):
    """Run as the daily workflow runs it, anything unexpected exits 2 (a red run, no issue), never 1 (an issue)."""

    def run_copy(self, mint_archive_text: str, *, with_repo: bool) -> subprocess.CompletedProcess[str]:
        """Run a copy of rebuild_alerts.py next to mint_archive_text, in a repository of its own: with_repo links the
        real packages/ and tools/build/ into it, else it has neither (no Makefile to read a base from)."""

        temp = Path(tempfile.mkdtemp(prefix="rebuild-alerts-crash-"))
        self.addCleanup(shutil.rmtree, temp, True)
        qa = temp / "tools/qa"
        qa.mkdir(parents=True)
        (qa / "rebuild_alerts.py").write_bytes(Path(rebuild_alerts.__file__).read_bytes())
        (qa / "mint_archive.py").write_text(mint_archive_text, encoding="utf-8")
        if with_repo:
            (temp / "packages").symlink_to(REPO / "packages")
            (temp / "tools/build").symlink_to(REPO / "tools/build")
        else:
            (temp / "packages").mkdir()
            (temp / "packages/caramos-ota").symlink_to(REPO / "packages/caramos-ota")
        return subprocess.run(
            [sys.executable, "-I", "-B", str(qa / "rebuild_alerts.py")],
            capture_output=True, text=True, check=False, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )

    def test_crash_in_main_exits_2(self) -> None:
        real = Path(mint_archive.__file__).read_text(encoding="utf-8")
        result = self.run_copy(real + CRASHING_FETCH, with_repo=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in fetch", result.stderr)

    def test_crash_at_import_exits_2(self) -> None:
        result = self.run_copy("raise RuntimeError('a bug in mint_archive')\n", with_repo=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in mint_archive", result.stderr)

    def test_unreadable_base_exits_2(self) -> None:
        # The rows' bases are read from packages/*/Makefile when main() runs, not when the module is imported.
        real = Path(mint_archive.__file__).read_text(encoding="utf-8")
        result = self.run_copy(real + CRASHING_FETCH, with_repo=False)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertRegex(result.stderr, r"(?m)^error: .*packages/opensc/Makefile")


if __name__ == "__main__":
    unittest.main()
