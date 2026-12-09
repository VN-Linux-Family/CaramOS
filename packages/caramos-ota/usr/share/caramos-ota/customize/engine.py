#!/usr/bin/python3
"""CaramOS look engine: builds the desktop from modules.

A module is a folder modules/<slot>/<id>/ with a module.json (name, options, layout, hooks) and, if it draws
anything, a style.css template. One module fills each slot (taskbar, topbar, start-button, start-menu,
control-center, today, clock, windows, files, theme, wallpaper). A preset (presets/<id>.json) picks a module for
every slot and sets option values; the user may then change any module or option.

Usage:
  engine.py list                         modules and presets as JSON (for the Customize window)
  engine.py preset ID [--use SLOT=ID]... [--set SLOT.KEY=VALUE]... [--dry]
  engine.py active [--dry]               apply ~/.config/caramos/look/active.json
  engine.py apply                        apply the look given as JSON on stdin (as in active.json)
  engine.py undo [--pending] [--quiet]   back to the look before (Hoàn tác); --pending: only when a big change still
                                         waits for "Giữ" (after the window or the session closed first), with a
                                         notification unless --quiet
  engine.py variant light|dark           the look in use in light or dark (Control Center's dark mode); exit 5 when
                                         CaramOS's own look is in use
  engine.py set SLOT.KEY=VALUE           one option of the look in use (Control Center's taskbar Centre/Left); exit 5
                                         for CaramOS's own look, 6 when the part in use has no such option or value
  engine.py refresh                      make the applet copies and stylesheets again after an update (no setting
                                         changes; CaramOS runs it at login, before Cinnamon starts)
  engine.py css ID                       print the stylesheet a preset makes
  engine.py export FILE                  save the look in use as a .caramos-look file

Templates: @NAME@ is an option (lower case), a theme colour (TEXT, HOVER, ...), a module colour from "vars", or
ASSETS / THEMEDIR / VARIANT. @{ expr }@ is a small expression (numbers, strings, + - * / // %, comparisons,
and/or/not, x if c else y, rgba(hex, alpha), min, max, round, int). Lines /*@if expr@*/, /*@else@*/, /*@end@*/
keep or drop the lines between them.
"""
import ast
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
MODULES = HERE / "modules"
PRESETS = HERE / "presets"
HOME = pathlib.Path.home()
CONF = HOME / ".config/caramos/look"
ACTIVE = CONF / "active.json"
DOWNLOAD_FAILED = 3  # exit code: a set the look needs could not be downloaded; stderr says why, in Vietnamese
NOTHING_TO_UNDO = 4  # exit code of undo
NOT_A_LOOK = 5  # exit code of variant and set: CaramOS's own look is in use
NO_SUCH_OPTION = 6  # exit code of set: the part in use has no such option, or not that value
HISTORY = CONF / "history"  # the looks in use before the last ones (newest last), for Hoàn tác
HISTORY_KEEP = 10
# A big change waiting for "Giữ": {"engine": this file, "since": time}. Tùy biến writes it when it asks, and takes it
# away on Giữ or Quay lại. Left behind (the window or the session closed first), it makes the next opening of
# Tùy biến, or the extension at the next login, go back (undo --pending).
PENDING = CONF / "pending"
PENDING_WAIT = 20  # seconds: the 15 s question, and a little more, before anything else goes back for it
LOCK = CONF / "lock"
# A new account's first login: "Bạn quen dùng máy nào?" (firstrun.py). CaramOS puts it in /etc/skel.
FIRST_RUN = CONF / "first-run"
SYSTEM_LOOK = pathlib.Path("/etc/caramos/look/system.json")  # a look for every account (design 7.18)
STYLES = pathlib.Path("/usr/share/cinnamon/styles.d")  # Cinnamon's styles; CaramOS's own look is "CaramOS"
# The look of a desktop no look has touched yet: the user's own settings, kept in orig.json (apply.caramos()).
OWN = {"schema": 1, "preset": "caramos", "restore": True, "variant": "light", "modules": {}}
LOOK_KEYS = ("preset", "restore", "variant", "modules", "pins")
CSS_OUT = CONF / "cinnamon.css"
BUILD = CONF / "build"
EXT_UUID = "caramos-look@caramos"
EXT_SRC = HERE / "extension" / EXT_UUID
EXT_DST = HOME / ".local/share/cinnamon/extensions" / EXT_UUID
EXT_SYS = pathlib.Path("/usr/share/cinnamon/extensions") / EXT_UUID  # where caramos-ota installs it, for everyone
SLOTS = ["windows", "icons", "cursor", "wallpaper", "taskbar", "topbar", "start-button", "start-menu",
         "control-center", "today", "clock", "files"]

