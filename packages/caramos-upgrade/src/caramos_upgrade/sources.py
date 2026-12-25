"""The package sources of a computer, as they are on the release that it goes to: noble becomes resolute, and zena adrien.
Only text in, text out: the view uses mapped(), and the upgrade itself writes switched()."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from types import MappingProxyType

from caramos_convert.view import _stanzas, _switched_on, _uris, whose, without_credentials

from . import mint

# `deb [arch=amd64 signed-by=/a.gpg] https://example.org noble main`: what is before the suite, and the suite.
ONE_LINE = re.compile(r"(\s*deb(?:-src)?\s+(?:\[[^\]]*\]\s*)?[^\s#]+\s+)([^\s#]+)")


# The old release in the address itself, where nothing can be mapped: only the vendor knows the new one.
IN_ADDRESS = re.compile(r"(?<![a-z0-9.])(?:noble|zena|24\.04|22\.3)(?![a-z0-9]|\.\d)")


# The vendors that have the release in the address, and where each one has the new release: old -> new, looked up and tried on
# 2026-12-24. Nothing else is ever changed in an address, and one of these only when the new one answers during the preparation
# (packages.look). Without a / at the end.
MOVED = MappingProxyType({
    "https://ftp.postgresql.org/pub/pgadmin/pgadmin4/apt/noble": "https://ftp.postgresql.org/pub/pgadmin/pgadmin4/apt/resolute",
    "https://mega.nz/linux/repo/xUbuntu_24.04": "https://mega.nz/linux/repo/xUbuntu_26.04",
    "https://download.opensuse.org/repositories/home:/npreining:/debian-ubuntu-onedrive/xUbuntu_24.04":
        "https://download.opensuse.org/repositories/home:/npreining:/debian-ubuntu-onedrive/xUbuntu_26.04",
})
NOWHERE: Mapping[str, str] = MappingProxyType({})


def names_the_old_release(address: str) -> bool:
    return IN_ADDRESS.search(address.partition("://")[2].partition("/")[2]) is not None


def of_the_new_release(text: str, modern: bool) -> list[str]:
    """The addresses that are switched on and give a suite of the release that the computer has yet to go to."""
    new = re.compile(rf"(?:{'|'.join(mint.table()['to'].values())})(?![a-z0-9])")
    if not modern:
        return [_address(line) for line in text.split("\n") if (match := ONE_LINE.match(line)) and new.match(match[2])]
    return [without_credentials(entry.uri).rstrip("/") for stanza in _stanzas(text) if _switched_on(stanza)
            and any(new.match(word) for _, value in stanza.get("suites", []) for word in value.split())
            for entry in _uris(stanza)]


def suite(name: str) -> str:
    """`noble-updates` becomes `resolute-updates`. A name without one of the two codenames (`stable`, `./`) stays: such a
    source is for every release."""
    table = mint.table()
    for system in ("mint", "ubuntu"):
        name = re.sub(rf"(?<![a-z0-9]){table['from'][system]}(?![a-z0-9])", table["to"][system], name)
    return name


def mapped(text: str, modern: bool, moved: Mapping[str, str] = NOWHERE) -> str:
    """A .list, or a .sources (`modern`), with the suites of the new release, and with the new address of each source that is
    in `moved`. Every other character stays."""
    lines = text.split("\n")
    if not modern:
        return "\n".join(ONE_LINE.sub(lambda match: _at_the_new_place(match[1], [_address(match[0])], moved) + suite(match[2]), line, count=1)
                         if ONE_LINE.match(line) else line for line in lines)
    for stanza in _stanzas(text):
        there = [without_credentials(entry.uri).rstrip("/") for entry in _uris(stanza)]
        for number, _ in stanza.get("uris", []):
            lines[number - 1] = _at_the_new_place(lines[number - 1], there, moved)
        for number, value in stanza.get("suites", []):
            line = lines[number - 1]
            lines[number - 1] = line.removesuffix(value) + "".join(map(suite, re.split(r"(\s+)", value)))
    return "\n".join(lines)


def _at_the_new_place(line: str, there: Collection[str], moved: Mapping[str, str]) -> str:
    for old, new in moved.items():
        if old in there:
            # Whole words only: a folder below the address is another repository. What stands before the host is a password.
            scheme, _, rest = old.partition("://")
            line = re.sub(rf"(?<!\S)({scheme}://(?:[^\s/@]+@)?){re.escape(rest)}(/*)(?!\S)", lambda match: match[1] + new.partition("://")[2] + match[2], line)
    return line


def switched(text: str, modern: bool, off: Collection[str], moved: Mapping[str, str] = NOWHERE) -> str:
    """mapped(), with the sources switched off whose address is in `off`: they have nothing for the new release, and the
    person can switch them on again when they do."""
    lines = mapped(text, modern, moved).split("\n")
    if not modern:
        for number, line in enumerate(lines):
            if ONE_LINE.match(line) and _is_off(_address(line), off):
                lines[number] = f"# {line.lstrip()}"
        return "\n".join(lines)
    # From the end, for a line more moves those that follow.
    for stanza in reversed(_stanzas("\n".join(lines))):
        entries = _uris(stanza)
        kept = [entry.uri for entry in entries if not _is_off(without_credentials(entry.uri).rstrip("/"), off)]
        if len(kept) == len(entries) or not _switched_on(stanza):
            continue
        if kept:
            for number, _ in stanza["uris"]:
                lines[number - 1] = "#"
            lines[stanza["uris"][0][0] - 1] = f"URIs: {' '.join(kept)}"
        else:
            if "enabled" in stanza:
                lines[stanza["enabled"][0][0] - 1] = "Enabled: no"
            else:
                lines.insert(stanza["uris"][0][0] - 1, "Enabled: no")
    return "\n".join(lines)


def _is_off(address: str, off: Collection[str]) -> bool:
    """Ours too: CaramOS has files of its own for them, and in another file the address would be that of the old release."""
    return bool(whose(address)) or address in off


def of_the_old_release(text: str, modern: bool) -> list[str]:
    """The addresses that are switched on and still give a suite of the release that the computer comes from."""
    if not modern:
        return [_address(line) for line in text.split("\n") if (match := ONE_LINE.match(line)) and suite(match[2]) != match[2]]
    return [without_credentials(entry.uri).rstrip("/") for stanza in _stanzas(text) if _switched_on(stanza)
            and any(suite(word) != word for _, value in stanza.get("suites", []) for word in value.split())
            for entry in _uris(stanza)]


def _address(line: str) -> str:
    """Of a line of a .list, without a password."""
    return without_credentials(ONE_LINE.match(line)[1].split()[-1]).rstrip("/")
