"""The packages, for checks.py: which ones come, stay and go, and what the sources of the new release do not have."""

from __future__ import annotations

import gzip
import re
import zlib
from collections.abc import Iterable
from pathlib import Path

from caramos_convert import checks as convert_checks
from caramos_convert.view import Simulation, _read, _source_files, whose

from . import dkms, drivers, kernel, mint, mysql, sources
from .finding import Found
from .view import Known, UpgradeView

# What has to stay whatever apt thinks of it, beside Mint's own list.
OURS = re.compile(r"caramos-.*|fcitx5|fcitx5-lotus|xfce4-caramos-plugin|veyon-.*|opensc(?:-pkcs11)?|printer-driver-captdriver|fastfetch")
# No source has it: caramos-ota brings it from its own releases, the same for both CaramOS, and goes on doing so.
APP_CENTER = "caramos-app-center"
# Made on the computer by the App Center, which goes on having them: LINE, Waydroid, and the menu entry of Tailscale. No
# source has them either, and what they need is in Ubuntu or in a source of their own.
OF_THE_APP_CENTER = ("caramos-line", "caramos-tailscale", "caramos-waydroid")
# These two are for the way itself: no CaramOS 2 has them.
FOR_THE_WAY = ("caramos-upgrade", "caramos-convert")
# What was on the computer when it was installed, as dpkg's status then.
MEDIUM = Path("var/log/installer/initial-status.gz")
# What starts the computer. Not grub-common: in 26.04 grub2-common has its files, and Mint takes the empty one away.
BOOT = re.compile(r"grub-pc|grub-efi-amd64(?:-signed)?|grub2-common|shim-signed")


def look(view: UpgradeView, edition: str, states: dict[str, tuple[str, str]], found: Found) -> None:
    for address in _new_already(view.root):
        found.add("mixed", address)
    result = view.update()
    while not result.offline and (refused := {old for old, new in view.moved.items() if new in result.failed}):
        # The vendor's new address does not answer: the old one stays, and is reported below as every other.
        view.point_at_target(moved={old: new for old, new in view.moved.items() if old not in refused})
        result = view.update()
    if result.offline:
        found.add("offline", "clock" if result.clock else "")
        return
    if view.trouble:
        found.add("lists", view.trouble)
        return
    known = view.addresses()
    for address in result.failed:
        if convert_checks._needed(address, known[address]):
            found.add("source", address)
        else:
            found.off.append(address)
            found.add("foreign-src", address)
    for address in known:
        if not whose(address) and sources.names_the_old_release(address):
            found.add("old-address", address)
    if found.has("source"):
        # Everything that comes from there would seem to be missing, and nothing below would be true.
        return
    if found.off:
        view.point_at_target(found.off, view.moved)
    found.moved = dict(view.moved)
    for address in found.moved:
        found.add("new-address", address)
    here = [name for name, (_, state) in states.items() if state == "installed"]
    then = view.known(here)
    held = [name for name in here if states[name][0] == "hold" and name in then
            and then[name].candidate not in ("(none)", then[name].installed)]
    # Chrome that somebody keeps at its version is in nobody's way: it stays there, as long as apt finds a way with it.
    apart = [name for name in held if _of_others_alone(view, name, then[name])]
    if stop := [name for name in held if name not in apart]:
        found.add("held", " ".join(stop))
    absorbed = _absorbed(view, here, then)
    left, dropped = _without_target(view, [name for name in here if name not in absorbed], then, found)
    _modules(view, then, found)
    names, missing = view.wanted(edition)
    if missing:
        found.add("missing", " ".join(missing))
        return
    found.simulation = view.plan(names)
    if found.simulation.error:
        # While a release of CaramOS 2 comes out its caramos-ota is the last to come: that ends by itself in some hours.
        short = view.not_out_yet()
        # A package that is held or half there is the reason, and is named already. An app of the person's own source that is
        # held is one only when nothing has to be waited for.
        if apart and not short and not found.has("held"):
            found.add("held", " ".join(apart))
        if not found.has("held", "dpkg-broken"):
            found.add(*(("missing", " ".join(short)) if short else ("solver", found.simulation.error)))
        return
    if not found.simulation.upgrades:
        found.add("solver")
        return
    important = {*mint.table()["important"], f"mint-meta-{edition}"}
    used = _chosen(view.root, found.simulation.removals) | _in_the_menu(view.root, found.simulation.removals)
    used -= _replaced(view, found.simulation) | absorbed
    unwanted = {*mint.removals(edition), *mint.table()["must_be_absent"], *kernel.goes(here),
                *view.replaced_drivers(here, names)}
    lost = [name for name in found.simulation.removals if name not in unwanted and (name in important or OURS.fullmatch(name)
            or BOOT.fullmatch(name) or name in left or name in used)]
    if lost:
        found.add("removes", " ".join(lost))
    _databases(view.root, found)
    keep = _old_clusters(view.root, here, then, found)
    # What apt leaves at the version of the old release although there is another one: a pin of the person's, or a newer
    # version from a source that is gone.
    stay = [name for name in here if name in then and name not in held and name not in FOR_THE_WAY
            and name not in found.simulation.upgrades and name not in found.simulation.removals]
    old = [name for name in stay if then[name].left_behind()
           or OURS.fullmatch(name) and name not in (APP_CENTER, *OF_THE_APP_CENTER) and not then[name].addresses]
    behind = [name for name in old if OURS.fullmatch(name) or name in important]
    behind += [name for name in here if name in then and name not in behind and name not in held and then[name].passed_over()]
    if behind:
        found.add("behind", " ".join(behind))
    if stays := [name for name in old if name not in behind] + apart:
        found.add("stays", " ".join(stays))
    if gone := [name for name in dropped if name in stay and name not in keep]:
        found.add("dropped", " ".join(gone))


