"""Sáng hay tối: "Tự động". The look turns dark in the evening and light in the morning, at sunset and sunrise or at an
hour picked, in both editions.

- CaramOS Looks (engine.py apply) keeps what was picked in auto-dark.json and the time of the next switch, in seconds,
  in auto-dark.next. It writes a systemd timer of the account's (~/.config/systemd/user) that runs auto-dark.sh every
  5 minutes, and the session runs it at login (the Cinnamon extension, Xfce's session.py). auto-dark.sh only compares
  `date +%s` with auto-dark.next: Python starts only when a switch is due (engine.py auto-dark).
- Switching by hand (Control Center's Tối tile, engine.py variant) stays until the next sunset or sunrise.
- Sunrise and sunset come from the coordinates of the time zone (zone1970.tab), no location needed. Without them (a
  zone the table does not have, the poles' summer and winter): 18:00 and 06:00.
- Another choice in Sáng hay tối, CaramOS's own look or a look with no "auto" takes it all away again (off())."""
import datetime
import json
import math
import os
import pathlib
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
UNITS = pathlib.Path.home() / ".config/systemd/user"
NAME = "caramos-look-auto-dark"
SETTINGS = "auto-dark.json"
NEXT = "auto-dark.next"
SCRIPT = HERE / "auto-dark.sh"
SUN = "sun"
# The hours offered (CaramOS Looks): dark from, light from. "sun" is sunset, sunrise.
DARK_HOURS = (SUN, "17:00", "18:00", "19:00", "20:00", "21:00", "22:00")
LIGHT_HOURS = (SUN, "05:00", "06:00", "07:00", "08:00", "09:00")
DEFAULT = {"dark": SUN, "light": SUN}
FALLBACK = {"dark": "18:00", "light": "06:00"}
RETRY = 3600  # seconds: a switch that failed is tried again an hour later, not every 5 minutes
ZONES = pathlib.Path("/usr/share/zoneinfo/zone1970.tab")
TZDATA = pathlib.Path("/usr/share/zoneinfo/tzdata.zi")
LOCALTIME = pathlib.Path("/etc/localtime")


def clean(value):
    """What was picked, as kept: {"dark": hour, "light": hour}, or None for "Tự động" off (also for nonsense)."""
    if not isinstance(value, dict):
        return None
    dark, light = value.get("dark", SUN), value.get("light", SUN)
    if dark not in DARK_HOURS or light not in LIGHT_HOURS:
        return None
    return {"dark": dark, "light": light}


def settings(conf):
    """What is picked (clean()), None when "Tự động" is off."""
    try:
        return clean(json.loads((conf / SETTINGS).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------------------- the sun
def zone_name():
    """The computer's time zone, as tzdata names it ("Asia/Ho_Chi_Minh"); None when it cannot be told."""
    name = os.environ.get("TZ", "").lstrip(":")
    if not name:
        try:
            name = os.readlink(LOCALTIME).split("zoneinfo/", 1)[1]
        except (OSError, IndexError):
            try:
                name = pathlib.Path("/etc/timezone").read_text(encoding="utf-8").strip()
            except OSError:
                return None
    return name or None


def coordinates(name):
    """(latitude, longitude) of a time zone from zone1970.tab, following tzdata's links (Asia/Saigon is
    Asia/Ho_Chi_Minh); None when the table does not have it."""
    try:
        for line in TZDATA.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[0] == "L" and parts[2] == name:
                name = parts[1]
                break
    except OSError:
        pass
    try:
        lines = ZONES.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        cols = line.split("\t")
        if len(cols) >= 3 and cols[2] == name:
            return parse_iso6709(cols[1])
    return None


def parse_iso6709(text):
    """"+1045+10640" (±DDMM±DDDMM, or with seconds) -> (10.75, 106.667)."""
    cut = max(text.rfind("+"), text.rfind("-"))
    out = []
    for part, degrees in ((text[:cut], 2), (text[cut:], 3)):
        sign = -1 if part[0] == "-" else 1
        digits = part[1:]
        d, m, s = int(digits[:degrees]), int(digits[degrees:degrees + 2]), int(digits[degrees + 2:] or 0)
        out.append(sign * (d + m / 60 + s / 3600))
    return tuple(out)


def sun(day, lat, lon):
    """(sunrise, sunset) of a date at a place, in seconds since the epoch (NOAA's equations, about a minute off);
    None when the sun does not rise or set that day."""
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                       - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    phi = math.radians(lat)
    cos_ha = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl)) - math.tan(phi) * math.tan(decl)
    if not -1 <= cos_ha <= 1:
        return None
    ha = math.degrees(math.acos(cos_ha))
    # Minutes after UTC midnight of the date; with the local date, a sunrise east of Greenwich is before that midnight.
    noon = datetime.datetime(day.year, day.month, day.day, tzinfo=datetime.timezone.utc).timestamp()
    middle = 720 - 4 * lon - eqtime
    rise, down = noon + (middle - 4 * ha) * 60, noon + (middle + 4 * ha) * 60
    # The local date's own: a place far from its zone's meridian could put them on the day before or after.
    local = datetime.datetime.combine(day, datetime.time()).astimezone().timestamp()
    while rise < local:
        rise, down = rise + 86400, down + 86400
    while rise >= local + 86400:
        rise, down = rise - 86400, down - 86400
    return rise, down


