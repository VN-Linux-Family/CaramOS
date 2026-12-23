# Xfce Control Center in C (phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `xfce4-caramos-plugin` 2.0 runs the whole CaramOS Xfce Control Center (clock, indicator, popup, OSD,
background fixes) in C inside xfce4-panel, with the Python version's look and behaviour.

**Architecture:** One panel plugin library, `libcaramos-control-center.so`, built from one C file per Python module.
Each backend is a GObject with a `changed` signal, as in Python; the UI files consume them. Pure logic is checked
against fixtures generated from the Python code, which stays the reference (and stays installed, per the spec).

**Tech Stack:** C11, GTK 3.24, GLib/GIO (GDBus, GSettings, GSubprocess, GVolumeMonitor), libxfce4panel-2.0,
libxfconf-0, libnm, libpulse + libpulse-mainloop-glib, libXrandr, gettext.

**Spec:** `docs/superpowers/specs/2026-12-15-xfce-control-center-c-design.md`

## Global Constraints

- Target: Ubuntu 24.04 / Mint 22 (xfce4-panel 4.18, GTK 3.24, libnm 1.46, libpulse 16 via pipewire-pulse).
- Runs inside xfce4-panel (`X-XFCE-Internal=true`). Nothing may block the main loop: no synchronous D-Bus calls, no
  `g_spawn_sync`, no `pa_*` blocking loops, no `nm_client_new` (use `nm_client_new_async`).
- Every CSS selector starts with a `.caramos-cc` class (the CSS is screen-wide and the Whisker menu shares the
  process). The rule `window.caramos-cc-plug` is dropped.
- Same strings as the Python code: gettext domain `caramos-control-center`, msgids copied byte for byte (the
  catalog in `packages/caramos-ota/po/caramos-control-center/` stays the one source of translations).
- Same settings: gsettings schema `net.vietnamlinuxfamily.caramos.control-center`; xfconf channels
  `caramos-control-center` (`/night-light`), `xfce4-notifyd` (`/do-not-disturb`), `xfce4-panel`, `xsettings`.
- Same D-Bus surface: name `net.vietnamlinuxfamily.caramos.ControlCenter`, object
  `/net/vietnamlinuxfamily/caramos/ControlCenter`, `org.gtk.Actions` with `osd` (parameter `s`: `output` or `input`)
  and `toggle` (no parameter).
- Same values as the Python code: card 362 px, tiles 130x44, calendar card 296 px, EDGE 4, GAP 0, OSD 1500 ms /
  icon 20 / ABOVE_DOCK 72, Wi-Fi and VPN list limit 7, Bluetooth list limit 5, Night Light 4500 K, audio refresh
  delay 120 ms, NM change delay 150 ms, Bluetooth change delay 250 ms, power-profile error 4 s, plugin restart of
  nothing (no child process any more).
