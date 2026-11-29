"""The signing window's settings, in ~/.config/caramos-ky-so/settings.json: the PKCS#11 library to use (empty: chosen
per token), a timestamp server (empty: automatic), and the stamp choices. Never the PIN."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path


def path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "caramos-ky-so" / "settings.json"


@dataclass
class Settings:
    module: str = ""
    tsa_url: str = ""
    visible: bool = True
    page: str = "last"
    reason: str = ""
    location: str = ""


def load() -> Settings:
    try:
        raw = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    known = {f.name for f in fields(Settings)}
    values = {k: v for k, v in raw.items() if k in known and isinstance(v, type(getattr(Settings(), k)))}
    return Settings(**values)


def save(settings: Settings) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(target)
