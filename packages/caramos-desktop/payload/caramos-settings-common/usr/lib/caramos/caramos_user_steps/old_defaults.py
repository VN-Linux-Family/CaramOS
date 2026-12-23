"""The values CaramOS once set (S4), shipped as /usr/share/caramos/adoption/old-defaults.json.

Only these may be replaced in a person's account: a value that is not in the lists is the person's. A missing or
broken file makes every answer False, so nothing changes.

A person can have chosen a listed value too. No step may follow the dconf key /org/nemo/desktop/trash-icon-visible, of
which both values are listed, nor a file of ~/.config/autostart: tools/build/adoption/README.md, "What S4 cannot tell".
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PATH = Path("usr/share/caramos/adoption/old-defaults.json")
MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class OldDefaults:
    dconf: dict[str, Any] = field(default_factory=dict)
    xfconf: dict[str, Any] = field(default_factory=dict)
    spices: dict[str, Any] = field(default_factory=dict)
    ini: dict[str, Any] = field(default_factory=dict)
    files: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> OldDefaults:
        try:
            with open(path, "rb") as stream:
                data = json.loads(stream.read(MAX_BYTES).decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            return cls()
        if not isinstance(data, dict) or data.get("schema") != 1:
            return cls()
        parts = {}
        for name in ("dconf", "xfconf", "spices", "ini", "files"):
            value = data.get(name, {})
            parts[name] = value if isinstance(value, dict) else {}
        return cls(**parts)

    def has_dconf(self, path: str, value: str) -> bool:
        """`value` as `dconf read` prints it."""
        return _listed(self.dconf.get(path), value)

    def has_xfconf(self, channel: str, property: str, value: list | None) -> bool:
        """`value` in the form of S4: `["int", "40"]`, an array `["array", [["int", "1"], ...]]`."""
        properties = self.xfconf.get(channel)
        return isinstance(properties, dict) and value is not None and _listed(properties.get(property), value)

    def has_spice(self, uuid: str, key: str, value: Any) -> bool:
        """`value` as the applet's settings file holds it (decoded JSON); the list holds it as JSON text. Compared as
        canonical JSON, so the type counts: `true`, `1` and `1.0` are three values."""
        keys = self.spices.get(uuid)
        listed = keys.get(key) if isinstance(keys, dict) else None
        if not isinstance(listed, list):
            return False
        try:
            wanted = _canonical(value)
        except (TypeError, ValueError):
            return False
        for text in listed:
            try:
                if isinstance(text, str) and _canonical(json.loads(text)) == wanted:
                    return True
            except (TypeError, ValueError):
                continue
        return False

    def has_ini(self, file: str, section: str, key: str, value: str) -> bool:
        """`file` relative to the home folder, `section` "" for keys before the first section."""
        sections = self.ini.get(file)
        keys = sections.get(section) if isinstance(sections, dict) else None
        return isinstance(keys, dict) and _listed(keys.get(key), value)

    def has_file(self, relative: str, sha256: str) -> bool:
        return _listed(self.files.get(relative), sha256)


def _listed(values: object, value: object) -> bool:
    return isinstance(values, list) and value in values


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))