def _databases(root: Path, found: Found) -> None:
    """The servers whose new version rewrites the data at its first start, so that the old one cannot read it any more (seen with
    the packages of 24.04 and 26.04). The person has to save a copy before, as nothing but the way back brings it again."""
    comes = {*found.simulation.installs, *found.simulation.upgrades}
    if "mysql-server" in comes and "mysql-server-8.0" in found.simulation.removals:
        found.add("mysql")
        if lines := mysql.refused(root):
            found.add("mysql-setting", "\n".join(lines))
    if "mariadb-server" in found.simulation.upgrades:
        found.add("mariadb")
        if lines := mysql.refused_by_mariadb(root):
            found.add("mariadb-setting", "\n".join(lines))


def _old_clusters(root: Path, here: Iterable[str], then: dict[str, Known], found: Found) -> set[str]:
    """PostgreSQL keeps each version in packages of its own. The one that the new release has not got stays, runs on with its
    data and gets no updates, until the person moves the data: a line for each cluster. Gives the packages these need."""
    need = set()
    for name in here:
        if (match := re.fullmatch(r"postgresql-(\d+)", name)) and name in then and not then[name].addresses:
            for cluster in sorted(root.glob(f"etc/postgresql/{match[1]}/*/postgresql.conf")):
                found.add("postgresql", f"{match[1]} {cluster.parent.name}")
                need |= {name, f"postgresql-client-{match[1]}"}
    return need


def _new_already(root: Path) -> list[str]:
    """Mint's and Ubuntu's servers where the computer's own sources give the new release: somebody has begun by hand, and what
    this computer is nobody can tell from its packages any more."""
    found = []
    for path in (root / "etc/apt/sources.list", *_source_files(root / "etc/apt/sources.list.d")):
        if path.is_file():
            found += [address for address in sources.of_the_new_release(_read(path), path.suffix == ".sources")
                      if convert_checks.OFFICIAL_HOST.match(address)]
    return list(dict.fromkeys(found))


def _chosen(root: Path, names: Iterable[str]) -> set[str]:
    """Those that somebody has asked for: no other package has brought them, and they did not come with the system. The
    installer gives no package of the medium apt's mark, so its own list of them counts too. Not a library, whose name
    changes with its version: what needed the old one is among the others."""
    with_the_system = _of_the_medium(root)
    marks = convert_checks._word(root / "var/lib/apt/extended_states")
    brought = set()
    for stanza in marks.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in stanza.splitlines() if ": " in line)
        if fields.get("Auto-Installed") == "1":
            name, architecture = fields.get("Package", ""), fields.get("Architecture", "")
            brought.add(name if architecture in ("", "all", "amd64") else f"{name}:{architecture}")
    return {name for name in names if name not in brought | with_the_system and not name.startswith("lib")}


def _in_the_menu(root: Path, names: Iterable[str]) -> set[str]:
    """Those that have a program in the menu. Firefox and LibreOffice came with the system, and people work with them."""
    found = set()
    for name in names:
        for form in (name, f"{name}:amd64"):
            files = convert_checks._word(root / f"var/lib/dpkg/info/{form}.list")
            if re.search(r"^/usr/share/applications/.+\.desktop$", files, re.MULTILINE):
                found.add(name)
    return found


def _of_the_medium(root: Path) -> set[str]:
    try:
        with gzip.open(root / MEDIUM, "rt", encoding="utf-8", errors="replace") as text:
            return {line.split()[1] for line in text if line.startswith("Package: ")}
    except (OSError, EOFError, zlib.error):
        return set()


def _replaced(view: UpgradeView, simulation: Simulation) -> set[str]:
    """What goes because a package that comes is the same thing under another name."""
    if not simulation.removals:
        return set()
    coming = view.candidates([*simulation.installs, *simulation.upgrades])
    return {word for fields in coming.values() for part in fields.get("Replaces", "").split(",") if (word := part.split(" (")[0].strip())
            and word in fields.get("Provides", "")}


