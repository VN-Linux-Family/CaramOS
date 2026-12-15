#!/usr/bin/python3
"""Hiệu ứng chuyển động (design 7.21): how much the desktop of this account animates, from the machine.

Three levels. Đầy đủ is the desktop as it comes. Nhẹ drops the window effects of Cinnamon (open, close, minimise,
resize) and its start-of-session animation; on Xfce, autohidden panels show at once and notifications go without
fading. Tắt turns off every animation of Cinnamon (its own switch, as in its software-rendering mode) and of GTK
programs. Tự động, the default, picks the level from the machine: Tắt when no graphics card runs a real driver (the
desktop is drawn by the CPU), Nhẹ with 2 CPU threads or fewer or 4 GiB of memory or less, Đầy đủ otherwise.

A level the user picks in CaramOS Looks wins, and so does a key the user changed: Tự động leaves alone every key that is
no longer the value it set, or that the user had changed before. ~/.config/caramos/look/motion.json keeps the choice,
the level and the keys set with their values. The level belongs to the machine, not to the look: it is not in
look.json, and a .caramos-look file does not carry it.

Usage:
  motion.py login MARK          at login, when the machine's mark (graphics drivers, CPU threads, memory) is not the
                                one in ~/.config/caramos/look/motion-machine (CaramOS's caramos-look-login): Tự động
                                again, and, on Cinnamon, one notice to an account older than this when the level drops
  motion.py set auto|full|light|off   the user's choice (CaramOS Looks): every key as that level has it, now
  motion.py show                the choice, the level Tự động picks and why, as JSON
"""
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the login script runs it with python3 -I: its folder is not on the path
from words import tr  # noqa: E402
HOME = pathlib.Path.home()
CONF = HOME / ".config/caramos/look"
STATE = CONF / "motion.json"
MACHINE_MARK = CONF / "motion-machine"
FIRST_RUN = CONF / "first-run"  # engine.FIRST_RUN: a new account (CaramOS puts it in /etc/skel)
SYSTEM_LOOK = pathlib.Path("/etc/caramos/look/system.json")  # engine.SYSTEM_LOOK: Máy này (design 7.18)
LAB_STATE = pathlib.Path("/var/lib/caramos-ota/lab/state.json")  # CaramOS's Phòng máy (Veyon or Epoptes)
DRIVER_CHECK = pathlib.Path("/usr/bin/caramos-driver-check")

# What "a weak machine" means everywhere in CaramOS: caramos_ota/gtk_renderer.py has the same drivers and memory, and
# CaramOS's tests keep them equal. The kernel drivers of graphics cards that do OpenGL in hardware (the PCI driver
# of an NVIDIA card is "nvidia"); a virtual machine's card is none of them.
GPU_DRIVERS = frozenset({"i915", "xe", "amdgpu", "radeon", "nouveau", "nvidia"})
LOW_MEMORY_KIB = 4 * 1024 * 1024
FEW_THREADS = 2
DRM = pathlib.Path("/sys/class/drm")
MEMINFO = pathlib.Path("/proc/meminfo")

LEVELS = ("full", "light", "off")
CHOICES = ("auto", *LEVELS)
NAMES = {"auto": tr("Tự động"), "full": tr("Đầy đủ"), "light": tr("Nhẹ"), "off": tr("Tắt")}

# Each key: its default (what Đầy đủ has) and its value at the levels that change it. A key is "gsettings SCHEMA KEY"
# or "xfconf CHANNEL PROPERTY TYPE"; values are as `gsettings get` and `xfconf-query` print them.
CINNAMON = {
    "gsettings org.cinnamon desktop-effects": ("true", {"light": "false"}),
    # The start-of-session animation asks for animationRequired, so Cinnamon's own switch does not stop it.
    "gsettings org.cinnamon startup-animation": ("true", {"light": "false", "off": "false"}),
    # Cinnamon's own switch: every animation of the shell at 0 ms, window effects included.
    "gsettings org.cinnamon desktop-effects-workspace": ("true", {"off": "false"}),
    "gsettings org.cinnamon.desktop.interface enable-animations": ("true", {"off": "false"}),
}
XFCE = {
    "xfconf xfce4-notifyd /do-fadeout bool": ("true", {"light": "false", "off": "false"}),
    "xfconf xsettings /Gtk/EnableAnimations bool": ("true", {"off": "false"}),
}
XFCE_PANEL = "xfconf xfce4-panel /panels/panel-{}/popdown-speed uint"  # every panel of the account (a guint)
XFCE_PANEL_VALUES = ("25", {"light": "0", "off": "0"})