- The Python Control Center stays in caramos-ota; plugin 2.0 never starts it. Nothing is uploaded to the PPA.
- `caramos-control-center --toggle` (Python launcher) is used by nothing CaramOS ships; the D-Bus `toggle` action
  replaces it, and no new launcher is added (deviation from the spec's "small launcher", recorded here).
- `debian/rules` must build and run the unit tests on Launchpad: no display, no network,
  `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`. Tests that need a display exit 77 (skip) without `DISPLAY`.
- Code style: the existing plugin's (GNU-ish, 2 spaces, 120 columns, GPL-2+ header).

## Review Focus

1. **Services missing or restarting** (no Bluetooth adapter, no battery, no power-profiles-daemon, PipeWire
   restarted, NetworkManager restarted): the tile says "Unavailable"/"No device" and recovers when the service
   comes back; the panel never crashes on a NULL proxy. Test: Task 6/7/8 each add a test that builds the backend
   with no service on a private bus (`GTestDBus`) and checks `available == FALSE` and no warning.
2. **Panel restart / plugin removed and re-added** (`xfce4-panel -r`, the plugin dragged off and back): every
   signal handler, timeout, D-Bus watch and pulse context is released in `free-data`; a second instance does not
   crash when the bus name is taken. Test: Task 10 adds `test_construct_twice_frees_all` (construct, free,
   construct again under Xvfb, no criticals, name re-owned).
3. **Vietnamese text and long names** (an SSID or drive label of 40 characters, Vietnamese device descriptions): rows
   ellipsize and the card stays 362 px wide. Test: Task 5 adds `test_tile_long_subtitle_keeps_width`.
4. **Sound keys while the popup is open** (the popup holds the keyboard grab): XF86Audio* still reach
   `caramos-volume`, and the OSD shows. Test: Task 5 adds `test_sound_keys_forwarded` (key event → argv recorded
   through a test hook for `spawn`).
5. **Screen changes** (second monitor plugged, resolution changed): Night Light is applied again and popups are
   placed on the monitor of the panel. Test: Task 9 adds `test_night_light_reapplied_on_monitors_changed`
   (counts calls through the gamma hook).

---

## File Structure

All new code is in `packages/xfce4-caramos-plugin/`:

- `src/Makefile`: builds `libcaramos-control-center.so` from `src/control-center/*.c` and `libcaramos-show-desktop.so`;
  `make check` builds and runs `tests/`; `make check-asan` the same with `-fsanitize=address,undefined`.
- `src/control-center/` (one file per Python module, header next to it):
  - `cc-i18n.c/.h`: `_()`/`ngettext` on the domain, `bindtextdomain` (env `CARAMOS_CC_LOCALEDIR` for tests).
  - `cc-util.c/.h`: `cc_spawn`, `cc_spawn_named`, `cc_run_async`, `cc_notify`, `cc_command_exists`, `cc_first_line`.
  - `cc-text.c/.h`: pure text and choice functions (see Task 3).
  - `cc-lunar.c/.h`, `cc-month.c/.h`: lunar calendar and month grid.
  - `cc-widgets.c/.h`, `cc-popupbase.c/.h`: tiles, sliders, pill, inline card, card popup.
  - backends: `cc-appearance.c`, `cc-notifications.c`, `cc-taskbar.c`, `cc-panelclock.c`, `cc-session.c`, `cc-power.c`,
    `cc-bluetooth.c`, `cc-audio.c`, `cc-network.c` (wired, Wi-Fi, VPN), `cc-brightness.c`, `cc-ddc.c`, `cc-drives.c`,
    `cc-nightlight.c`, `cc-copied-files.c`, `cc-event-sounds.c`, `cc-tray-icons.c` (each with its `.h`).
  - UI: `cc-popup.c`, `cc-clock.c`, `cc-calendar.c`, `cc-indicator.c`, `cc-osd.c`.
  - `cc-backends.c/.h`: `CcBackends`, the struct that owns every backend (Python `Backends`).
  - `cc-dbus.c/.h`: bus name and action group.
  - `cc-plugin.c`: `XFCE_PANEL_PLUGIN_REGISTER`, construct and free-data.
- `src/caramos-control-center.c`: deleted (the XEmbed launcher).
- `data/style.css`, `data/reset.css`: moved from caramos-ota's copy (copied, the caramos-ota files stay for the
  Python version), installed to `/usr/share/xfce4-caramos-plugin/`.
- `tests/`: `test-text.c`, `test-lunar.c`, `test-copied-files.c`, `test-widgets.c`, `test-backends-dbus.c`,
  `test-plugin.c`, `test-css-scope.py`, `fixtures/*.json`, `tools/make-fixtures.py`.
- `debian/control`: Build-Depends add `libxfconf-0-dev, libnm-dev, libpulse-dev, libxrandr-dev, libjson-glib-dev,
  gettext, xvfb, xauth, python3`; Depends unchanged.
- `debian/changelog`: 2.0.0 (UNRELEASED until the owner says release).

In caramos-ota: only `tests/test_xfce_plugins_in_panel.py`/`test_show_desktop.py` if a changelog or path assertion
breaks. No Python removal.