# Panel items and the applet (uuid, instance) behind each. Layouts in module.json name items, never applets.
ITEMS = {
    "start": ("Cinnamenu@json", 0),
    "tasks": ("grouped-window-list@cinnamon.org", 1),
    "tray": ("systray@cinnamon.org", 2),
    "notifications": ("notifications@cinnamon.org", 5),
    "clock": ("calendar@cinnamon.org", 7),
    "help": ("caramos-help@caramos", 8),
    "show-desktop": ("cornerbar@cinnamon.org", 9),
    "printers": ("caramos-printers@caramos", 10),
    "control-center": ("caramos-control-center@caramos", 24),  # CaramOS has it as 0, the Start menu's id
    "appname": ("caramos-appname@caramos", 20),
    "separator": ("separator@cinnamon.org", 21),
    "launchers": ("panel-launchers@cinnamon.org", 22),
    "today": ("caramos-today@caramos", 23),
}
SHADOWS = {"soft": ([30, -1, 0, 12, 110], [20, -1, 0, 8, 60]), "medium": ([24, -1, 0, 8, 90], [16, -1, 0, 4, 50])}
DESKTOP_LABELS = {
    "light": ".nemo-desktop.nemo-canvas-item {\n  color: #1d1d1f;\n  text-shadow: 0 1px 1px rgba(255, 255, 255, 0.45);\n}\n",
    "dark": ".nemo-desktop.nemo-canvas-item {\n  color: #ffffff;\n  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.7);\n}\n",
}
# Mean relative luminance of the wallpaper's left third, where the desktop's icons sit: below it the labels are white.
# Light wallpapers measure 0.5-0.8 there and dark ones 0.01-0.11.
LABELS_DARK_BELOW = 0.25


def wallpaper_tone(path):
    """'dark' or 'light' for the desktop labels on this picture, or None when it cannot be read (the variant decides)."""
    import apply
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 96, 54, False)
    except (ImportError, ValueError, GLib.Error):
        return None
    px, stride, n = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
    lums = [apply.luminance(px[y * stride + x * n:y * stride + x * n + 3]) for y in range(pb.get_height()) for x in range(32)]
    return "dark" if sum(lums) / len(lums) < LABELS_DARK_BELOW else "light"


def wallpaper_path(sel, orig):
    """The picture the look puts on the desktop: one of the looks' wallpapers, or the user's own."""
    import apply
    wp = sel["wallpaper"]["file"]
    if wp != "caramos":
        return apply.WALLPAPERS / apply.WALLS / wp
    uri = orig["gs"]["org.cinnamon.desktop.background picture-uri"].strip("'")
    return pathlib.Path(uri[len("file://"):]) if uri.startswith("file://") else None


# ---------------------------------------------------------------- modules and presets

def load_modules():
    mods = {}
    for f in sorted(MODULES.glob("*/*/module.json")):
        m = json.loads(f.read_text(encoding="utf-8"))
        m["dir"] = f.parent
        mods.setdefault(m["slot"], {})[m["id"]] = m
    return mods


def load_preset(pid):
    return json.loads((PRESETS / f"{pid}.json").read_text(encoding="utf-8"))


def by_variant(value, variant):
    return value[variant] if isinstance(value, dict) and set(value) == {"light", "dark"} else value


def clean(o, value, variant):
    """The option's value, or its default when the value is missing or out of place."""
    default = by_variant(o["default"], variant)
    if value is None:
        return default
    t = o["type"]
    try:
        if t == "int":
            v = int(value)
            v = max(o.get("min", v), min(o.get("max", v), v))
            return v
        if t == "switch":
            return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
        if t == "choice":
            return value if value in [c["value"] for c in o["choices"]] else default
        if t == "color":
            return value if re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)) else default
        if t == "file":
            return str(value) if "/" not in str(value) else default
        if t == "image":
            return value if value in [c["value"] for c in o["choices"]] else default
    except (TypeError, ValueError):
        pass
    return default


def resolve(mods, chosen, variant):
    """chosen: {slot: {"use": id, key: value}} -> the same with every slot filled and every option cleaned."""
    out = {}
    for slot in SLOTS:
        want = dict(chosen.get(slot, {}))
        mid = want.pop("use", None)
        if mid not in mods.get(slot, {}):
            mid = next(iter(mods[slot]))
        m = mods[slot][mid]
        out[slot] = {"use": mid, **{o["key"]: clean(o, want.get(o["key"]), variant) for o in m.get("options", [])}}
    return out


# ---------------------------------------------------------------- templates

class Expr:
    FUNCS = {"min": min, "max": max, "round": round, "int": int}

    def __init__(self, env):
        self.env = env

    @staticmethod
    def rgba(hexcolor, alpha):
        h = hexcolor.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return f"rgba({r}, {g}, {b}, {round(float(alpha), 3):g})"

    def eval(self, text):
        return self._ev(ast.parse(text.strip(), mode="eval").body)

    def _ev(self, n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str, bool)):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in self.env:
                return self.env[n.id]
            raise NameError(n.id)
        if isinstance(n, ast.BinOp):
            a, b = self._ev(n.left), self._ev(n.right)
            ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
                   ast.FloorDiv: lambda: a // b, ast.Mod: lambda: a % b}
            return ops[type(n.op)]()
        if isinstance(n, ast.UnaryOp):
            v = self._ev(n.operand)
            return {ast.USub: lambda: -v, ast.Not: lambda: not v, ast.UAdd: lambda: v}[type(n.op)]()
        if isinstance(n, ast.BoolOp):
            vals = [self._ev(v) for v in n.values]
            return all(vals) if isinstance(n.op, ast.And) else any(vals)
        if isinstance(n, ast.Compare):
            left = self._ev(n.left)
            for op, right in zip(n.ops, n.comparators):
                r = self._ev(right)
                ok = {ast.Eq: left == r, ast.NotEq: left != r, ast.Lt: left < r, ast.LtE: left <= r,
                      ast.Gt: left > r, ast.GtE: left >= r}[type(op)]
                if not ok:
                    return False
                left = r
            return True
        if isinstance(n, ast.IfExp):
            return self._ev(n.body) if self._ev(n.test) else self._ev(n.orelse)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            args = [self._ev(a) for a in n.args]
            if n.func.id == "rgba":
                return self.rgba(*args)
            if n.func.id in self.FUNCS:
                return self.FUNCS[n.func.id](*args)
        raise ValueError(f"not allowed in a template: {ast.dump(n)[:80]}")


def fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def render(text, env, where):
    ex = Expr(env)
    out, keep = [], [True]
    for line in text.splitlines(keepends=True):
        s = line.strip()
        m = re.fullmatch(r"/\*@if (.+)@\*/", s)
        if m:
            keep.append(keep[-1] and bool(ex.eval(m.group(1))))
            continue
        if s == "/*@else@*/":
            outer = keep[-2]
            keep[-1] = outer and not keep[-1]
            continue
        if s == "/*@end@*/":
            keep.pop()
            continue
        if keep[-1]:
            out.append(line)
    text = "".join(out)
    text = re.sub(r"@\{(.+?)\}@", lambda m: fmt(ex.eval(m.group(1))), text)

    def name(m):
        if m.group(1) not in env:
            raise KeyError(f"{where}: no value for @{m.group(1)}@")
        return fmt(env[m.group(1)])
    return re.sub(r"@([A-Za-z_][A-Za-z0-9_]*)@", name, text)


# ---------------------------------------------------------------- compose

def theme_dir(name):
    for base in (HOME / ".local/share/themes", HOME / ".themes", pathlib.Path("/usr/share/themes")):
        if (base / name / "cinnamon").is_dir():
            return base / name / "cinnamon"
    return pathlib.Path("/usr/share/themes") / name / "cinnamon"


def compose(mods, sel, variant, build=True, labels=None):
    """-> (css, gtk_css, layout pieces and settings) for apply.apply(). labels: 'light' or 'dark' desktop labels
    (dark ones on a light wallpaper); by default those of the variant."""
    import apply
    theme = mods["windows"][sel["windows"]["use"]]
    palette = theme["palette"][variant]
    tset = theme["set"][variant]
    css_parts, gtk_parts = [], [DESKTOP_LABELS[labels or variant]]
    for slot in SLOTS:
        m = mods[slot][sel[slot]["use"]]
        if "css" not in m and "gtk" not in m:
            continue
        assets = BUILD / f"{slot}-{m['id']}"
        env = {"VARIANT": variant, "ASSETS": str(assets), "THEMEDIR": str(theme_dir(tset["theme"])),
               **palette, **by_variant(m.get("vars", {}), variant), **sel[slot]}
        env.pop("use", None)
        if build:
            if assets.exists():
                apply.remove_tree(assets)
            assets.mkdir(parents=True)
            for f in m["dir"].iterdir():
                if f.name in ("module.json", "style.css", "gtk.css"):
                    continue
                if f.suffix == ".in":
                    (assets / f.stem).write_text(render(f.read_text(encoding="utf-8"), env, f"{slot}/{m['id']}/{f.name}"))
                elif f.is_file():
                    apply.copy_in(f, assets / f.name)
        if "css" in m:
            css = render((m["dir"] / m["css"]).read_text(encoding="utf-8"), env, f"{slot}/{m['id']}")
            css_parts.append(f"/* ===== {slot}: {m['id']} ===== */\n{css}")
        if "gtk" in m:
            gtk_parts.append(render((m["dir"] / m["gtk"]).read_text(encoding="utf-8"), env, f"{slot}/{m['id']}/gtk"))
    return "\n".join(css_parts), "\n".join(gtk_parts)


def panel_expr(spec, env):
    ex = Expr(env)
    return [int(ex.eval(v)) if isinstance(v, str) else int(v) for v in spec]