# How long a notice waits for a button. notify-send with --action waits until the notice is closed, and GNOME, or
# Cinnamon's tray, keeps a notice that nobody clicks for good: so after this the notice process ends, buttons and all.
NOTICE_WAIT = 600


def run(argv, timeout=None):
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def desktop():
    names = os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")
    if "X-Cinnamon" in names:
        return "cinnamon"
    if "XFCE" in names:
        return "xfce"
    return None


def keys(where):
    """The keys of the desktop `where` -> {key: (default, {level: value})}."""
    if where == "cinnamon":
        return dict(CINNAMON)
    if where != "xfce":
        return {}
    out = dict(XFCE)
    r = run(["xfconf-query", "-c", "xfce4-panel", "-p", "/panels"])  # "Value is an array with 2 items:", 1, 2
    for line in r.stdout.splitlines() if r.returncode == 0 else []:
        if line.strip().isdigit():
            out[XFCE_PANEL.format(int(line))] = XFCE_PANEL_VALUES
    return out


def read(key):
    tool, *where = key.split(" ")
    if tool == "gsettings":
        r = run(["gsettings", "get", where[0], where[1]])
    else:
        r = run(["xfconf-query", "-c", where[0], "-p", where[1]])
    return r.stdout.strip() if r.returncode == 0 else None


def write(key, value):
    tool, *where = key.split(" ")
    if tool == "gsettings":
        run(["gsettings", "set", where[0], where[1], value])
    else:
        run(["xfconf-query", "-c", where[0], "-p", where[1], "-n", "-t", where[2], "-s", value])


def reset(key):
    tool, *where = key.split(" ")
    if tool == "gsettings":
        run(["gsettings", "reset", where[0], where[1]])
    else:
        run(["xfconf-query", "-c", where[0], "-p", where[1], "-r"])


def machine(drm=DRM, meminfo=MEMINFO):
    """The graphics cards' drivers (card0, card1…; card0-HDMI-A-1 and the like are their outputs), the memory in KiB
    (None if unknown) and the CPU threads."""
    drivers = set()
    for card in drm.glob("card*"):
        if not card.name[4:].isdigit():
            continue
        try:
            drivers.add((card / "device" / "driver").resolve(strict=True).name)
        except OSError:
            continue
    memory = None
    try:
        for line in meminfo.read_text(encoding="ascii").splitlines():
            if line.startswith("MemTotal:"):
                memory = int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return {"drivers": sorted(drivers), "memory": memory, "threads": os.cpu_count() or 1}


def auto_level(m):
    """-> (level, why): why is "driver", "threads", "memory", or None for Đầy đủ."""
    if not set(m["drivers"]) & GPU_DRIVERS:
        return "off", "driver"
    if m["threads"] <= FEW_THREADS:
        return "light", "threads"
    if m["memory"] is not None and m["memory"] <= LOW_MEMORY_KIB:
        return "light", "memory"
    return "full", None


def why(level, reason, m):
    """The line under Tự động in CaramOS Looks (also when another level is picked)."""
    if reason == "driver":
        return tr("Máy này hợp với mức {level}, vì chưa chạy driver card đồ hoạ").format(level=NAMES[level])
    if reason == "threads":
        if m['threads'] == 1:  # English: one thread, 2 threads
            return tr("Máy này hợp với mức {level}, vì CPU chỉ có một luồng").format(level=NAMES[level])
        return tr("Máy này hợp với mức {level}, vì CPU chỉ có {n} luồng").format(level=NAMES[level], n=m['threads'])
    if reason == "memory":
        return tr("Máy này hợp với mức {level}, vì máy có {n} GB RAM").format(
            level=NAMES[level], n=max(1, round(m['memory'] / 1024 ** 2)))
    return tr("Máy này đủ khoẻ để chạy mọi hiệu ứng")


def load():
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def save(state):
    CONF.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def apply(level, force, where):
    """The keys as `level` has them -> the keys set, with their values. Without force (Tự động) a key the user owns
    stays: one that is no longer the value set here, or one changed from its default before it was ever set here.
    With force (the user's choice) every key is set, or reset to its default."""
    before = load().get("keys")
    before = before if isinstance(before, dict) else {}
    out = {}
    for key, (default, values) in keys(where).items():
        live = read(key)
        if live is None and key.startswith("gsettings "):
            continue  # no such key on this machine
        live = default if live is None else live  # an Xfce property never set
        want = values.get(level, default)
        theirs = before[key] != live if key in before else live != default
        if theirs and not force:
            continue
        if want == default:
            if live != default:
                reset(key)
        else:
            if live != want:
                write(key, want)
            out[key] = want
    return out