Outside the repo: `/home/dungleviet/caramos-dev/vmcc/` (VM scripts for this work).

---

### Task 1: Build skeleton, fixtures tool, CSS scope test

**Files:**
- Create: `packages/xfce4-caramos-plugin/src/control-center/cc-plugin.c`, `cc-i18n.c/.h`
- Create: `packages/xfce4-caramos-plugin/tests/tools/make-fixtures.py`, `tests/test-css-scope.py`, `tests/Makefile`
- Create: `packages/xfce4-caramos-plugin/data/style.css`, `data/reset.css` (copies)
- Modify: `src/Makefile`, `debian/control`, `debian/rules` (add `override_dh_auto_test: $(MAKE) -C src check`)
- Delete: `src/caramos-control-center.c`

**Interfaces:**
- Produces: `const char *cc_gettext (const char *msgid)` behind `#define _(s) cc_gettext (s)`,
  `const char *cc_ngettext (const char *one, const char *many, gulong n)`, `void cc_i18n_init (void)`;
  `make check` target; fixtures `tests/fixtures/<name>.json` written by
  `python3 tests/tools/make-fixtures.py --python-root ../caramos-ota/usr/share/caramos-ota/xfce/control-center`.

- [ ] **Step 1: Write `tests/test-css-scope.py`**: parse `data/style.css` and `data/reset.css` (strip comments, split
  selectors at `{` and `,`), assert every selector's first compound contains `.caramos-cc`, and assert
  `caramos-cc-plug` is absent. Run: `python3 tests/test-css-scope.py` → FAIL (files missing).
- [ ] **Step 2: Copy the CSS** from caramos-ota, drop the plug rule; run the test → PASS.
- [ ] **Step 3: Write `make-fixtures.py`** with one function per fixture (filled in by later tasks); it imports the
  Python modules with `gi` blocked (`sys.modules['gi'] = None`), so only pure functions are used.
- [ ] **Step 4: Skeleton `cc-plugin.c`**: `construct` adds an empty `GtkBox` named `caramos-control-center`, calls
  `cc_i18n_init`; `src/Makefile` links every `src/control-center/*.c` into `libcaramos-control-center.so` with
  `pkg-config` packages `libxfce4panel-2.0 gtk+-3.0 libxfconf-0 libnm libpulse libpulse-mainloop-glib xrandr x11
  json-glib-1.0`.
- [ ] **Step 5: Run** `make -C packages/xfce4-caramos-plugin deb` → .deb builds, and `make -C src check` runs the CSS
  test. Expected: PASS.
- [ ] **Step 6: Commit** `[build] Control Center in C: build skeleton, fixtures tool, CSS scope test`.

### Task 2: Lunar calendar and month grid

**Files:**
- Create: `src/control-center/cc-lunar.c/.h`, `cc-month.c/.h`; `tests/test-lunar.c`; fixture `lunar.json`, `month.json`

**Interfaces:**
- Produces:
  - `typedef struct { int day, month, year; gboolean leap; } CcLunarDate;`
  - `CcLunarDate cc_lunar_date (int day, int month, int year);` (days at UTC+7)
  - `char *cc_lunar_year_name (int year);` ("Giáp Thìn")
  - `gboolean cc_lunar_is_vietnamese (const char *language);` `char *cc_lunar_time_language (void);`
  - `char *cc_lunar_text (GDate *date, const char *language);` `char *cc_lunar_cell_text (CcLunarDate l);`
    `gboolean cc_lunar_marked (CcLunarDate l);` `char *cc_vietnamese_date (GDate *date);`
    `char *cc_vietnamese_day_and_month (GDate *date);`
  - `int cc_month_week_start (const char *locale_keywords);` (-1 when unknown) `int cc_month_locale_week_start
    (gboolean vietnamese);` `void cc_month_days (int year, int month, int first_day, GDate out[42]);`
    `void cc_month_shifted (int *year, int *month, int months);` `gboolean cc_month_weekend (int weekday);`