def _absorbed(view: UpgradeView, here: Iterable[str], then: dict[str, Known]) -> set[str]:
    """What a newer version of another package on this computer has in itself by now, from the same source: WineHQ gives
    wine-stable-amd64 and wine-stable-i386 for 24.04, and for 26.04 wine-stable alone. Both Replaces and Conflicts: that is
    how a package takes a whole other one over."""
    gone = {name: name.partition(":")[0] for name in here if name in then and not then[name].addresses}
    # Those of a person's own sources: whatever Ubuntu and Mint have renamed is known to _replaced().
    others = [name for name in here if name in then and then[name].offered() and _of_others_alone(view, name, then[name])] if gone else []
    if not others:
        return set()
    now = view.known(gone, here=True)
    found = set()
    for heir, fields in view.candidates(others).items():
        taken = _words(fields.get("Replaces", "")) & _words(fields.get("Conflicts", ""))
        found |= {name for name, plain in gone.items() if plain in taken and name in now and heir in then
                  and _hosts(now[name]) & _hosts(then[heir])}
    return found


def of_others(view: UpgradeView, names: Iterable[str]) -> set[str]:
    """Those that came from a source that the person added, as the computer's own lists say."""
    now = view.known(list(names), here=True)
    return {name for name, known in now.items() if _of_others_alone(view, name, known)}


def _hosts(known: Known) -> set[str]:
    return {address.partition("://")[2].partition("/")[0] for address in known.addresses}


def _words(field: str) -> set[str]:
    """The names in a field such as Replaces, without the versions."""
    return {part.split()[0].partition(":")[0] for part in field.split(",") if part.split()}


def _of_others_alone(view: UpgradeView, name: str, known: Known) -> bool:
    """Whether only sources that the person added have it."""
    official = _official(view)
    return not OURS.fullmatch(name) and bool(known.addresses) and not any(
        whose(address) or convert_checks.OFFICIAL_HOST.match(address) or address in official for address in known.addresses)


def _without_target(view: UpgradeView, here: Iterable[str], then: dict[str, Known], found: Found) -> tuple[set[str], set[str]]:
    """The packages of the person that no source of the new release has. One that came from a source stops, because its
    next version would never come, or only for the old release. One that somebody installed from a file stays as it is:
    these are the first names that come back. The others are what Mint or Ubuntu had and dropped, and the person has asked
    for."""
    alone = [name for name in here if name in then and not then[name].addresses
             and not OURS.fullmatch(name) and not name.startswith("linux-")]
    if not alone:
        return set(), set()
    now = view.known(here, here=True)
    files, official, foreign = [], [], {}
    for name in alone:
        addresses = now[name].addresses if name in now else frozenset()
        if not addresses:
            files.append(name)
        elif any(whose(address) or convert_checks.OFFICIAL_HOST.match(address) or address in _official(view) for address in addresses):
            official.append(name)
        else:
            foreign.setdefault(min(addresses), []).append(name)
    for address, names in sorted(foreign.items()):
        found.add("foreign-pkg", f"{address} {' '.join(names)}")
    # A computer whose own lists were never read, or were cleared, has no source for anything: that says nothing.
    told = [name for name in files if name not in drivers.CANON_FILES]
    if told != files and not any(one.offered() for one in view.known([drivers.CANON_LIBRARIES]).values()):
        told = files
    if told and any(one.addresses for one in now.values()):
        found.add("local-pkg", " ".join(told))
    return set(files), _chosen(view.root, official)


def _modules(view: UpgradeView, then: dict[str, Known], found: Found) -> None:
    """The kernel modules that would not be there on the new kernel. Not those of a package that is named already."""
    named = " ".join(problem.detail for problem in found.problems if problem.code == "foreign-pkg").split()
    others = {new: old for old, new in drivers.SUCCESSORS.items() if old in then}
    # The successor builds the module that the old package has built.
    brought = {name for name, one in view.known(list(others)).items() if one.offered()} if others else set()
    coming = {name for name, one in then.items() if one.addresses} | set(named) | {others[name] for name in brought}
    version = view.candidates([kernel.META]).get(kernel.META, {}).get("Version", "")
    alone = dkms.look(view.root, coming, version)
    # Also when it is built for no kernel here: the package itself would not install.
    offered = {name: one.get("Version", "") for name, one in view.candidates([one for one in dkms.TOO_OLD if one in then or one in brought]).items()}
    if waits := dkms.too_old(offered, version):
        # By the name that is on this computer: that is what a person can take away.
        found.add("dkms-kernel", " ".join(sorted(name if name in then else others[name] for name in waits)))
    if alone:
        found.add("dkms", " ".join(f"{module.name}/{module.version}".rstrip("/") for module in alone))


def _official(view: UpgradeView) -> set[str]:
    """The mirrors that the person chose for Mint and Ubuntu."""
    return {address for address, files in view.addresses().items()
            if any(name.startswith(convert_checks.OFFICIAL_FILE) for name in files)}
