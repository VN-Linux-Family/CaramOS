/*
 * CaramOS Control Center for the Xfce panel: text and choice functions.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Pure functions: they read their arguments and return text or a choice, so a unit test runs them without a display.
 * Each is the C form of a function of the Python Control Center (caramos_xfce_cc), whose outputs are the fixtures of
 * tests/fixtures/text.json. Strings are the same gettext msgids as the Python code.
 */

#ifndef CC_TEXT_H
#define CC_TEXT_H

#include <glib-object.h>

/* ---- audio ---- */

/* The symbolic icon of a volume (0 to 1): "audio-volume-low-symbolic" and so on, or "microphone-sensitivity-*" for an
 * input. Static string. */
const char *cc_volume_icon (double volume, gboolean muted, gboolean microphone);

/* A level as people read it, "45%". Free with g_free. */
char *cc_percent_text (double fraction);

/* ---- network ---- */

/* NetworkManager's NMDeviceState and NMConnectivityState in the Cinnamon applet's words (translated). */
const char *cc_device_state_text (guint state);
const char *cc_connectivity_text (guint connectivity);

/* "network-wireless-signal-good-secure-symbolic" and its kin for a strength of 0 to 100. Static string. */
const char *cc_wifi_signal_icon (int strength, gboolean secure);

typedef struct
{
  char *iface;
  guint state;
  char *connection;
  gboolean carrier;
  int speed; /* Mb/s */
  char *address;
  char *gateway;
  GStrv dns; /* NULL-terminated, never NULL */
} CcWiredDevice;

typedef struct
{
  char *ssid;
  int strength;
  gboolean secure, enterprise, active, saved;
  GObject *best_ap;      /* an NMAccessPoint, owned (a reference); NULL when none */
  GPtrArray *connections; /* of GObject (NMConnection), each owned; never NULL */
} CcWifiNetwork;

typedef struct
{
  gboolean available;
  guint connectivity;
  char *primary_type; /* "ethernet", "wifi", another NetworkManager type, or "" when offline */
  char *primary_iface;
  GPtrArray *wired;         /* of CcWiredDevice, never NULL */
  gboolean wifi_available;
  gboolean wifi_hardware_enabled;
  gboolean wifi_enabled;
  gboolean wifi_scanning;
  GPtrArray *wifi_networks; /* of CcWifiNetwork, never NULL */
} CcNetworkState;

/* New values hold the defaults of the Python dataclasses (all empty, wifi_hardware_enabled TRUE). */
CcWiredDevice *cc_wired_device_new (void);
void cc_wired_device_free (CcWiredDevice *device);
CcWifiNetwork *cc_wifi_network_new (void);
void cc_wifi_network_free (CcWifiNetwork *network);
CcNetworkState *cc_network_state_new (void);
void cc_network_state_free (CcNetworkState *state);

/* The network the icon shows, in words: "Wired network: Internet access", "Wi‑Fi: <its name>", "No network". */
char *cc_network_text (const CcNetworkState *state);

typedef struct
{
  char *uuid;
  char *name;
  char *kind; /* "vpn" or "wireguard" */
  gboolean active;
} CcVpnProfile;

void cc_vpn_profile_free (CcVpnProfile *profile);

/* The fields of one `nmcli -t --escape yes` line (':' separates, '\:' and '\\' are escapes). NULL-terminated, free
 * with g_strfreev. */
char **cc_split_nmcli (const char *line);

/* The VPN and WireGuard profiles of `nmcli -t -f UUID,NAME,TYPE connection show` (SAVED) and its `--active` form
 * (ACTIVE). A GPtrArray of CcVpnProfile that frees them. */
GPtrArray *cc_parse_vpn_profiles (const char *saved, const char *active);

/* ---- power ---- */

typedef struct
{
  gboolean present;
  double percentage;
  gboolean charging;
  gint64 seconds; /* to full while charging, to empty otherwise */
  char *icon;     /* "battery-full-symbolic" by default */
  gboolean ups;
} CcBattery;

CcBattery *cc_battery_new (void);
void cc_battery_free (CcBattery *battery);

/* "Performance", "Balanced", "Power saver" (translated); any other profile comes back as it is. */
const char *cc_profile_label (const char *profile);

/* "1h 5m", "42m", or "" when under a minute. */
char *cc_estimate_text (gint64 seconds);

/* "87% · 1h 5m", or "87%". */
char *cc_battery_text (const CcBattery *battery);