- [ ] **Step 1: Fixture**: `make-fixtures.py lunar` writes, for every day 1900-01-01 … 2100-12-31, `[y, m, d,
  ld, lm, ly, leap]`, plus `year_name` for 1900–2100 and `lunar_text`/`cell_text`/`marked` for the first 400 days
  of 2026 in `vi` and `en`; `month` writes `days(y, m, first)` for 2020–2030, both first days.
- [ ] **Step 2: Write `test-lunar.c`**: `test_lunar_all_days` (every fixture row equal),
  `test_year_names`, `test_texts_vi_en`, `test_month_days`, `test_shifted_wraps` (2026-1 −1 → 2025-12; +13 → 2027-2).
  Run `make -C src check` → FAIL (undefined symbols).
- [ ] **Step 3: Port `lunar.py`** (the results have to be the same for every day) and `month.py`. Since 1.7.0 both
  read a table that `tools/lunar/lunar_table.py` writes: the calculation was written anew from the astronomy.
- [ ] **Step 4: Run** → PASS, also `make check-asan`.
- [ ] **Step 5: Commit** `[build] Control Center in C: lunar calendar and month grid`.

### Task 3: Pure text and choice functions

**Files:**
- Create: `src/control-center/cc-text.c/.h`, `cc-util.c/.h`; `tests/test-text.c`; fixture `text.json`

**Interfaces:**
- Produces (all return newly allocated strings unless `const`):
  - audio: `const char *cc_volume_icon (double volume, gboolean muted, gboolean microphone);`
    `char *cc_percent_text (double fraction);`
  - network: `const char *cc_device_state_text (guint state);` `const char *cc_connectivity_text (guint c);`
    `const char *cc_wifi_signal_icon (int strength, gboolean secure);` `char *cc_network_text (const CcNetworkState *s);`
  - data structs, defined in `cc-text.h` and used by the backends later: `CcNetworkState`, `CcWiredDevice`,
    `CcWifiNetwork` (fields as the dataclasses in `network.py`), `CcBattery` (as `power.py` `Battery`),
    `CcBluetoothDevice` (as `bluetooth.py`), each with a `_free` function
  - vpn: `char **cc_split_nmcli (const char *line);` `GPtrArray *cc_parse_vpn_profiles (const char *saved,
    const char *active);` (of `CcVpnProfile { char *uuid, *name, *kind; gboolean active; }`)
  - power: `const char *cc_profile_label (const char *profile);` `char *cc_estimate_text (gint64 seconds);`
    `char *cc_battery_text (const CcBattery *b);`
  - appearance: `char *cc_mix (const char *color, const char *other, double amount);`
    `const char *cc_trough_for_theme (const char *gtk_theme);` `const char *cc_accent_for_theme (const char *gtk_theme);`
  - night light: `void cc_white_point (int kelvin, double rgb[3]);`
  - event sounds: `char *cc_modules_for (const char *modules, gboolean sounds);`
  - taskbar/panel clock: `const char *cc_taskbar_alignment (const CcPanelLayout *l);`, `GPtrArray
    *cc_taskbar_plan (const CcPanelLayout *l, const char *wanted)`, `gboolean cc_xfce_clock_shown (const
    CcPanelLayout *l);` with `CcPanelLayout { GArray *panels; GHashTable *plugin_ids /* int → GArray int */;
    GHashTable *names /* int → char* */; }`
  - drives/ddc/bluetooth/session: `char *cc_drive_name (const char *label, char **volume_names);`
    `GPtrArray *cc_ddc_displays (const char *json_output);` `GPtrArray *cc_bluetooth_visible (GPtrArray *devices,
    gboolean discovering);` `gboolean cc_logind_can (const char *answer);`
  - clock: `char *cc_time_label (GDateTime *now, const char *language);` `char *cc_long_date (GDateTime *now,
    const char *language);` (FORMAT `"%A %H:%M, %-d %B"`)
  - util: `gboolean cc_spawn (const char *const *argv);` with a test hook `void cc_spawn_set_hook
    (gboolean (*hook) (const char *const *argv));`

