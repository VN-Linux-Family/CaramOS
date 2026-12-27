"""State reading helpers for the desktop notifier."""

from __future__ import annotations

import json
import re
from typing import Any

from caramos_ota import series
from caramos_ota.constants import RELEASE_FILE
from caramos_ota.i18n import _, localized, prefers_vietnamese
from caramos_ota.manifest import (manifest_for_plan, own_version_entries, resolve_update_plan, version_entries,
                                  version_only_update)
from caramos_ota.models import ReleaseInfo
from caramos_ota_update.desktop import applies_here
from caramos_ota_update.registry import version_lt

from .constants import STATE_FILE

# The daily check names an update that only changes the version number this way (caramos_ota.apt.detect_updates).
RELEASE_METADATA_NAME = "CaramOS release metadata"
# Migration IDs, which old state files show instead of a title: 20261018120000_restore_taskbar, v1_0_12.
TECHNICAL_NAME = re.compile(r"^(\d{14}_[a-z0-9_]+|v\d+_\d+_\d+)$")


def read_available_update() -> dict[str, Any] | None:
    try:
        if not STATE_FILE.exists():
            return None
        with STATE_FILE.open("r", encoding="utf-8") as handle:
            state = json.load(handle)
        if not isinstance(state, dict) or state.get("schema") not in (1, 2):
            return None
        available = state.get("available_update")
        if not isinstance(available, dict):
            return None
        packages = available.get("packages")
        if not isinstance(packages, list) or not packages:
            return None
        return available
    except Exception:
        return None


def format_value(value: object, fallback: str | None = None) -> str:
    if fallback is None:
        fallback = _("Unknown")
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def normalize_package(pkg: object) -> dict[str, object]:
    if isinstance(pkg, dict):
        name = format_value(localized(pkg, "name") or pkg.get("package"), "")
        current = format_value(pkg.get("current_version") or pkg.get("installed_version"))
        available = format_value(
            pkg.get("available_version") or pkg.get("candidate_version") or pkg.get("min_version")
        )
        return {
            "name": name,
            "current": current,
            "available": available,
            "description": format_value(localized(pkg, "description"), ""),
            "required": pkg.get("required"),
        }
    return {
        "name": format_value(pkg, ""),
        "current": _("Unknown"),
        "available": _("Unknown"),
        "description": "",
        "required": None,
    }


def version_text(value: object) -> str:
    """A version number from the state, or "" when it is missing."""

    text = format_value(value, "")
    return "" if text == _("Unknown") else text


def update_versions(update_info: dict[str, Any]) -> tuple[str, str]:
    """(installed version, version after the update); "" for one that is not known."""

    return (
        version_text(update_info.get("current_version") or update_info.get("from_version")),
        version_text(update_info.get("release") or update_info.get("to_version")),
    )