/* ---- appearance ---- */

/* The colour between two "#rrggbb" colours (AMOUNT 0 gives COLOR, 1 gives OTHER, in between: 0 to 1); NULL when a
 * colour is not "#rrggbb". */
char *cc_mix (const char *color, const char *other, double amount);

/* The unfilled part of a slider for a GTK theme, and the accent "Follow the theme" gives it ("#rrggbb"). Static
 * strings. */
const char *cc_trough_for_theme (const char *gtk_theme);
const char *cc_accent_for_theme (const char *gtk_theme);

/* ---- night light ---- */

/* The colour of a blackbody of KELVIN, scaled so that 6500 K is white (1, 1, 1). */
void cc_white_point (int kelvin, double rgb[3]);

/* ---- event sounds ---- */

/* The Gtk/Modules value ("a:b") with canberra-gtk-module while SOUNDS is on, without it otherwise. */
char *cc_modules_for (const char *modules, gboolean sounds);

/* ---- taskbar and the panel's clock ---- */

#define CC_TASKBAR_CENTER "center"
#define CC_TASKBAR_LEFT "left"

/* What xfce4-panel's settings say about its panels. */
typedef struct
{
  GArray *panels;           /* of int: the panels in use, in order */
  GHashTable *plugin_ids;   /* panel (GINT_TO_POINTER) -> GArray of int: its plugins; a panel may be missing */
  GHashTable *names;        /* plugin (GINT_TO_POINTER) -> char *: its type ("whiskermenu", "clock"...) */
} CcPanelLayout;

CcPanelLayout *cc_panel_layout_new (void);
void cc_panel_layout_free (CcPanelLayout *layout);

/* "center" or "left" for CaramOS's panels, NULL when they are laid out some other way. Static string. */
const char *cc_taskbar_alignment (const CcPanelLayout *layout);

/* One xfce4-panel value that the plan writes: its property and the integers. */
typedef struct
{
  char *property;
  GArray *ints; /* of int */
} CcPanelValue;

void cc_panel_value_free (CcPanelValue *value);

/* The values that put the dock WANTED ("center" or "left"): a GPtrArray of CcPanelValue, in the order to write them.
 * Empty when the dock is there already. NULL when the panels are not CaramOS's or WANTED is neither. */
GPtrArray *cc_taskbar_plan (const CcPanelLayout *layout, const char *wanted);

/* TRUE when one of the panels in use holds Xfce's clock plugin. */
gboolean cc_xfce_clock_shown (const CcPanelLayout *layout);

/* ---- drives, DDC, Bluetooth, session ---- */

/* The name of a USB drive: its only partition's name, else the drive's label, else the first partition's name.
 * VOLUME_NAMES is NULL-terminated (may be NULL). */
char *cc_drive_name (const char *label, char **volume_names);

typedef struct
{
  int bus;
  char *name;
  double fraction;
  int max;
} CcDdcDisplay;

void cc_ddc_display_free (CcDdcDisplay *display);

/* The monitors of `caramos-ddc list` that a slider can show: a GPtrArray of CcDdcDisplay. */
GPtrArray *cc_ddc_displays (const char *json_output);

#define CC_BLUETOOTH_LIST_LIMIT 5

typedef struct
{
  char *path;
  char *name;
  gboolean connected;
  gboolean paired;
  int battery; /* percent, -1 when unknown */
} CcBluetoothDevice;

CcBluetoothDevice *cc_bluetooth_device_new (void);
void cc_bluetooth_device_free (CcBluetoothDevice *device);

/* Connected, then paired devices (while searching, new devices too), at most CC_BLUETOOTH_LIST_LIMIT. A new
 * GPtrArray of the same CcBluetoothDevice pointers (not owned: free it with g_ptr_array_unref). */
GPtrArray *cc_bluetooth_visible (GPtrArray *devices, gboolean discovering);

/* A logind answer ("yes", "challenge", "no", "na") as a yes or a no. */
gboolean cc_logind_can (const char *answer);

/* ---- clock ---- */

/* The clock's own text, "Thursday 17:33, 10 December"; in Vietnamese (LANGUAGE starts with "vi") the day and month the
 * Vietnamese way. */
char *cc_time_label (GDateTime *now, const char *language);

/* The weekday and the date: "Friday 20 November 2026", in Vietnamese "Thứ sáu, 20 tháng 11 năm 2026". */
char *cc_long_date (GDateTime *now, const char *language);

#endif