- [ ] **Step 1: Fixture `text.json`**: for each Python function above, its outputs over a table of inputs that
  covers every branch (volume 0, 0.33, 0.34, 0.66, 0.67, 1.5 muted/unmuted, both kinds; every NM state 0–120 and
  connectivity 0–4; strengths 0, 24, 25, 49, 50, 74, 75, 100; estimates 0, 59, 60, 3599, 3600, 7260; the nmcli
  lines from `tests/test_xfce_control_center.py`; panel layouts from `test_taskbar_alignment.py` and
  `test_xfce_lunar_clock.py`; the ddc outputs from `test_ddc_brightness.py`), in the C locale.
- [ ] **Step 2: Write `test-text.c`**: one `g_test` per function, iterating its fixture. Run → FAIL.
- [ ] **Step 3: Implement** in `cc-text.c` (+ `cc-util.c`), msgids copied byte for byte.
- [ ] **Step 4: Run** `make check` and `make check-asan` → PASS.
- [ ] **Step 5: Commit** `[build] Control Center in C: text and choice functions`.

### Task 4: Copied-files fix (H-1204)

**Files:**
- Create: `src/control-center/cc-copied-files.c/.h`; `tests/test-copied-files.c`; fixture `copied_files.json`

**Interfaces:**
- Produces: `gboolean cc_copied_files_fixed_list (const guchar *data, gsize len, char **action, char ***uris);`
  `GBytes *cc_copied_files_bytes (const char *action, char **uris);` `char *cc_copied_files_paths (char **uris);`
  `GObject *cc_copied_files_fix_new (void);` (watches the CLIPBOARD as `CopiedFilesFix` does).

