#!/usr/bin/env python3
"""Writes tests/fixtures/<name>.json from the pure functions of the Python Control Center.

The C unit tests read these files and must produce the same answers as the Python code (the reference). Run it again
after the Python code changes; the fixtures are committed.

    python3 tests/tools/make-fixtures.py --python-root ../caramos-ota/usr/share/caramos-ota/xfce/control-center all
    python3 tests/tools/make-fixtures.py --python-root ... NAME

Only functions that need no GTK are called: `gi` is blocked, so an import of it fails loudly instead of loading it.
"""

import argparse
import datetime
import gzip
import json
import sys
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

# name -> function() returning a JSON-able value. Later steps add one function per fixture here.
FIXTURES = {}


def fixture(name):
    def register(function):
        FIXTURES[name] = function
        return function
    return register


@fixture("lunar")
def lunar_fixture():
    """Every day 1900-01-01 .. 2100-12-31 goes to lunar.csv.gz (`yyyy-mm-dd,ld,lm,ly,leap`, about 73000 lines, too many
    for JSON); the rest (year names, texts of the first 400 days of 2026) is the returned lunar.json."""
    from caramos_xfce_cc import lunar

    lines = []
    day = datetime.date(1900, 1, 1)
    while day <= datetime.date(2100, 12, 31):
        found = lunar.of(day)
        lines.append(f"{day.isoformat()},{found.day},{found.month},{found.year},{int(found.leap)}")
        day += datetime.timedelta(days=1)
    path = FIXTURES_DIR / "lunar.csv.gz"
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    # mtime 0: the same bytes every run, so a re-run shows no diff.
    with open(path, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as out:
        out.write(("\n".join(lines) + "\n").encode())
    print(f"wrote {path}")
    texts = []
    day = datetime.date(2026, 1, 1)
    for _ in range(400):
        found = lunar.of(day)
        texts.append({
            "date": day.isoformat(),
            "lunar_text": {"vi": lunar.lunar_text(day, "vi_VN.UTF-8"), "en": lunar.lunar_text(day, "en_US.UTF-8")},
            "cell_text": lunar.cell_text(found),
            "marked": lunar.marked(found),
            "vietnamese_date": lunar.vietnamese_date(day),
            "vietnamese_day_and_month": lunar.vietnamese_day_and_month(day),
        })
        day += datetime.timedelta(days=1)
    return {
        "year_names": {str(year): lunar.year_name(year) for year in range(1900, 2101)},
        "texts": texts,
    }


@fixture("month")
def month_fixture():
    """days(y, m, first) of every month 2020-2030 for Sunday and Monday, and a few shifted() results."""
    from caramos_xfce_cc import month

    grids = []
    for year in range(2020, 2031):
        for number in range(1, 13):
            for first in (month.SUNDAY, month.MONDAY):
                grids.append({"year": year, "month": number, "first": first,
                              "days": [[d.year, d.month, d.day] for d in month.days(year, number, first)]})
    shifts = [{"year": y, "month": m, "by": by, "result": list(month.shifted(y, m, by))}
              for y, m in ((2026, 1), (2026, 12), (2027, 6)) for by in (-25, -13, -12, -1, 0, 1, 13, 24)]
    keywords = ["first_weekday=1\nweek-1stday=19971130\n", "first_weekday=2\nweek-1stday=19971130\n",
                "first_weekday=2\nweek-1stday=19971201\n", "first_weekday=7\nweek-1stday=19971201\n",
                "first_weekday=1\nweek-1stday=19971202\n", "first_weekday=0\nweek-1stday=19971130\n",
                "first_weekday=8\nweek-1stday=19971130\n", "first_weekday=x\nweek-1stday=19971130\n",
                "week-1stday=19971130\n", "first_weekday=1\n", ""]
    return {"grids": grids, "shifts": shifts,
            "week_start": [{"keywords": k, "result": month.week_start(k)} for k in keywords]}


class _StubMeta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Stub


class _Stub(metaclass=_StubMeta):
    """Stands for any GTK, GLib or GObject name the Python modules mention at import time (base classes, constants).
    The pure functions of the fixtures never use it."""

    def __init__(self, *args, **kwargs):
        pass


class _StubModule(type(sys)):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Stub


def import_with_gi_stub(*names):
    """Imports Python Control Center modules whose top level does `from gi.repository import ...` although the
    functions the fixtures call need no GTK. `gi` is a stub only while they load, then blocked again."""
    import importlib

    gi = _StubModule("gi")
    gi.require_version = lambda *args: None
    gi.repository = _StubModule("gi.repository")
    saved = {name: sys.modules.get(name) for name in ("gi", "gi.repository")}
    sys.modules["gi"], sys.modules["gi.repository"] = gi, gi.repository
    try:
        return [importlib.import_module(name) for name in names]
    finally:
        sys.modules["gi"], sys.modules["gi.repository"] = None, None
        for name, value in saved.items():
            if value is not None:
                sys.modules[name] = value


class _FakeNow:
    """The few methods of GLib.DateTime that clock.py uses, in the C locale."""

    def __init__(self, moment):
        self.moment = moment

    def format(self, pattern):
        return self.moment.strftime(pattern)

    def get_year(self):
        return self.moment.year

    def get_month(self):
        return self.moment.month

    def get_day_of_month(self):
        return self.moment.day


@fixture("text")
def text_fixture():
    """Outputs of the pure text and choice functions (volume icon, percent, network, battery, colours, taskbar plan,
    drive and DDC names, clock text...) over tables of inputs that cover every branch, in the C locale."""
    (widgets, audio, network, power, appearance, nightlight, event_sounds, taskbar, panelclock, drives, ddc,
     bluetooth, session, clock, indicator) = import_with_gi_stub(
        "caramos_xfce_cc.widgets", "caramos_xfce_cc.backends.audio", "caramos_xfce_cc.backends.network",
        "caramos_xfce_cc.backends.power", "caramos_xfce_cc.backends.appearance", "caramos_xfce_cc.backends.nightlight",
        "caramos_xfce_cc.backends.event_sounds", "caramos_xfce_cc.backends.taskbar",
        "caramos_xfce_cc.backends.panelclock", "caramos_xfce_cc.backends.drives", "caramos_xfce_cc.backends.ddc",
        "caramos_xfce_cc.backends.bluetooth", "caramos_xfce_cc.backends.session", "caramos_xfce_cc.clock",
        "caramos_xfce_cc.indicator")
    from caramos_xfce_cc.backends.network import NetworkState, WifiNetwork

    out = {}
    levels = [-0.5, 0, 0.01, 0.33, 0.339, 0.34, 0.5, 0.66, 0.669, 0.67, 1, 1.5]
    out["volume_icon"] = [{"volume": v, "muted": m, "microphone": mic, "result": audio.volume_icon(v, m, mic)}
                          for mic in (False, True) for m in (False, True) for v in levels]
    fractions = [-1, 0, 0.004, 0.005, 0.0051, 0.125, 0.455, 0.5, 0.505, 0.995, 1, 1.7]
    out["percent_text"] = [{"fraction": f, "result": widgets.percent_text(f)} for f in fractions]
    out["device_state_text"] = [{"state": s, "result": network.device_state_text(s)}
                                for s in [*range(0, 121), 125, 999]]
    out["connectivity_text"] = [{"connectivity": c, "result": network.connectivity_text(c)} for c in range(0, 7)]
    out["wifi_signal_icon"] = [{"strength": s, "secure": sec, "result": network.wifi_signal_icon(s, sec)}
                               for sec in (False, True) for s in (0, 24, 25, 34, 35, 49, 50, 54, 55, 74, 75, 100)]

    def wifi(ssid, active):
        return WifiNetwork(ssid=ssid, strength=50, secure=True, enterprise=False, active=active, saved=True)

    states = [
        ("offline", NetworkState()),
        ("wifi active", NetworkState(primary_type="wifi", connectivity=4,
                                     wifi_networks=[wifi("Home", False), wifi("Office", True)])),
        ("wifi none active", NetworkState(primary_type="wifi", connectivity=2, wifi_networks=[wifi("Home", False)])),
        ("wifi no networks", NetworkState(primary_type="wifi", connectivity=3)),
        ("ethernet", NetworkState(primary_type="ethernet", connectivity=4)),
        ("ethernet limited", NetworkState(primary_type="ethernet", connectivity=1)),
        ("bluetooth", NetworkState(primary_type="bluetooth", connectivity=4)),
        ("bluetooth unknown", NetworkState(primary_type="bluetooth", connectivity=0)),
    ]
    out["network_text"] = [{
        "name": name, "primary_type": s.primary_type, "connectivity": s.connectivity,
        "wifi": [{"ssid": n.ssid, "active": n.active} for n in s.wifi_networks],
        "result": indicator.network_text(s)} for name, s in states]

    lines = ["a\\:b:c\\\\d:", "", ":", "a:b:c", "a::b", "trailing\\", "\\:\\:", "x\\y:z", "11:Office:vpn",
             "22:Home\\: WireGuard:wireguard", "ünï:cödé"]
    out["split_nmcli"] = [{"line": line, "result": network.split_nmcli(line)} for line in lines]
    saved = "\n".join(["11:Office:vpn", "22:Home\\: WireGuard:wireguard", "33:Wired connection 1:802-3-ethernet",
                       ":No uuid:vpn", "44::VPN", "55:Upper:WireGuard", "66:short"])
    active = "\n".join(["22:Home\\: WireGuard:wireguard", "33:Wired connection 1:802-3-ethernet", "55:Upper:vpn",
                        "99:Gone:vpn", "77:short"])
    out["parse_vpn_profiles"] = [
        {"saved": s, "active": a, "result": [[p.uuid, p.name, p.kind, p.active]
                                             for p in network.parse_vpn_profiles(s, a)]}
        for s, a in ((saved, active), (saved, ""), ("", active), ("", ""), ("11:Office:vpn\n", "11:Office:vpn\n"))]

    out["profile_label"] = [{"profile": p, "result": power.profile_label(p)}
                            for p in ("performance", "balanced", "power-saver", "turbo", "")]
    out["estimate_text"] = [{"seconds": s, "result": power.estimate_text(s)}
                            for s in (-5, 0, 1, 59, 60, 89, 90, 150, 3569, 3570, 3599, 3600, 3660, 7260, 86400)]
    out["battery_text"] = [{"percentage": p, "seconds": s, "result": power.battery_text(power.Battery(
        present=True, percentage=p, seconds=s))}
        for p in (0, 0.5, 1.5, 49.5, 50.5, 87.3, 100) for s in (0, 59, 150, 3600, 7260)]

    pairs = [("#000000", "#ffffff"), ("#ffffff", "#000000"), ("#f59f22", "#3584e4"), ("#123456", "#fedcba"),
             ("#ff0000", "#00ff00")]
    out["mix"] = [{"color": a, "other": b, "amount": t, "result": appearance.mix(a, b, t)}
                  for a, b in pairs for t in (0, 0.1, 0.25, 0.5, 0.75, 0.9, 1)]
    themes = ["Cinnamon-Delight", "cinnamon-delight-dark", "CINNAMON-DELIGHT-DARKER", "Mint-Y", "Mint-Y-Dark",
              "Mint-Y-Dark-Aqua", "Mint-X", "Mint-L-Dark", "mint-y-darker", "Adwaita", "Adwaita-dark", "MacTahoe-Dark",
              "Fluent-Red", "Fluent-pink-Dark", "Ambiance", "Yaru-purple", "Yaru-Magenta", "Orange", "grey-theme",
              "Gray", "sand", "brown", "yellow", "Teal", "mint-y-green", "mint-q", ""]
    out["trough_for_theme"] = [{"theme": t, "result": appearance.trough_for_theme(t)} for t in themes]
    out["accent_for_theme"] = [{"theme": t, "result": appearance.accent_for_theme(t)} for t in themes]
    out["white_point"] = [{"kelvin": k, "result": list(nightlight.white_point(k))}
                          for k in (1000, 1500, 1900, 2000, 2700, 3000, 4000, 4500, 5000, 6000, 6500, 6600, 6700, 8000,
                                    10000, 40000)]

    out["modules_for"] = [{"modules": m, "sounds": s, "result": event_sounds.modules_for(m, s)}
                          for m in ("", "a", "a:b", "canberra-gtk-module", "a:canberra-gtk-module:b", ":a::b:", "::",
                                    "canberra-gtk-module:canberra-gtk-module")
                          for s in (False, True)]

    names = {1: "whiskermenu", 2: "docklike", 3: "systray", 4: "clock", 7: "caramos-control-center"}
    layouts = [
        ("caramos centre", [1, 2, 3], {1: [1], 2: [2]}),
        ("caramos left", [1, 3], {1: [1, 2], 2: [2]}),
        ("left, panel-2 settings gone", [1, 3], {1: [1, 2], 2: []}),
        ("left, panel-2 absent", [1, 3], {1: [1, 2]}),
        ("no menu in panel-1", [1, 2, 3], {1: [4], 2: [2]}),
        ("no dock", [1, 2, 3], {1: [1], 2: [3]}),
        ("dock twice", [1, 2, 3], {1: [1, 2], 2: [2]}),
        ("no panel-1", [2, 3], {1: [1], 2: [2]}),
        ("clock in the right island", [1, 2, 3], {1: [1], 2: [2], 3: [3, 4, 7]}),
        ("clock in a panel not in use", [1, 3], {1: [1, 2], 2: [2, 4], 3: [3]}),
        ("clock left of dock", [1, 3], {1: [4, 1, 2], 3: [3]}),
        ("empty", [], {}),
        ("centre, panels out of order", [3, 1, 2], {1: [1], 2: [2]}),
        ("centre, menu panel has more", [1, 2, 3], {1: [7, 1], 2: [7, 2]}),
        ("left, menu panel has more", [1, 3], {1: [7, 1, 7, 2]}),
    ]

    def layout_row(title, panels, ids):
        plugins = {p for found in ids.values() for p in found}
        return {"name": title, "panels": panels, "plugin_ids": {str(k): v for k, v in ids.items()},
                "names": {str(p): names[p] for p in sorted(plugins) if p in names}}

    rows = []
    for title, panels, ids in layouts:
        row = layout_row(title, panels, ids)
        row["alignment"] = taskbar.alignment(panels, ids, names)
        row["xfce_clock_shown"] = panelclock.xfce_clock_shown(panels, ids, names)
        row["plans"] = {}
        for wanted in ("left", "center", "right", ""):
            plan = taskbar.plan(panels, ids, names, wanted)
            row["plans"][wanted] = None if plan is None else [[prop, ints] for prop, ints in plan.items()]
        rows.append(row)
    out["panel_layouts"] = rows

    out["drive_name"] = [{"label": label, "volumes": volumes, "result": drives.drive_name(label, volumes)}
                         for label, volumes in (("Kingston DataTraveler 3.0", ["KINGSTON"]),
                                                ("SanDisk Cruzer", ["16 GB Volume"]),
                                                ("WD Elements", ["Data", "Backup"]), ("", []), ("", ["A", "B"]),
                                                ("Drive", []), ("Drive", ["", ""]), ("Drive", ["", "X"]),
                                                ("", [""]), ("Ổ đĩa", ["Dữ liệu"]))]

    listings = [
        json.dumps([{"bus": 4, "name": "DELL U2419H", "brightness": 35, "max": 70},
                    {"bus": True, "name": "", "brightness": 1, "max": 2},
                    {"bus": 5, "brightness": 3, "max": 2}]),
        json.dumps([{"bus": 4, "name": "DELL U2419H", "brightness": 60, "max": 100},
                    {"bus": 7, "name": "GSM", "brightness": 0, "max": 100},
                    {"bus": 8, "name": 5, "brightness": 100, "max": 100}]),
        json.dumps([{"bus": 4, "name": "x", "brightness": 35, "max": 70}, {"bus": 5, "name": "bad", "brightness": 90,
                                                                           "max": 70},
                    {"bus": "6", "name": "bad", "brightness": 1, "max": 2}, {"bus": -1, "name": "n", "brightness": 1,
                                                                             "max": 2},
                    {"bus": 2, "name": "z", "brightness": 1, "max": 0}, {"bus": 3, "name": "f", "brightness": 1.5,
                                                                        "max": 2},
                    {"bus": 9, "name": "Ünï", "brightness": 1, "max": 3}, "text", 5, None, [1]]),
        "not json", "{}", "[]", "", "null", "[1, 2]", json.dumps([{"bus": 1, "name": "a", "brightness": -1, "max": 5}]),
    ]
    out["ddc_displays"] = [{"output": text, "result": ddc.displays(text)} for text in listings]

    devices = [
        ("/org/bluez/hci0/dev_A", "keyboard", True, True, 80), ("/org/bluez/hci0/dev_B", "Mouse", False, True, None),
        ("/org/bluez/hci0/dev_C", "headset", True, True, None), ("/org/bluez/hci0/dev_D", "Speaker", False, False, 5),
        ("/org/bluez/hci0/dev_E", "alpha", False, False, None), ("/org/bluez/hci0/dev_F", "Zeta", False, True, 100),
        ("/org/bluez/hci0/dev_G", "ÉCOUTEUR", True, False, None), ("/org/bluez/hci0/dev_H", "écouteur", False, True,
                                                                     None),
        ("/org/bluez/hci0/dev_I", "same", False, True, None), ("/org/bluez/hci0/dev_J", "SAME", False, True, None),
    ]
    subsets = [[], devices[:1], devices[3:5], devices[:5], devices[:6], devices, devices[::-1],
               [devices[8], devices[9], devices[1]]]
    out["bluetooth_visible"] = [{
        "discovering": d,
        "devices": [{"path": p, "name": n, "connected": c, "paired": pr, "battery": b} for p, n, c, pr, b in subset],
        "result": [x.path for x in bluetooth.visible_devices(
            [bluetooth.BluetoothDevice(path=p, name=n, connected=c, paired=pr, battery=b)
             for p, n, c, pr, b in subset], d)]}
        for subset in subsets for d in (False, True)]

    out["logind_can"] = [{"answer": a, "result": session.logind_can(a)}
                         for a in ("yes", "challenge", "no", "na", "", "Yes", "yes ")]

    instants = [(2026, 12, 10, 17, 33, 0), (2026, 12, 1, 0, 0, 0), (2027, 1, 1, 9, 5, 7), (2026, 2, 28, 23, 59, 59),
                (2024, 2, 29, 12, 0, 0), (2026, 11, 20, 8, 7, 6), (2026, 7, 4, 13, 14, 15), (2030, 10, 9, 10, 11, 12)]
    out["clock"] = [{"instant": list(i), "language": language,
                     "time_label": clock.time_label(_FakeNow(datetime.datetime(*i)), language),
                     "long_date": clock.long_date(_FakeNow(datetime.datetime(*i)), language)}
                    for i in instants for language in ("en_US.UTF-8", "vi_VN.UTF-8", "vi", "C", "")]
    return out


@fixture("copied_files")
def copied_files_fixture():
    """fixed_list, copied_files and paths of backends/copied_files.py over xfdesktop-style and other lists. Data is
    given as hex so CR, LF and invalid bytes survive JSON. paths() needs GIO, so it runs with the real gi (file://
    URIs only: other schemes depend on which GVfs is installed)."""
    (module,) = import_with_gi_stub("caramos_xfce_cc.backends.copied_files")
    saved = {name: sys.modules.get(name) for name in ("gi", "gi.repository")}
    for name in saved:
        sys.modules.pop(name, None)
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio

    module.Gio = Gio
    datas = [
        b"copy\nfile:///home/an/Desktop/Test.docx\r\n",
        b"cut\nfile:///home/an/Desktop/B%C3%A1o%20c%C3%A1o%20%232.txt\r\nfile:///home/an/Desktop/Test.docx\r\n",
        b"copy\r\nfile:///a\r\nfile:///b c\r\n",
        b"copy\nfile:///a\r\n\r\nfile:///b\r\n\r\n",
        b"copy\nfile:///home/an/Test.docx",
        b"copy\nfile:///home/an/Test.docx\n",
        b"file:///home/an/Test.docx\r\n",
        b"copy\r\n", b"cut\r", b"\r\n", b"\r", b"copy\n\r\n",
        b"paste\nfile:///a\r\n", b"COPY\nfile:///a\r\n", b" copy\nfile:///a\r\n",
        b"copy\nfile:///a\rfile:///b\r\n", b"\r\r\ncopy\nfile:///a\r\n",
        b"copy\nfile:///\xc3\xa1\r\n", b"\xff\xfe\r\n", b"copy\nfile:///\xff\r\n", b"",
    ]
    rows = []
    for data in datas:
        found = module.fixed_list(data)
        rows.append({"data_hex": data.hex(), "result": None if found is None else {
            "action": found[0], "uris": found[1], "bytes_hex": module.copied_files(*found).hex()}})
    # None as data is the C NULL pointer case; the C test covers it separately.
    path_lists = [
        [], ["file:///home/an/Desktop/Test.docx"],
        ["file:///home/an/Desktop/B%C3%A1o%20c%C3%A1o%20%232.txt", "file:///home/an/Desktop/Test.docx"],
        ["file:///tmp/a%20b", "file:///tmp/%E2%82%AC"],
    ]
    paths = [{"uris": u, "result": module.paths(u)} for u in path_lists]
    for name, value in saved.items():  # block gi again for the other fixtures
        sys.modules[name] = value
    return {"lists": rows, "paths": paths}


def setup_imports(python_root):
    sys.modules["gi"] = None  # `import gi` raises ImportError: no GTK in the fixtures
    sys.path.insert(0, str(Path(python_root).resolve()))


def write(name, data):
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIXTURES_DIR / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python-root", required=True, help="the control-center folder that holds caramos_xfce_cc")
    parser.add_argument("name", nargs="?", default="all", help="a fixture name, or `all` (the default)")
    args = parser.parse_args(argv)
    setup_imports(args.python_root)
    if args.name == "all":
        names = sorted(FIXTURES)
    elif args.name in FIXTURES:
        names = [args.name]
    else:
        parser.error(f"unknown fixture {args.name!r}; known: {', '.join(sorted(FIXTURES)) or 'none yet'}")
    for name in names:
        write(name, FIXTURES[name]())
    if not names:
        print("no fixtures defined yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