def bars_written(panels):
    """Xfce, as a look writes its bars (xfce.write_panels): {panel number: popdown speed} as the level has them, and
    motion.json keeps the keys of these panels in place of the old ones. A look starts its panels afresh, which took
    away the speed Nhẹ and Tắt had set: autohidden bars slid in again."""
    state = load()
    if state.get("level") not in LEVELS:
        return {}
    default, values = XFCE_PANEL_VALUES
    want = values.get(state["level"], default)
    speeds = {} if want == default else {n: want for n in panels}
    old = state.get("keys") if isinstance(state.get("keys"), dict) else {}
    keys = {k: v for k, v in old.items() if not k.startswith("xfconf xfce4-panel /panels/")}
    keys.update({XFCE_PANEL.format(n): v for n, v in speeds.items()})
    if keys != old:
        save({**state, "keys": keys})
    return speeds


def choose(choice, where=None):
    """The user's choice: Tự động (the level the machine gets now), or a level."""
    where = where or desktop()
    level = auto_level(machine())[0] if choice == "auto" else choice
    save({"choice": choice, "level": level, "keys": apply(level, True, where)})


def lab():
    """Máy này has a look for every account, or the computer is in CaramOS's Phòng máy."""
    if SYSTEM_LOOK.exists():
        return True
    try:
        return json.loads(LAB_STATE.read_text(encoding="utf-8")).get("role") in ("teacher", "student")
    except (OSError, ValueError, AttributeError):
        return False


def login(mark, where=None):
    """At login when the machine changed (or the first time): Tự động picks the level again. The first time, for an
    account older than this feature on Cinnamon, a level below Đầy đủ comes with one notice, except in a lab."""
    where = where or desktop()
    state = load()
    if state.get("choice") not in LEVELS:  # Tự động (also for a state file that makes no sense)
        level = auto_level(machine())[0]
        save({"choice": "auto", "level": level, "keys": apply(level, False, where)})
        if not state and level != "full" and where == "cinnamon" and not FIRST_RUN.exists() and not lab():
            ask(level)
    CONF.mkdir(parents=True, exist_ok=True)
    MACHINE_MARK.write_text(mark, encoding="utf-8")


def ask(level):
    """The notice, in its own process: the login step does not wait for the answer."""
    subprocess.Popen([sys.executable, "-I", str(HERE / "motion.py"), "notice", level], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def notice(level):
    if level == "light":
        body = tr("Máy này hơi yếu nên CaramOS đã bỏ bớt hiệu ứng khi mở, đóng và thu nhỏ cửa sổ, cho máy chạy "
                  "nhanh hơn.")
        other = "keep=" + tr("Để vậy")
    else:
        body = tr("Máy này chưa chạy driver card đồ hoạ nên CaramOS đã tắt hiệu ứng chuyển động cho đỡ giật.")
        other = "driver=" + tr("Kiểm tra driver") if DRIVER_CHECK.exists() else "keep=" + tr("Để vậy")
    try:
        r = run(["notify-send", "--app-name=" + tr("CaramOS Looks"), "--icon=preferences-desktop-theme",
                 "--action=full=" + tr("Bật lại hiệu ứng"), f"--action={other}", tr("Hiệu ứng chuyển động"), body],
                timeout=NOTICE_WAIT)
    except (OSError, subprocess.TimeoutExpired):  # no notify-send, or nobody answered: the level stays
        return
    answer = r.stdout.strip()
    if answer == "full":
        choose("full")
    elif answer == "driver":
        subprocess.Popen([str(DRIVER_CHECK)], start_new_session=True, stdin=subprocess.DEVNULL)


def main(argv):
    if argv[:1] == ["login"] and len(argv) == 2:
        login(argv[1])
    elif argv[:1] == ["set"] and len(argv) == 2 and argv[1] in CHOICES:
        choose(argv[1])
    elif argv[:1] == ["notice"] and argv[1:] in (["light"], ["off"]):
        notice(argv[1])
    elif argv == ["show"]:
        m = machine()
        level, reason = auto_level(m)
        print(json.dumps({"choice": load().get("choice", "auto"), "auto": level, "why": why(level, reason, m),
                          "machine": m}, ensure_ascii=False))
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