- [ ] Steps: fixture from `test_xfce_copied_files.py` cases (CRLF lists, cut/copy, file:// with spaces, empty) →
  failing test → port → PASS (+asan) → commit `[build] Control Center in C: copied files paste in Nemo`.

### Task 5: Widgets and the card popup

**Files:**
- Create: `src/control-center/cc-widgets.c/.h`, `cc-popupbase.c/.h`; `tests/test-widgets.c`

**Interfaces:**
- Produces:
  - `GtkWidget *cc_tile_new (const char *const *icon_names, const char *title, const char *subtitle,
    GCallback on_click, GCallback on_more /* NULL: plain tile */, gpointer data);` `cc_tile_set_subtitle`,
    `cc_tile_set_active`, `cc_tile_set_loading`, `cc_tile_set_enabled`, `cc_tile_set_icon_names`
    (CSS classes and sizes as `widgets.py`: TILE_WIDTH 130, TILE_HEIGHT 44)
  - `GtkWidget *cc_slider_row_new (const char *icon, const char *name, void (*on_change) (double, gpointer),
    gpointer data, GCallback on_more);` `cc_slider_row_set_value` (ignored while the user drags),
    `cc_slider_row_set_icon_name`, `cc_slider_row_set_enabled`
  - `GtkWidget *cc_pill_new (GCallback on_click, gpointer data);` `cc_pill_set (const char *icon, const char *text)`
  - `GtkWidget *cc_inline_card_new (GCallback on_close, gpointer data);` `cc_inline_card_set_heading`,
    `cc_inline_card_clear`, `cc_inline_card_append`
  - `GtkWidget *cc_list_row (const char *lead, const char *text, const char *trail, GCallback on_click, gpointer
    data);` `cc_step_chooser`, `cc_empty_text`, `cc_separator`, `cc_round_button`
  - `CcCardPopup` (GtkWindow subclass): `cc_card_popup_new (const char *title)`, `cc_card_popup_toggle (CcCardPopup *,
    const GdkRectangle *anchor, guint32 time)`, `cc_card_popup_show`, `cc_card_popup_hide`, virtual
    `int (*left) (CcCardPopup *, const GdkRectangle *area, int width)`; seat grab with retry; Escape and clicks
    outside close; XF86AudioRaiseVolume/LowerVolume/Mute/MicMute run `caramos-volume up|down|mute|mic-mute` through
    `cc_spawn`.
  - `void cc_style_load (const char *accent, const char *trough);` (screen providers for `reset.css` at
    APPLICATION−1 and `style.css` with the `@define-color cc_accent/cc_accent_hover/cc_trough` header at
    APPLICATION, as `App.load_style`)

- [ ] **Step 1: Write `test-widgets.c`** (skips without `DISPLAY`; `make check` runs it under `xvfb-run -a`):
  `test_tile_classes` (active/loading/enabled toggle the same CSS classes as Python), `test_slider_ignores_set_while_dragging`,
  `test_tile_long_subtitle_keeps_width` (40-char Vietnamese subtitle; card allocation stays 362),
  `test_popup_left_clamps_to_edge` (EDGE 4), `test_sound_keys_forwarded` (each key → recorded argv). Run → FAIL.
- [ ] **Step 2: Implement** `cc-widgets.c`, `cc-popupbase.c` from `widgets.py`, `popupbase.py`.
- [ ] **Step 3: Run** → PASS (+asan).
- [ ] **Step 4: Commit** `[build] Control Center in C: widgets and card popup`.

### Task 6: xfconf and GSettings backends

**Files:**
- Create: `cc-appearance.c/.h`, `cc-notifications.c/.h`, `cc-taskbar.c/.h`, `cc-panelclock.c/.h`,
  `cc-event-sounds.c/.h`; extend `tests/test-backends-dbus.c`

**Interfaces:**
- Produces GObjects with signal `changed`: `CcAppearance` (`available`, `gtk_theme`, `is_dark`, `set_dark`,
  `volume_step`, `set_volume_step`, `has_volume_step`, `accent_choice`, `accent_color`, `accent_for_mode`,
  `set_accent`; ACCENTS table as `appearance.py`), `CcNotifications` (`available`, `quiet`, `set_quiet`),
  `CcTaskbar` (`alignment`, `set_alignment`), `CcPanelClock` (`shown`), `CcEventSounds` (applies `/Gtk/Modules`).
- Consumes: `cc_mix`, `cc_trough_for_theme`, `cc_accent_for_theme`, `cc_modules_for`, `cc_taskbar_*`,
  `cc_xfce_clock_shown` (Task 3).

- [ ] Steps: test `test_backends_without_xfconfd` (private `GTestDBus`, no xfconfd: `available == FALSE`, no
  criticals) and `test_appearance_set_dark_writes` (with a fake xfconfd? if not practical, the VM check in Task 12
  covers it; note which) → implement from the Python files (set_dark writes xsettings, xfwm4, portal and wallpaper
  exactly as `Appearance.set_dark`) → PASS → commit `[build] Control Center in C: appearance, notifications,
  taskbar, panel clock, event sounds`.

### Task 7: System bus backends: power, Bluetooth, session

**Files:**
- Create: `cc-power.c/.h` (`CcBatteryBackend`, `CcProfilesBackend`), `cc-bluetooth.c/.h`, `cc-session.c/.h`

**Interfaces:**
- Produces: `CcBatteryBackend` (`battery` → `const CcBattery *`), `CcProfilesBackend` (`state`, `set_profile`;
  PROFILE_ORDER, PROFILE_SERVICES, ERROR_SECONDS 4), `CcBluetoothBackend` (`state`, `set_powered`, `set_discovering`,
  `toggle_device`; CHANGE_DELAY_MS 250, LIST_LIMIT 5), `cc_session_read_state_async`, `cc_session_run (const char
  *action)` (ACTIONS and CONFIRM as `session.py`).
- [ ] Steps: test with `GTestDBus` and no services (`available == FALSE`, no criticals), and with a tiny fake UPower
  display device exported by the test (percentage 42, state discharging → `battery_text` fixture value) → implement
  → PASS (+asan) → commit `[build] Control Center in C: battery, power mode, Bluetooth, session`.

### Task 8: Sound and network

**Files:**
- Create: `cc-audio.c/.h`, `cc-network.c/.h`

**Interfaces:**
- Produces: `CcAudioBackend` (`state` → `CcAudioState { gboolean available; GPtrArray *outputs, *inputs; }` of
  `CcAudioDevice { char *name, *description; double volume; gboolean muted, is_default; }`, `cc_audio_state_device
  (state, "output"|"input")`, `set_volume`, `toggle_mute`, `set_default`, `refresh`), on libpulse with the GLib main
  loop: one context, `pa_context_subscribe` for sink/source/server, refresh coalesced by REFRESH_DELAY_MS 120,
  reconnect every RESUBSCRIBE_SECONDS 3 after the server goes away. Monitors are skipped as `is_monitor`; volume is the
  channel average / 65536.
- `CcNetworkBackend` (`state`, `set_wifi_enabled`, `request_scan`, `activate_wifi`) on `nm_client_new_async`,
  CHANGE_DELAY_MS 150; `CcVpnBackend` (`profiles`, `set_active`) keeping the Python's `nmcli` calls through
  `cc_run_async`.
- [ ] Steps: tests `test_audio_without_server` (`PULSE_SERVER=unix:/nonexistent`: `available == FALSE`, reconnect
  timer armed, no criticals) and `test_network_without_nm` (private bus: `available == FALSE`) → implement → PASS
  (+asan) → commit `[build] Control Center in C: sound through libpulse, network through libnm`.

### Task 9: Brightness, DDC, drives, Night Light, tray icons

**Files:**
- Create: `cc-brightness.c/.h`, `cc-ddc.c/.h`, `cc-drives.c/.h`, `cc-nightlight.c/.h`, `cc-tray-icons.c/.h`

**Interfaces:**
- Produces: `CcBrightness` (`available`, `read_async`, `set`; HELPER `/usr/sbin/xfpm-power-backlight-helper`
  through `pkexec`), `CcDdc` (`available`, `busy`, `read_async`, `set`; HELPER
  `/usr/share/caramos-ota/control-center/caramos-ddc`), `CcDrivesBackend` (`drives`, `open`, `remove`; signals
  `writing (char *name)`, `removed (char *name, gboolean ok, char *error)`), `CcNightLight` (`enabled`,
  `set_enabled`, `apply`; XRandR gamma with `cc_white_point (4500)`; test hook `cc_nightlight_set_gamma_hook`),
  `CcTrayIcons` (runs `caramos-tray-refresh <colour>` after the XSETTINGS theme settles).
- [ ] Steps: tests `test_night_light_reapplied_on_monitors_changed` (Xvfb, hook counts calls after emitting
  `monitors-changed`), `test_drive_name` covered by Task 3, `test_tray_refresh_debounced` (two theme changes within
  the settle time → one run through the spawn hook) → implement → PASS → commit `[build] Control Center in C:
  brightness, DDC, drives, Night Light, tray icons`.

### Task 10: The panel: clock, calendar, indicator, popup, OSD, D-Bus

**Files:**
- Create: `cc-backends.c/.h`, `cc-clock.c/.h`, `cc-calendar.c/.h`, `cc-indicator.c/.h`, `cc-popup.c/.h`, `cc-osd.c/.h`,
  `cc-dbus.c/.h`; Modify: `cc-plugin.c`; Create: `tests/test-plugin.c`

**Interfaces:**
- Consumes everything above.
- Produces: `CcBackends *cc_backends_new (void)`, `void cc_backends_free (CcBackends *)`; `cc_dbus_own (GActionGroup
  *actions)` returning the owner id; the plugin's box: clock (hidden while `CcPanelClock` says Xfce's clock is on a
  panel; GtkButton named as Xfce's clock so `panel-islands.css` styles it) then indicator (icons network, VPN,
  microphone, volume, battery as `indicator.py`; scroll runs `caramos-volume up|down`).
