"""The package sources of a computer, as they are on the release that it goes to: noble becomes resolute, and zena adrien.
Only text in, text out: the view uses it now, and the upgrade itself will write the same."""

from __future__ import annotations

import re

from caramos_convert.view import _stanzas

from . import mint

# `deb [arch=amd64 signed-by=/a.gpg] https://example.org noble main`: what is before the suite, and the suite.
ONE_LINE = re.compile(r"(\s*deb(?:-src)?\s+(?:\[[^\]]*\]\s*)?[^\s#]+\s+)([^\s#]+)")


def suite(name: str) -> str:
    """`noble-updates` becomes `resolute-updates`. A name without one of the two codenames (`stable`, `./`) stays: such a
    source is for every release."""
    table = mint.table()
    for system in ("mint", "ubuntu"):
        name = re.sub(rf"(?<![a-z0-9]){table['from'][system]}(?![a-z0-9])", table["to"][system], name)
    return name


def mapped(text: str, modern: bool) -> str:
    """A .list, or a .sources (`modern`), with the suites of the new release. Every other character stays."""
    lines = text.split("\n")
    if not modern:
        return "\n".join(ONE_LINE.sub(lambda match: match[1] + suite(match[2]), line, count=1) if ONE_LINE.match(line)
                         else line for line in lines)
    for stanza in _stanzas(text):
        for number, value in stanza.get("suites", []):
            line = lines[number - 1]
            lines[number - 1] = line.removesuffix(value) + "".join(map(suite, re.split(r"(\s+)", value)))
    return "\n".join(lines)
