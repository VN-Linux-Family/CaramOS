"""CaramOS Looks's words in the session's language. The code and the look files are written in Vietnamese first; a
session in any other language gets English: from en.json for the code's words (tr), from the "en" half of a look
file's {"vi": ..., "en": ...} (pick). CaramOS Xfce installs in English, CaramOS Cinnamon in Vietnamese."""

import json
import os
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
VARIANT = re.compile(r"( (sáng|tối)|, (light|dark))$")


def language(env=None):
    """"vi" or "en", the way gettext picks a catalog: the locale from LC_ALL, LC_MESSAGES or LANG, then LANGUAGE's
    first entry unless the locale is C."""
    env = os.environ if env is None else env
    locale = next((env[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if env.get(k)), "")
    if locale.split(".")[0] in ("", "C", "POSIX"):
        return "en"
    first = next((x for x in env.get("LANGUAGE", "").split(":") if x), locale)
    return "vi" if first.startswith("vi") else "en"


def time_language(env=None):
    """"vi" or "en" for dates, from LC_ALL, LC_TIME or LANG: day and month names follow LC_TIME, and Cinnamon's own
    clock also picks its date formats by LC_TIME's language. An English session with Vietnamese dates says "Thứ năm"."""
    env = os.environ if env is None else env
    locale = next((env[k] for k in ("LC_ALL", "LC_TIME", "LANG") if env.get(k)), "")
    return "vi" if locale.startswith("vi") else "en"


LANG = language()
TIME_LANG = time_language()
EN = json.loads((HERE / "en.json").read_text(encoding="utf-8"))


def tr(s):
    """The code's Vietnamese words, or their English from en.json (the words themselves when it has none)."""
    return s if LANG == "vi" else EN.get(s, s)


def pick(d):
    """A look file's {"vi": ..., "en": ...} in the session's language; plain strings as they are."""
    if isinstance(d, dict):
        return d.get(LANG) or d.get("vi") or d.get("en") or ""
    return str(d or "")


def bare(name):
    """A look's name without its light or dark ("Kiểu Windows sáng" -> "Kiểu Windows"), as the sidebar says it."""
    return VARIANT.sub("", name)


def listing(names):
    """["a", "b", "c"] -> "a, b và c"."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + tr(" và ") + names[-1]


def megabytes(n):
    """A download's size in MB, one decimal, with the decimal mark of the session's language."""
    s = f"{n / 1e6:.1f}"
    return s.replace(".", ",") if LANG == "vi" else s