- `osd` action: refresh audio, then follow changes for 1 s (OSD_FOLLOW_US 1000000) and show `CcOsd` with the
  device's icon/level, as `App._on_osd`/`_follow_osd`. `toggle` action: hide calendar, toggle the popup at the
  indicator.
- The popup is built from `popup.py` section by section (header, drives, sliders, rows of tiles, inline cards,
  power menu with confirmation for restart/shutdown/logout).
- [ ] **Step 1: Write `test-plugin.c`** (Xvfb, private session bus, panel-less: construct the box through the same
  function `cc-plugin.c` uses, `cc_control_center_new (void)`): `test_construct_twice_frees_all`,
  `test_osd_action_shows_osd` (activate `osd` "output" over D-Bus → OSD window visible, hidden after 1.5 s),
  `test_toggle_action_opens_popup`, `test_clock_hidden_when_xfce_clock` (fake layout). Run → FAIL.
- [ ] **Step 2: Implement** the files; `cc-plugin.c` packs `cc_control_center_new ()` into the plugin and frees it in
  `free-data`.
- [ ] **Step 3: Run** `make check` (+asan) → PASS. Build the .deb.
- [ ] **Step 4: Commit** `[build] Control Center in C: clock, calendar, indicator, popup, OSD`.

### Task 11: Package 2.0.0 and caramos-ota test fallout