def layout(mods, sel):
    tb = mods["taskbar"][sel["taskbar"]["use"]]
    tbo = sel["taskbar"]
    top = mods["topbar"][sel["topbar"]["use"]]
    topo = sel["topbar"]
    have = {"today": sel["today"]["use"] == "today",
            "show-desktop": tbo.get("show_desktop", False),
            "separator": tbo.get("trash", False), "launchers": tbo.get("trash", False),
            "appname": topo.get("appname", False)}

    def wanted(item):
        return have.get(item, True)

    panels = [(tb["layout"].get("panel", "bottom"), tb, tbo)]
    if "layout" in top:
        panels.append(("top", top, topo))
    claimed = set()
    zones_of = {}
    for _, m, o in reversed(panels):           # the top bar claims its items first
        skip = {i for k, items in m.get("moves", {}).items() if not o.get(k, True) for i in items}
        lay = {z: [i for i in m["layout"].get(z, []) if wanted(i) and i not in claimed and i not in skip]
               for z in ("left", "center", "right")}
        if o.get("align") == "left":
            lay["right"] = [i for i in lay["left"] if i == "today"] + lay["right"]
            lay["left"] = [i for i in lay["left"] if i != "today"] + lay["center"]
            lay["center"] = []
        for z in lay.values():
            claimed.update(z)
        zones_of[m["slot"]] = lay
    applets, heights, hide, zones, enabled = [], [], [], [], []
    for n, (side, m, o) in enumerate(panels, start=1):
        enabled.append(f"{n}:0:{side}")
        env = {k: v for k, v in o.items() if k != "use"}
        h = panel_expr([m["panel"]["height"]], env)[0]
        heights.append(f"{n}:{h}")
        hide.append(f"{n}:{o.get('autohide', 'false')}")
        zones.append((n, *panel_expr(m["panel"]["zones"], env)))
        for z, items in zones_of[m["slot"]].items():
            for order, item in enumerate(items):
                uuid, inst = ITEMS[item]
                applets.append(f"panel{n}:{z}:{order}:{uuid}:{inst}")
    return {"panels-enabled": enabled, "enabled-applets": applets, "panels-height": heights,
            "panels-autohide": hide, "zones": zones}


def build_look(mods, sel, variant, orig, pins):
    import apply
    theme = mods["windows"][sel["windows"]["use"]]["set"][variant]
    look = layout(mods, sel)
    look.update(theme=theme["theme"], font=theme["font"],
                icons=mods["icons"][sel["icons"]["use"]]["set"][variant],
                cursor=mods["cursor"][sel["cursor"]["use"]]["set"],
                scheme="prefer-dark" if variant == "dark" else "prefer-light")
    # Start button and menu: settings of the one Cinnamenu applet.
    menu = {k: orig["menu"].get(k) for k in apply.MENU_KEYS}
    sb = sel["start-button"]
    if sb["use"] == "khe":
        logo = next((HERE / "start").glob(f"{sb['icon']}.*"))
        menu.update({"menu-icon": str(logo), "menu-icon-size-custom": True,
                     "menu-icon-size": sb["size"]})
    sm = sel["start-menu"]["use"]
    menu.update({apply.START_KEY: False, apply.LP_KEY: sm == "launchpad", apply.WS_KEY: sm == "win11"})
    look["menu"] = menu
    cc = mods["control-center"][sel["control-center"]["use"]]
    look["cc-tahoe"] = "cc-tahoe" in cc.get("hooks", [])
    # No accent: the person's own stays, also one picked while a look is in use. On "auto" (the default) Control
    # Center takes the look's (cc["accent"]) itself. CaramOS's own look gives back the one from before (apply.GS).
    fmt_ = sel["clock"]["format"]
    if fmt_ == "caramos":
        look["calendar"] = orig["calendar"]
    else:
        look["clock"] = fmt_
    w = sel["windows"]
    look["buttons"] = "close,minimize,maximize:" if w["buttons"] == "left" else ":minimize,maximize,close"
    if w["title"] != "caramos":
        look["wm-font"] = w["title"]
    if w["shadow"] != "caramos":
        look["shadows"] = apply.shadow_table(*SHADOWS[w["shadow"]])
    else:
        look["shadows"] = orig["shadows"]
    files = mods["files"][sel["files"]["use"]]
    if "nemo" in files:
        look["nemo"] = {tuple(k.split(" ")): v for k, v in files["nemo"].items()}
    wp = sel["wallpaper"]["file"]
    look["bg"] = f"{apply.WALLS}/{wp}" if wp != "caramos" else None
    look["pins"] = pins or orig["pins"]
    if sel["taskbar"].get("trash"):
        look["launchers"] = ["caramos-trash.desktop"]
    return look


# ---------------------------------------------------------------- apply

def same_files(src, dst):
    return dst.is_dir() and all((dst / f.name).is_file() and (dst / f.name).read_bytes() == f.read_bytes()
                                for f in src.iterdir())


def extension_files():
    """Where Cinnamon finds the stylesheet loader. CaramOS installs it for everyone; this app run from another tree
    (while developing) puts its own copy in the user's folder, which shadows that one. A copy the user's folder kept
    from an older version is taken away once the installed one is the same as this app's. True when Cinnamon should
    load it again."""
    import apply
    if same_files(EXT_SRC, EXT_SYS):
        if EXT_DST.exists():
            apply.remove_tree(EXT_DST)
            return True
        return False
    if same_files(EXT_SRC, EXT_DST):
        return False
    if EXT_DST.exists():
        apply.remove_tree(EXT_DST)
    apply.copy_in(EXT_SRC, EXT_DST)
    return True


