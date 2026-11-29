"""Translations: the gettext domain caramos-ky-so (po/vi.po in the source package). Vietnamese first; the msgids
are English."""

from __future__ import annotations

import gettext
import os

DOMAIN = "caramos-ky-so"
LOCALE_DIR = os.environ.get("CARAMOS_KY_SO_LOCALEDIR", "/usr/share/locale")

_translation = gettext.translation(DOMAIN, localedir=LOCALE_DIR, fallback=True)


def _(message: str) -> str:
    return _translation.gettext(message)


def ngettext(singular: str, plural: str, count: int) -> str:
    return _translation.ngettext(singular, plural, count)


def is_vietnamese() -> bool:
    """Whether the window speaks Vietnamese (a vi translation is loaded): names of the roots follow it."""

    return _translation.info().get("language", "").lower().startswith("vi")