**Files:**
- Modify: `debian/changelog` (2.0.0, `UNRELEASED`), `debian/control` description (the Control Center is in the
  plugin), `README.md`; caramos-ota tests that read the plugin's files (`test_show_desktop.py`,
  `test_xfce_plugins_in_panel.py`, `test_xfce_panel_islands.py`) only where they assert the old launcher.
- [ ] Steps: caramos-ota full suite (`PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s
  tests`) → fix only assertions about the deleted XEmbed file → `make deb` in ubuntu:24.04 (runs `make check`), and
  the Launchpad-like source build (`dpkg-buildpackage -S`, then build as a user with `HOME=/sbuild-nonexistent
  LC_ALL=C.UTF-8`, no DISPLAY) → PASS → commit `[build] xfce4-caramos-plugin 2.0.0: the Control Center in C`.

### Task 12: VM checks, measurements, the owner's VM, PR

**Files:**
- Create: `/home/dungleviet/caramos-dev/vmcc/` scripts (copied into the VM with `vm-dev.sh run`; no sudo/apt/curl on
  the ssh line)

- [ ] **Step 1: Side-by-side screenshots** on caramxfce1.5.4b (VM lock; snapshot before, revert after): Python 1.1.1
  vs C 2.0.0, light and dark, every tile and inline card, the calendar, the OSD; 1366x768 and 1920x1080. Differences
  are fixed or listed in the PR.
- [ ] **Step 2: Behaviour**: sound keys with and without the popup open; Wi-Fi join (fake Wi-Fi recipe from memory
  `wifi-password-lotus-preedit`); USB Safely remove; Night Light on, then a monitor change; `xfce4-panel -r`;
  `kill -SEGV` of the panel (restarts with everything); dark mode tile; accent colour; taskbar left/centre.
- [ ] **Step 3: Memory**: 3 reboots each, MemTotal−MemAvailable and the panel's PSS, Python vs C, popup never opened /
  opened and closed.
- [ ] **Step 4: The owner's VM**: clone caramxfce1.5.4 at `first-login` into `caramxfce-cc` (virt-clone, never touching
  the mkt VMs), install the test .deb, log out and in, snapshot `cc-c-test`; tell the owner how to open it in
  virt-manager.
- [ ] **Step 5: PR** (branch `xfce-control-center-c`): body starts "## Tóm tắt (tiếng Việt)", screenshots pinned on
  `pr-screenshots`, the numbers, the list of differences; all checks green; gated merge only after the owner has
  tested on the VM. No PPA upload.