def ensure_extension():
    """The stylesheet loader in place, and switched on (once)."""
    import apply
    changed = extension_files()
    cur = subprocess.run(["gsettings", "get", "org.cinnamon", "enabled-extensions"], capture_output=True, text=True).stdout
    on = re.findall(r"'([^']+)'", cur)
    if EXT_UUID not in on:
        subprocess.run(["gsettings", "set", "org.cinnamon", "enabled-extensions", json.dumps(on + [EXT_UUID]).replace('"', "'")],
                       check=True)
    elif changed:
        apply.dbus("ReloadXlet", "(ss)", (EXT_UUID, "EXTENSION"))


def write_css(css):
    CONF.mkdir(parents=True, exist_ok=True)
    tmp = CSS_OUT.with_suffix(".tmp")
    tmp.write_text(css, encoding="utf-8")
    tmp.replace(CSS_OUT)


def progress(done, total):
    """For Tùy biến, which reads it to show how far the download is."""
    print(f"download {done} {total}", flush=True)


# Changes that move or replace the bars: besides a whole new look, Tùy biến asks "Giữ giao diện này?" after them.
BIG = (("taskbar", "use"), ("topbar", "use"), ("taskbar", "align"), ("taskbar", "autohide"), ("topbar", "start_here"),
       ("topbar", "tray_here"))


def family(look):
    """The look's preset without its light or dark: mac-light and mac-dark are one look, with the same bars (an edited
    mac-light stays mac-light when it turns dark)."""
    p = look.get("preset") or ""
    return next((p[:-len(end)] for end in ("-light", "-dark") if p.endswith(end)), p)


def edited(mods, look):
    """Whether the look's parts differ from its preset's own (Tùy biến's "(đã chỉnh)")."""
    try:
        p = load_preset(look.get("preset") or "")
    except (OSError, ValueError):
        return False
    v = look.get("variant", "light")
    return not p.get("restore") and resolve(mods, p["modules"], v) != resolve(mods, look.get("modules") or {}, v)


def with_variant(mods, look, variant):
    """The same look in light or dark (Tùy biến's "Sáng hay tối", Control Center's dark mode). It takes its pair's
    parts (mac-light -> mac-dark: the dark wallpaper, the white Start logo), with what the user changed on top: an
    edited Windows look with the taskbar on the left keeps it on the left, but gets the dark wallpaper unless the
    user picked another one. The options whose default differs between light and dark (colours) go back to the new
    default."""
    new = json.loads(json.dumps({k: look[k] for k in LOOK_KEYS if k in look}))
    pair = f"{family(look)}-{variant}"
    try:
        own = load_preset(look.get("preset") or "")
    except (OSError, ValueError):
        own = None
    if pair != look.get("preset") and (PRESETS / f"{pair}.json").exists() and own and not own.get("restore"):
        v = look.get("variant", "light")
        mine, base = resolve(mods, look.get("modules") or {}, v), resolve(mods, own["modules"], v)
        modules = json.loads(json.dumps(load_preset(pair)["modules"]))
        for slot, chosen in mine.items():
            if chosen["use"] != base[slot]["use"]:  # another part than the look's: the user's, as it is
                modules[slot] = dict(chosen)
                continue
            changed = {k: val for k, val in chosen.items() if k != "use" and val != base[slot].get(k)}
            ours = modules.setdefault(slot, {"use": chosen["use"]})
            if changed and ours.get("use", chosen["use"]) == chosen["use"]:
                ours.update(changed)
        new.update(preset=pair, modules=modules)
    for slot, chosen in (new.get("modules") or {}).items():
        m = mods.get(slot, {}).get(chosen.get("use"))
        for o in (m or {}).get("options", []):
            if isinstance(o["default"], dict) and o["key"] in chosen:
                chosen.pop(o["key"])
    new["variant"] = variant
    return new


def switch_variant(variant):
    """engine.py variant: the look in use, in light or dark. False for CaramOS's own look, which Control Center
    switches with Cinnamon's theme styles as before."""
    a = json.loads(ACTIVE.read_text(encoding="utf-8"))
    if a.get("restore"):
        return False
    if a.get("variant") != variant:
        new = with_variant(load_modules(), a, variant)
        run(new["modules"], variant, new.get("pins"), preset_id=new.get("preset"))
    return True


def set_option(slot, key, value):
    """engine.py set: one option of the look in use, as Tùy biến would change it. False for CaramOS's own look;
    None when the part in use has no such option or it cannot take that value."""
    a = json.loads(ACTIVE.read_text(encoding="utf-8"))
    if a.get("restore"):
        return False
    mods, variant = load_modules(), a.get("variant", "light")
    if slot not in SLOTS:
        return None
    sel = resolve(mods, a.get("modules") or {}, variant)
    opt = next((o for o in mods[slot][sel[slot]["use"]].get("options", []) if o["key"] == key), None)
    if opt is None or clean(opt, value, variant) != value:
        return None
    if sel[slot][key] != value:
        new = json.loads(json.dumps(a.get("modules") or {}))
        new.setdefault(slot, {"use": sel[slot]["use"]})[key] = value
        run(new, variant, a.get("pins"), preset_id=a.get("preset"))
    return True


def on_screen(mods, look):
    """A look record (active.json, Tùy biến's state) as the screen shows it: preset, variant and every part."""
    v = look.get("variant", "light")
    return {"preset": look.get("preset"), "variant": v, "modules": resolve(mods, look.get("modules") or {}, v)}