def at_hour(day, hour):
    h, m = (int(x) for x in hour.split(":"))
    return datetime.datetime(day.year, day.month, day.day, h, m).astimezone().timestamp()


def light_and_dark(day, picked, place):
    """(light from, dark from) on a local date, in seconds since the epoch."""
    times = sun(day, *place) if place and SUN in picked.values() else None
    light = times[0] if picked["light"] == SUN and times else at_hour(day, FALLBACK["light"] if picked["light"] == SUN
                                                                      else picked["light"])
    dark = times[1] if picked["dark"] == SUN and times else at_hour(day, FALLBACK["dark"] if picked["dark"] == SUN
                                                                   else picked["dark"])
    return light, dark


def now_and_next(picked, now=None, place=-1):
    """(the variant wanted now, the time of the next switch) for what is picked."""
    import time
    now = time.time() if now is None else now
    place = coordinates(zone_name() or "") if place == -1 else place
    day = datetime.datetime.fromtimestamp(now).date()
    light, dark = light_and_dark(day, picked, place)
    want = "light" if light <= now < dark else "dark"
    tomorrow = light_and_dark(day + datetime.timedelta(days=1), picked, place)[0]
    return want, min(t for t in (light, dark, tomorrow) if t > now)


def today(picked, now=None, place=-1):
    """("06:12", "17:41"): today's light and dark times, for CaramOS Looks to show."""
    import time
    now = time.time() if now is None else now
    place = coordinates(zone_name() or "") if place == -1 else place
    day = datetime.datetime.fromtimestamp(now).date()
    return tuple(datetime.datetime.fromtimestamp(t).strftime("%H:%M") for t in light_and_dark(day, picked, place))


# ----------------------------------------------------------------------------------------------- files and the timer
def write_next(conf, when):
    conf.mkdir(parents=True, exist_ok=True)
    tmp = conf / (NEXT + ".tmp")
    tmp.write_text(f"{int(when)}\n", encoding="utf-8")
    tmp.replace(conf / NEXT)


def units(script=None):
    """{file name: text} of the timer and its service."""
    script = script or SCRIPT
    return {f"{NAME}.service": "[Unit]\nDescription=CaramOS Looks: light or dark by the hour\n\n[Service]\nType=oneshot\n"
                               f"ExecStart=/bin/sh {script}\n",
            f"{NAME}.timer": "[Unit]\nDescription=CaramOS Looks: light or dark by the hour\n\n[Timer]\nOnCalendar=*:0/5\n"
                             "AccuracySec=1min\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n"}


def systemctl(*args):
    subprocess.run(["systemctl", "--user", *args], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def on(conf, picked, now=None):
    """Turn "Tự động" on (or change its hours): the settings, the next switch, the timer. -> the variant wanted now."""
    picked = clean(picked)
    want, when = now_and_next(picked, now)
    conf.mkdir(parents=True, exist_ok=True)
    (conf / SETTINGS).write_text(json.dumps(picked), encoding="utf-8")
    write_next(conf, when)
    UNITS.mkdir(parents=True, exist_ok=True)
    changed = False
    for name, text in units().items():
        path = UNITS / name
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            changed = True
    timer = f"{NAME}.timer"
    if changed or not (UNITS / "timers.target.wants" / timer).exists():
        systemctl("daemon-reload")
        systemctl("enable", "--now", timer)
    return want


def off(conf):
    """Turn "Tự động" off: no timer, no unit files, no state left. Nothing to do (no systemctl) when it was off."""
    there = [UNITS / n for n in units()] + [conf / SETTINGS, conf / NEXT]
    if not any(p.exists() for p in there):
        return
    if any((UNITS / n).exists() for n in units()):
        systemctl("disable", "--now", f"{NAME}.timer")
    for p in there:
        p.unlink(missing_ok=True)
    systemctl("daemon-reload")


def due(conf, now=None):
    """What auto-dark.sh tells: the time in auto-dark.next has come."""
    import time
    try:
        return (time.time() if now is None else now) >= int((conf / NEXT).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
