"""What speaks against the upgrade of this computer, all of it at once, and what the person should know (design of the
upgrade, section 3). Everything here only reads: the one place that is written is the folder of the view."""

from __future__ import annotations

from caramos_convert import checks as convert_checks
from caramos_convert import homes, texts, timeshift
from caramos_convert.checks import LOW_BATTERY
from caramos_convert.view import Simulation, ViewError

from . import computer, packages, rehearse, room
from .finding import Found
from .view import UpgradeView


def examine(view: UpgradeView, edition: str) -> Found:
    """Look at the computer of the view. Reads the sources of the new release over the network, unless the disk is too
    full for that. dpkg must not be at work meanwhile (caramos_convert.checks.busy)."""
    root, found = view.root, Found(timeshift=timeshift.state(view.root))
    if edition in rehearse.UNTRIED:
        found.add("untried", edition.capitalize())
    if convert_checks._live(root):
        found.add("live")
    else:
        for detail in convert_checks._not_copied(root):
            found.add("file-system", detail)
    if (word := computer.cgroup1(root)) is not None:
        found.add("cgroup1", word)
    if (role := computer.lab(root)) == "student":
        found.add("veyon-pupil")
    elif role is not None:
        found.add("veyon-lab")
    if (role := computer.epoptes(root)) is not None:
        found.add("epoptes-lab", role)
    if findings := [item for item in homes.look(root, edition) if item.code in computer.HOMES]:
        found.add("home", texts.home_detail([(item.user, item.code, item.path, item.inside, item.many) for item in findings]))
    if closed := computer.closed_homes(root):
        found.add("encrypted-home", " ".join(closed))
    if unseen := computer.unseen_homes(root):
        found.add("unseen-home", " ".join(unseen))
    if (efi := computer.efi(root)) is not None:
        found.add("efi", efi)
    # The lists of the new release alone take some 300 MB: where there is no room in any case they are not read.
    too_full = room.too_full(root, Simulation(), 0, 0)
    there_is_room = not any(folder != "/boot" for folder, _, _ in too_full)
    if there_is_room:
        view.point_at_target()
    try:
        states = view.states()
        broken = convert_checks._broken(root, states, view.check() if there_is_room else "")
    except ViewError as error:
        states, broken = {}, str(error)
    if broken:
        found.add("dpkg-broken", broken)
    if (series := computer.nvidia(root, states)) is not None:
        found.add("nvidia470", str(series))
    if computer.old_veyon(root, states):
        found.add("veyon-old")
    if there_is_room and states:
        packages.look(view, edition, states, found)
        copy = room.copy_bytes(root, found.timeshift == timeshift.READY, found.simulation)
        if copy is None:
            found.add("unmeasured")
        too_full = room.too_full(root, found.simulation, room.rehearsal_bytes(view, found.simulation), copy or 0)
    for folder, needed, free in too_full:
        found.add(*(("boot", f"{needed} {free}") if folder == "/boot" else ("disk", f"{folder} {needed} {free}")))
    charge = convert_checks._battery(root)
    if charge is not None and charge < LOW_BATTERY:
        found.add("battery", str(charge))
    metered = convert_checks.metered(root)
    if metered:
        found.add("metered")
    elif metered is None:
        found.add("metered-unknown")
    return found