# ---------------------------------------------------------------- the first login (firstrun.py)

def first_run_wanted():
    """Whether "Bạn quen dùng máy nào?" (firstrun.py) has anything to ask. A look already in use (Tùy biến opened
    before) or one for every account (a computer lab) takes the mark away: the App Center's and Driver Check's
    first-login windows wait while the mark is there and the chooser is not up yet."""
    if not FIRST_RUN.exists():
        return False
    if SYSTEM_LOOK.exists():
        FIRST_RUN.unlink(missing_ok=True)
        return False
    try:
        if not json.loads(ACTIVE.read_text(encoding="utf-8")).get("restore"):
            FIRST_RUN.unlink(missing_ok=True)
            return False
    except (OSError, ValueError, AttributeError):
        pass
    return True


def own_variant(dark):
    """The keys of CaramOS's own look in its light or dark half, in the order Control Center writes them: the colour
    scheme, then the set of the CaramOS style in Cinnamon's styles.d (GTK, icons, shell, cursor). Control Center moves
    the wallpaper along (Sage Mist and Indigo Night)."""
    keys = [("org.x.apps.portal", "color-scheme", "prefer-dark" if dark else "prefer-light")]
    for f in sorted(STYLES.glob("*.styles")):
        try:
            styles = json.loads(f.read_text(encoding="utf-8"))["styles"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        for s in styles:
            sets = s.get("dark" if dark else "light") if isinstance(s, dict) and s.get("name") == "CaramOS" else None
            if sets:
                v = next((x for x in sets if x.get("default") == "true"), sets[0])
                return keys + [("org.cinnamon.desktop.interface", "gtk-theme", v["gtk"]),
                               ("org.cinnamon.desktop.interface", "icon-theme", v["icons"]),
                               ("org.cinnamon.theme", "name", v["cinnamon"]),
                               ("org.cinnamon.desktop.interface", "cursor-theme", v["cursor"])]
    return keys


# ---------------------------------------------------------------- .caramos-look files

VARIANTS = ("light", "dark")
LOOK_FILE_MAX = 20 << 20  # bytes of a .caramos-look file (design 7.17)
LOOK_JSON_MAX = 1 << 20   # bytes of its look.json, unpacked
LOOK_FILE_KIND = "caramos-look"
PIN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\.desktop")


class LookFileError(Exception):
    """A .caramos-look file that cannot be opened; the message is for the person (Vietnamese)."""


def export_look(look, path):
    """Write `look` (as in active.json) to `path` as a .caramos-look file: a zip with look.json only. The record
    holds part and option names, never a computer's name, a person's name or a path in their home."""
    import zipfile
    data = {"schema": 1, "kind": LOOK_FILE_KIND, **{k: look[k] for k in LOOK_KEYS if k in look}}
    path = pathlib.Path(path)
    tmp = path.with_name(f".{path.name}.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("look.json", json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(path)


def read_look_file(path, mods):
    """A .caramos-look file -> (look as in active.json, names of the parts left out). The file comes from anyone:
    nothing but look.json, sizes capped, every part and option checked against the modules of this computer.
    Parts this computer does not have fall back to the look's own (or CaramOS's) and are named in the list."""
    import zipfile
    path = pathlib.Path(path)
    try:
        if path.stat().st_size > LOOK_FILE_MAX:
            raise LookFileError("Tệp kiểu lớn quá 20 MB.")
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if names != ["look.json"]:
                raise LookFileError("Tệp kiểu có những tệp lạ, nên không mở.")
            info = z.getinfo("look.json")
            if info.file_size > LOOK_JSON_MAX:
                raise LookFileError("Tệp kiểu lớn quá mức.")
            raw = z.read(info)
    except (OSError, zipfile.BadZipFile, KeyError) as e:
        if isinstance(e, LookFileError):
            raise
        raise LookFileError("Không đọc được tệp này. Tệp kiểu phải có đuôi .caramos-look.") from None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise LookFileError("Tệp kiểu bị hỏng.") from None
    if not isinstance(data, dict) or data.get("kind") != LOOK_FILE_KIND:
        raise LookFileError("Đây không phải tệp kiểu của Tùy biến.")
    if data.get("schema") != 1:
        raise LookFileError("Tệp kiểu này của bản Tùy biến mới hơn. Hãy cập nhật CaramOS rồi mở lại.")
    if data.get("restore") is True:
        return dict(OWN), []
    variant = data.get("variant") if data.get("variant") in VARIANTS else "light"
    preset = data.get("preset") if isinstance(data.get("preset"), str) and \
        re.fullmatch(r"[a-z0-9-]+", data["preset"]) and (PRESETS / f"{data['preset']}.json").exists() else None
    base = json.loads(json.dumps(load_preset(preset or "caramos")["modules"]))
    dropped = []
    given = data.get("modules") if isinstance(data.get("modules"), dict) else {}
    for slot, chosen in given.items():
        if slot not in SLOTS or not isinstance(chosen, dict) or chosen.get("use") not in mods[slot]:
            dropped.append(str(slot)[:40])
            continue
        keys = {o["key"] for o in mods[slot][chosen["use"]].get("options", [])}
        base[slot] = {"use": chosen["use"], **{k: v for k, v in chosen.items() if k in keys}}
    sel = resolve(mods, base, variant)
    own = resolve(mods, load_preset(preset or "caramos")["modules"], variant)
    for slot, chosen in sel.items():  # a picture not among the looks' (one of the sender's own) is not in the file
        for o in mods[slot][chosen["use"]].get("options", []):
            if o["type"] == "file" and chosen[o["key"]] != "caramos" and not (HERE / o["folder"] / chosen[o["key"]]).is_file():
                sel[slot] = own[slot]
                dropped.append(slot)
                break
    look = {"preset": preset, "restore": False, "variant": variant, "modules": sel}
    pins = data.get("pins")
    if isinstance(pins, list) and pins and all(isinstance(x, str) and PIN_RE.fullmatch(x) for x in pins[:30]):
        look["pins"] = pins[:30]
    return look, dropped


def big_change(old, new):
    """Whether going from look `old` to `new` (as in active.json) moves or replaces the bars."""
    if family(old) != family(new):
        return True
    om, nm = old.get("modules") or {}, new.get("modules") or {}
    return any((om.get(slot) or {}).get(key) != (nm.get(slot) or {}).get(key) for slot, key in BIG)


def history():
    return sorted(HISTORY.glob("*.json")) if HISTORY.is_dir() else []


def same_look(a, b):
    return all(a.get(k) == b.get(k) for k in LOOK_KEYS)


def remember(new):
    """Keep the look in use before `new` replaces it, for Hoàn tác (HISTORY_KEEP of them)."""
    try:
        cur = json.loads(ACTIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = OWN
    if same_look(cur, new):
        return
    HISTORY.mkdir(parents=True, exist_ok=True)
    have = history()
    n = int(have[-1].stem) + 1 if have and have[-1].stem.isdigit() else 1
    (HISTORY / f"{n:06d}.json").write_text(json.dumps({k: cur[k] for k in LOOK_KEYS if k in cur}, ensure_ascii=False,
                                                      indent=1), encoding="utf-8")
    for old in history()[:-HISTORY_KEEP]:
        old.unlink()


def locked(fn):
    """One look change at a time: Tùy biến, a command and the extension's undo after a login may overlap."""
    def inner(*args, **kw):
        import fcntl
        CONF.mkdir(parents=True, exist_ok=True)
        with open(LOCK, "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            return fn(*args, **kw)
    return inner


def notify(title, body):
    import shutil
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Tùy biến", "--icon=preferences-desktop-theme", title, body],
                       check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def undo(pending=False, quiet=False):
    """Back to the look in use before the last one. pending: only if a big change still waits for "Giữ", once the
    question has had its time (Tùy biến may still be asking)."""
    import time
    if pending:
        try:
            since = json.loads(PENDING.read_text(encoding="utf-8")).get("since", 0)
        except (OSError, ValueError):
            return
        time.sleep(max(0.0, min(PENDING_WAIT, since + PENDING_WAIT - time.time())))
        if not PENDING.exists():
            return
    return locked(back)(pending, quiet)


def back(pending, quiet=False):
    if pending and not PENDING.exists():  # Tùy biến answered while this waited for the lock
        return
    entries = history()
    if not entries:
        PENDING.unlink(missing_ok=True)
        sys.exit(NOTHING_TO_UNDO)
    a = json.loads(entries[-1].read_text(encoding="utf-8"))
    try:
        run(a.get("modules", {}), a.get("variant", "light"), a.get("pins"), a.get("restore", False),
            preset_id=a.get("preset"), keep=False)
    finally:  # failed or not, once: else every login would try again
        PENDING.unlink(missing_ok=True)
    entries[-1].unlink()
    if pending and not quiet:  # quiet: Tùy biến says it in its own window
        notify("Giao diện đã quay lại như trước", "Lần đổi giao diện trước chưa được bấm Giữ.")


def run(chosen, variant, pins=None, restore=False, dry=False, preset_id=None, keep=True):
    """Apply a look. keep: remember the look it replaces, for Hoàn tác (not when going back to one)."""
    import apply
    import download
    mods = load_modules()
    sel = resolve(mods, chosen, variant)
    if not dry and not restore:
        # Before anything changes: without its sets a look would come out half applied.
        download.ensure(download.wanted(mods, sel), progress)
    orig = apply.save_orig() if not dry else None
    pic = wallpaper_path(sel, orig) if orig else None
    labels = wallpaper_tone(pic) if pic else None
    css, gtk = compose(mods, sel, variant, build=not dry, labels=labels)
    if dry:
        print(json.dumps({"variant": variant, "selection": sel, "layout": layout(mods, sel)}, ensure_ascii=False, indent=1))
        print(css)
        return
    CONF.mkdir(parents=True, exist_ok=True)
    new = {"schema": 1, "preset": preset_id, "restore": restore, "variant": variant, "modules": sel, "labels": labels,
           **({"pins": pins} if pins else {})}
    if keep:
        remember(new)
    ACTIVE.write_text(json.dumps(new, ensure_ascii=False, indent=1))
    ensure_extension()
    if restore:
        write_css("")
        apply.apply(apply.caramos(orig))
    else:
        write_css(css)
        look = build_look(mods, sel, variant, orig, pins)
        look["user-gtk-text"] = apply.MARK + "\n" + gtk
        apply.apply(look)
    apply.STATE.mkdir(parents=True, exist_ok=True)
    apply.REFRESHED.touch()


def refresh():
    """At login, after an update changed what the look is made from (caramos-ota, before Cinnamon starts): the applet
    copies and the stylesheets again, from the code installed now, so fixes reach looks applied before. Changes no
    setting and talks to no running desktop. Prints what it had to drop."""
    import apply
    try:
        lost = apply.refresh_copies()
        extension_files()
        try:
            a = json.loads(ACTIVE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            a = {"restore": True}
        if not a.get("restore"):
            try:
                mods = load_modules()
                sel = resolve(mods, a["modules"], a["variant"])
                css, gtk = compose(mods, sel, a["variant"], labels=a.get("labels"))
            except Exception as e:  # a module this version no longer has: keep the stylesheets as they are
                lost.append(f"stylesheet ({e!r})")
            else:
                write_css(css)
                if apply.USER_GTK.exists() and apply.USER_GTK.read_text().startswith(apply.MARK):
                    apply.USER_GTK.write_text(apply.MARK + "\n" + gtk)
        for name in lost:
            print(f"dropped {name}", file=sys.stderr)
    finally:
        # Once per update, even when something failed: a login must not try again and again.
        apply.STATE.mkdir(parents=True, exist_ok=True)
        apply.REFRESHED.touch()


def parse_changes(args, chosen):
    for i, a in enumerate(args):
        if a == "--use":
            slot, mid = args[i + 1].split("=", 1)
            chosen[slot] = {"use": mid}
        elif a == "--set":
            k, v = args[i + 1].split("=", 1)
            slot, key = k.split(".", 1)
            try:
                chosen.setdefault(slot, {})[key] = json.loads(v)
            except ValueError:
                chosen.setdefault(slot, {})[key] = v
    return chosen


def main(argv):
    import download
    try:
        commands(argv)
    except download.DownloadError as e:
        print(f"download-error {e}", file=sys.stderr)
        sys.exit(DOWNLOAD_FAILED)


def commands(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = argv[0]
    if cmd == "list":
        mods = load_modules()
        print(json.dumps({"slots": SLOTS,
                          "modules": {s: {i: {k: v for k, v in m.items() if k != "dir"} for i, m in ms.items()}
                                      for s, ms in mods.items()},
                          "presets": [load_preset(p.stem) for p in sorted(PRESETS.glob("*.json"))]},
                         ensure_ascii=False))
    elif cmd == "css":
        p = load_preset(argv[1])
        mods = load_modules()
        print(compose(mods, resolve(mods, p["modules"], p["variant"]), p["variant"], build=False)[0])
    elif cmd == "preset":
        p = load_preset(argv[1])
        chosen = json.loads(json.dumps(p["modules"]))
        changes = argv[2:]
        chosen = parse_changes(changes, chosen)
        restore = p.get("restore", False) and not any(a in ("--use", "--set") for a in changes)
        locked(run)(chosen, p["variant"], p.get("pins"), restore, "--dry" in changes, p["id"])
    elif cmd == "refresh":
        refresh()
    elif cmd == "export":
        export_look(json.loads(ACTIVE.read_text(encoding="utf-8")) if ACTIVE.exists() else OWN, argv[1])
    elif cmd == "active":
        a = json.loads(ACTIVE.read_text(encoding="utf-8"))
        restore = a.get("restore", False)
        locked(run)(a["modules"], a["variant"], a.get("pins"), restore, "--dry" in argv, a.get("preset"), keep=False)
    elif cmd == "apply":
        a = json.loads(sys.stdin.read())
        locked(run)(a.get("modules", {}), a.get("variant", "light"), a.get("pins"), a.get("restore", False),
                    preset_id=a.get("preset"))
    elif cmd == "undo":
        undo(pending="--pending" in argv, quiet="--quiet" in argv)
    elif cmd == "variant":
        if argv[1:2] not in (["light"], ["dark"]):
            sys.exit("engine.py variant light|dark")
        if not locked(switch_variant)(argv[1]):
            sys.exit(NOT_A_LOOK)
    elif cmd == "set":
        if len(argv) != 2 or not re.fullmatch(r"[a-z-]+\.[a-z_]+=.+", argv[1]):
            sys.exit("engine.py set SLOT.KEY=VALUE")
        (slot, values), = parse_changes(["--set", argv[1]], {}).items()
        (key, value), = values.items()
        done = locked(set_option)(slot, key, value)
        if done is None:
            sys.exit(NO_SUCH_OPTION)
        if not done:
            sys.exit(NOT_A_LOOK)
    else:
        sys.exit(f"unknown command {cmd}")


if __name__ == "__main__":
    main(sys.argv[1:])