def version_rows(update_info: dict[str, Any]) -> list[tuple[str, str]]:
    """(title, notes) of each hotfix the update brings ("version_entries", caramos_ota.manifest.version_entries), in
    this session's language; none for a state file written before 1.5.2.5."""

    entries = update_info.get("version_entries")
    if not isinstance(entries, list):
        return []
    vietnamese = prefers_vietnamese()
    rows: list[tuple[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        title = format_value(localized(entry, "title"), "")
        notes = entry.get("notes") if vietnamese else (entry.get("notes_en") or entry.get("notes"))
        lines = [str(note).strip() for note in notes if str(note).strip()] if isinstance(notes, list) else []
        if title:
            rows.append((title, "\n".join(lines)))
    return rows


def running_version_rows(version: str) -> list[tuple[str, str]]:
    """(title, notes) of the version that this computer runs, as version_rows has them; none for a version without notes
    of its own. A new installation and a computer that was updated in the night are never offered that version."""

    return version_rows({"version_entries": own_version_entries(version)})


def change_rows(update_info: dict[str, Any]) -> list[tuple[str, str]]:
    """(title, description) of each change the update brings, in this session's language, the newest first: who comes
    over several versions at once reads first what the newest one brings.

    A change named by its migration ID (old state files) shows its description alone. The versions the update brings
    come before the migrations, a row each with their own title and notes; without them, the daily check's entry for an
    update that only changes the version number says so in words.
    """

    _current, target = update_versions(update_info)
    hotfixes = version_rows(update_info)
    rows: list[tuple[str, str]] = []
    for raw in update_info.get("packages") or []:
        package = normalize_package(raw)
        title, description = str(package["name"]), str(package["description"])
        if title == RELEASE_METADATA_NAME:
            if hotfixes:
                continue
            title = _("Version information")
            description = (_("The system will record that it runs CaramOS %s.") % target) if target else ""
        elif not title or TECHNICAL_NAME.match(title):
            title, description = description, ""
        if description == title:
            description = ""
        if title:
            rows.append((title, description))
    rows = hotfixes + rows[::-1]   # the plan has the migrations in the order in which they run
    return rows or [(_("CaramOS update"), "")]


def size_parts(size: object) -> list[str]:
    """The parts of an update's size text, which joins one part per migration with " + ", without repeats."""

    parts: list[str] = []
    for part in format_value(size, "").split(" + "):
        part = part.strip()
        if part and part not in parts:
            parts.append(part)
    return parts


def _read_release_info() -> ReleaseInfo | None:
    values: dict[str, str] = {}
    try:
        with RELEASE_FILE.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"')
    except Exception:
        return None
    if values.get("NAME") != "CaramOS":
        return None
    return ReleaseInfo(
        name="CaramOS",
        version=format_value(values.get("VERSION")),
        codename=format_value(values.get("UBUNTU_CODENAME"), series.here().ubuntu),
        channel=format_value(values.get("CHANNEL"), "stable"),
    )


def _read_release_version() -> str:
    release_info = _read_release_info()
    return release_info.version if release_info else _("Unknown")


def read_no_update_status() -> dict[str, str]:
    release_info = _read_release_info()
    current_version = release_info.version if release_info else _("Unknown")
    latest_version = current_version
    if release_info:
        try:
            latest_version = resolve_update_plan(release_info, persist_ledger=False).target_version
        except Exception:
            pass
    return {
        "current_version": current_version,
        "latest_version": latest_version,
        "channel": release_info.channel if release_info else "stable",
    }


def resolve_available_update_now() -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Resolve pending migrations without executing migration modules."""

    release_info = _read_release_info()
    status = read_no_update_status()
    if release_info is None:
        return None, status
    try:
        plan = resolve_update_plan(release_info, persist_ledger=False)
        manifest = manifest_for_plan(plan, release_info)
    except Exception:
        return None, status

    status["latest_version"] = plan.target_version
    # Only what changes this edition is an update, as for the daily check (caramos_ota.apt.detect_updates): the
    # runner records the other edition's migrations as done. A newer version with nothing else is one too.
    packages = [
        {
            "name": item.title,
            "current_version": "",
            "available_version": "",
            "description": item.summary,
            "required": False,
            "name_en": item.title_en,
            "description_en": item.summary_en,
        }
        for item in plan.migrations
        if applies_here(item)
    ]
    if not packages:
        if not version_lt(release_info.version, plan.target_version):
            return None, status
        packages = [version_only_update(release_info.version, plan.target_version).__dict__]
    update_info = {
        "detected_at": "manual",
        "release": manifest.release,
        "to_version": manifest.release,
        "manifest_source": manifest.source,
        "current_version": release_info.version,
        "from_version": release_info.version,
        "channel": manifest.channel,
        "severity": manifest.severity,
        "size": manifest.size,
        "size_en": manifest.size_en,
        "title": manifest.title,
        "summary": manifest.summary,
        "title_en": manifest.title_en,
        "summary_en": manifest.summary_en,
        "release_notes_vi": manifest.release_notes_vi,
        "release_notes_en": manifest.release_notes_en,
        "migration_ids": [item.migration_id for item in plan.migrations],
        "packages": packages,
        "version_entries": version_entries(release_info.version, manifest.release),
    }
    return update_info, status
