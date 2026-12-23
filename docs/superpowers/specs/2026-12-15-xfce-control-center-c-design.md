# Xfce Control Center in C, inside the panel

Status: approved by the owner on 15/12/2026 ("đồng ý").
Plan it belongs to: `reports/Kế hoạch tắt Mint Update chạy nền và bớt tiến trình thừa.md`, step 4.

## Intent

CaramOS Xfce is the edition for 2 GB computers and school labs. Its Control Center is a Python/GTK 3 program,
`/usr/share/caramos-ota/xfce/caramos-control-center` (caramos-ota), that the panel plugin `xfce4-caramos-plugin`
starts in an XEmbed socket. It is a whole Python interpreter plus a second copy of GTK 3 for the session, about 26 MiB
PSS, and two `pactl` children. Rewriting it in C, running inside xfce4-panel, should bring it to about 5–8 MiB.
The owner asked for it (14/12: "viết lại control center bằng C trước") and wants to test the result.

The second part of step 4, a NetworkManager secret agent so that nm-applet (12 MiB, kept only to ask for Wi-Fi and VPN
passwords) can go, is phase 2 of this design.

## Owner's decisions

- C, running inside xfce4-panel (choice 1 of 15/12). A crash of this code takes the panel down; xfce4-session starts
  the panel again within seconds, with everything on it (checked with SIGSEGV in #181). The owner accepted this to
  get the larger saving.
- Same look and behaviour as today. The Python Control Center was matched pixel by pixel to the Cinnamon applet
  (memory notes in `xfce-control-center`); that work is the reference, not something to redo.
- Done in two phases, so the owner can test phase 1 early.
- The owner tests phase 1 on a VM of their own (answer of 15/12): a fresh CaramOS Xfce 1.5.4 install with the test
  build of the plugin, opened with virt-manager. Not on the PPA, not on a real computer.
- The Cinnamon applet is not touched (owner, 18/11: Xfce and Cinnamon stay separate).

## Goals

Phase 1: `xfce4-caramos-plugin` 2.0 holds the whole Control Center, with nothing in Python:

- On the taskbar (right island, plugin-5 of `xfce4-panel.xml`): the clock with its lunar-calendar popup and tooltip
  (`clock.py`, `calendar_popup.py`, `lunar.py`, `month.py`, `backends/panelclock.py`), and the indicator icons:
  network, VPN, microphone, volume, battery (`indicator.py`). Scrolling on the indicator changes the volume.
  Right-click opens the same thing as left-click; Ctrl+right-click opens the Xfce panel menu (Move, Remove).
- The popup (`popup.py`, `popupbase.py`, `widgets.py`): header with the battery pill, screenshot, settings, lock and
  power menu; sliders for volume, microphone, laptop brightness and DDC monitors; tiles for wired, Wi-Fi, VPN,
  Bluetooth, dark mode, Night Light, power mode, accent colour, Do not disturb, taskbar position; USB drives with
  Safely remove; the inline cards each tile opens (device lists, Wi-Fi list, VPN list, power menu with its
  confirmation, volume step).
- The sound level OSD (`osd.py`) for the sound keys, through the same D-Bus call `caramos-volume` makes today
  (`org.gtk.Actions.Activate 'osd'` on `net.vietnamlinuxfamily.caramos.ControlCenter`,
  `/net/vietnamlinuxfamily/caramos/ControlCenter`), so `caramos-volume` and the keyboard shortcuts stay unchanged.
- The D-Bus `toggle` action on the same object replaces `caramos-control-center --toggle`. No launcher is shipped,
  because nothing CaramOS ships calls it.
- The background jobs the Python process does for the session: Night Light gamma at login and on monitor changes,
  the copied-files fix (H-1204), event sounds (H-1206), tray icons following the theme (H-1211).
- Translations from the existing `caramos-control-center` catalog (same msgids, so `vi.po` keeps working).
- The same settings: gsettings schema `net.vietnamlinuxfamily.caramos.control-center` (accent, volume step) and the
  xfconf channels the Python code uses.
- Measured: memory used (MemTotal − MemAvailable, 3 reboots, the method of step 3) before and after on
  caramxfce1.5.4b, and the panel's PSS.

Phase 2: a secret agent in the plugin (libnm `NMSecretAgentOld`) that asks for Wi-Fi passwords (WPA/WPA2/WPA3
personal; WEP; 802.1X with user name and password) and runs VPN plugins' auth dialogs, then nm-applet leaves the
Xfce session (migration). Designed in detail after phase 1 is in the owner's hands.

## Non-goals

- No new features and no visual changes in phase 1. Bugs found in the Python version are noted, not fixed silently.
- No change to the Cinnamon applet, the Whisker menu, the dock or the tray.
- Bluetooth pairing stays in Blueman, as today.

## Anti-goals (failure even if it works)

- The panel crashing, freezing or stuttering because of this code. Nothing here may block the main loop: every
  service is talked to asynchronously (GDBus, libpulse with the GLib main loop, libnm async calls,
  `g_subprocess` for helpers).
- Styling leaking into the rest of the panel or into the Whisker menu, which now share the process (#181).
- A computer left without a Control Center during the switch.
- More memory than the Python version in any state (popup never opened, opened, closed again).

## Constraints

- Ubuntu 24.04 / Mint 22: xfce4-panel 4.18, GTK 3.24, libnm 1.46, libpulse 16 (PipeWire's pipewire-pulse answers it),
  BlueZ, UPower, power-profiles-daemon, udisks2 through GIO. The one-off start-up of gvfs's volume monitors (its
  first `g_volume_monitor_get` makes synchronous D-Bus calls) is deferred to a low-priority idle after the panel has
  painted, so the drives list is empty until then.
- The plugin is in the PPA package `xfce4-caramos-plugin` (native, `packages/xfce4-caramos-plugin`); installed
  computers get new versions through caramos-ota's own-apps upgrade. It depends on `caramos-ota` without a version
  (a versioned dependency broke the ISO builds).
- The plugin's `.desktop` has `X-XFCE-Internal=true` (1.1.1), so it runs inside xfce4-panel. A panel restart is needed
  for a new plugin library to load.
- CSS: the Python process added its providers to the whole screen. Inside the panel a screen-wide provider styles
  every window of the panel process, the Whisker menu included. Today `style.css` and `reset.css` only use
  `.caramos-cc-*` selectors; that must stay true and be checked by a test, and the plug-only rule
  (`window.caramos-cc-plug`) goes away.
- Launchpad builds the package: no network, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`.

## Approaches considered

1. **C inside the panel (chosen by the owner).** One process fewer and no second GTK: the biggest saving
   (estimate 5–8 MiB left). A crash restarts the panel.
2. C as its own process, embedded with XEmbed as today. Crash-isolated, but a second GTK 3 and a second set of
   service connections: about 12–15 MiB.
3. Keep Python, trim it (lazy imports, popup built on first click). Measured on 19/11: 0.4 MiB. Dropped.

## How it fits together

- `packages/xfce4-caramos-plugin/src/control-center/`: the C sources, one file per part, mirroring the Python modules
  (`audio.c`, `network.c`, `bluetooth.c`, `power.c`, `appearance.c`, `nightlight.c`, `brightness.c`, `ddc.c`,
  `drives.c`, `notifications.c`, `taskbar.c`, `session.c`, `panelclock.c`, `copied-files.c`, `event-sounds.c`,
  `tray-icons.c`, `lunar.c`, `clock.c`, `calendar.c`, `indicator.c`, `popup.c`, `widgets.c`, `osd.c`, `dbus.c`), linked
  into `libcaramos-control-center.so`. Each backend is a GObject with a `changed` signal, like the Python ones.
- The CSS (`style.css`, `reset.css`) moves from caramos-ota to the plugin package
  (`/usr/share/xfce4-caramos-plugin/`), unchanged apart from dropping the plug rule.
- Services: libpulse (glib main loop) instead of `pactl` children; libnm `NMClient` (async init) instead of the NM GIR;
  GDBus proxies for BlueZ, UPower, power-profiles-daemon, logind, org.x.apps.portal; XRandR (libXrandr) for gamma;
  `xfconf` (libxfconf-0) for the xfconf channels; GIO `GVolumeMonitor` for drives. The helpers the Python code runs
  stay as they are (`caramos-ddc`, the xfpm backlight helper through pkexec, `xfce4-session-logout`,
  `caramos-tray-refresh`, `nmcli` where the Python code uses it for VPN, the screenshot and settings commands).
- D-Bus: the plugin owns `net.vietnamlinuxfamily.caramos.ControlCenter` and exports a `GActionGroup` with `osd(s)`
  and `toggle` at `/net/vietnamlinuxfamily/caramos/ControlCenter`. If the name is already owned (two panels, or the
  plugin added twice), the second instance shows the clock and indicator but leaves the name to the first.
- Lunar calendar: a C port of `lunar.py`, checked against the Python version for every day from 1900 to 2100 in a
  test.

## Switch-over (designer's calls, after the builder check)

- **The Python Control Center stays in caramos-ota during phase 1 and the release after it.** The plugin 1.1.1 that
  a running panel already holds keeps starting `/usr/share/caramos-ota/xfce/caramos-control-center` until the panel
  restarts, and the Python process loads `osd.py`, `calendar_popup.py` and backends lazily. Removing the files in the
  same release would break the clock popup and the OSD for the rest of the session, make 1.1.1 retry a missing file
  every 3 s, and leave a computer whose plugin upgrade was held or failed (`own_apps.py` skips those) with no Control
  Center. The Python files leave in a later release, once the daily count or the logs show plugin 2.0 loaded on the
  machines; that removal is its own PR.
- `xfce4-caramos-plugin` 2.0 does not start the Python program. The new library loads at the next login (or panel
  restart); nothing restarts the panel from a postinst.
- `control_center_restart.py` keeps its job for the Python version (it only signals a running Python Control
  Center, which is gone once plugin 2.0 is loaded).
- **Publishing the plugin is the release.** `own_apps.py` upgrades `xfce4-caramos-plugin` on every Xfce computer at
  its next daily check, with no gate on a caramos-ota version. (From CaramOS 1.7.0 on, it upgrades only up to the
  version in the package list of the installed release, `caramos_ota/ppa_packages.json`, which `prepare-release`
  writes for each release: a new plugin reaches computers with the next CaramOS release, and its changelog entry
  stays `UNRELEASED` until then; see section 9 of `packages/README.md`.) So plugin 2.0 goes to the PPA only when the owner says
  to release it, with its release notes ready the same day; test builds never go to the PPA, not even with a
  `+test` version.

## Testing

- C unit tests (GLib `g_test`) for the pure parts: lunar dates (against a table generated from `lunar.py`), text
  formatting (battery, network state, Wi-Fi signal icon, profile label), CSS colour mixing, volume icon choice.
  Built and run by `debian/rules` (`make check`), also under AddressSanitizer in CI.
- The behaviour the existing Python tests check is kept: each Python test file of the Control Center gets a
  counterpart (C test, or a test of the built plugin) before the Python file is removed; the list is part of the
  plan.
- A static test that every selector in the CSS starts with a `.caramos-cc` class.
- VM (caramxfce1.5.4b, through vm-dev.sh scripts): screenshots of the Python and C versions side by side, light and
  dark, every tile and inline card; the sound keys and OSD; Wi-Fi join; USB Safely remove; panel restart and SIGSEGV
  recovery; memory before and after.

## Left to the builder

- Internal structure of each file, error handling style, logging (`g_debug`/`g_warning`).
- Whether a backend that is only needed while the popup is open connects lazily, as long as memory never exceeds
  the Python version's and the indicator stays live.
- Order of porting within phase 1, as long as the owner gets a test build of the full phase 1.
