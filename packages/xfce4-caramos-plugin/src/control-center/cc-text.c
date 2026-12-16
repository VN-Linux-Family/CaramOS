/*
 * CaramOS Control Center for the Xfce panel: text and choice functions.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <json-glib/json-glib.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "cc-i18n.h"
#include "cc-lunar.h"
#include "cc-text.h"

/* Python's round() goes to the nearest even number at a half, as the default rounding mode of nearbyint() does. */
#define ROUND(x) ((int) nearbyint (x))

/* ---- audio ---- */

const char *
cc_volume_icon (double volume, gboolean muted, gboolean microphone)
{
  if (microphone)
    {
      if (muted || volume <= 0)
        return "microphone-sensitivity-muted-symbolic";
      if (volume < 0.34)
        return "microphone-sensitivity-low-symbolic";
      return volume < 0.67 ? "microphone-sensitivity-medium-symbolic" : "microphone-sensitivity-high-symbolic";
    }
  if (muted || volume <= 0)
    return "audio-volume-muted-symbolic";
  if (volume < 0.34)
    return "audio-volume-low-symbolic";
  return volume < 0.67 ? "audio-volume-medium-symbolic" : "audio-volume-high-symbolic";
}

char *
cc_percent_text (double fraction)
{
  return g_strdup_printf ("%d%%", ROUND (MAX (0.0, MIN (fraction, 1.0)) * 100));
}

/* ---- network ---- */

const char *
cc_device_state_text (guint state)
{
  switch (state)
    {
    case 10:
      return _("Unmanaged");
    case 20:
      return _("Unavailable");
    case 30:
      return _("Disconnected");
    case 40:
      return _("Preparing");
    case 50:
      return _("Configuring");
    case 60:
      return _("Authentication required");
    case 70:
      return _("Getting network address");
    case 80:
      return _("Checking connection");
    case 90:
      return _("Finishing");
    case 100:
      return _("Connected");
    case 110:
      return _("Disconnecting");
    case 120:
      return _("Connection failed");
    default:
      return _("Unknown");
    }
}

const char *
cc_connectivity_text (guint connectivity)
{
  switch (connectivity)
    {
    case 1:
      return _("No network");
    case 2:
      return _("Local network only");
    case 3:
      return _("Network sign-in required");
    case 4:
      return _("Internet access");
    default:
      return _("Unknown");
    }
}

const char *
cc_wifi_signal_icon (int strength, gboolean secure)
{
  if (strength >= 75)
    return secure ? "network-wireless-signal-excellent-secure-symbolic" : "network-wireless-signal-excellent-symbolic";
  if (strength >= 55)
    return secure ? "network-wireless-signal-good-secure-symbolic" : "network-wireless-signal-good-symbolic";
  if (strength >= 35)
    return secure ? "network-wireless-signal-ok-secure-symbolic" : "network-wireless-signal-ok-symbolic";
  return secure ? "network-wireless-signal-weak-secure-symbolic" : "network-wireless-signal-weak-symbolic";
}

CcWiredDevice *
cc_wired_device_new (void)
{
  CcWiredDevice *device = g_new0 (CcWiredDevice, 1);

  device->iface = g_strdup ("");
  device->connection = g_strdup ("");
  device->address = g_strdup ("");
  device->gateway = g_strdup ("");
  device->dns = g_new0 (char *, 1);
  return device;
}

void
cc_wired_device_free (CcWiredDevice *device)
{
  if (device == NULL)
    return;
  g_free (device->iface);
  g_free (device->connection);
  g_free (device->address);
  g_free (device->gateway);
  g_strfreev (device->dns);
  g_free (device);
}

CcWifiNetwork *
cc_wifi_network_new (void)
{
  CcWifiNetwork *network = g_new0 (CcWifiNetwork, 1);

  network->ssid = g_strdup ("");
  network->connections = g_ptr_array_new_with_free_func (g_object_unref);
  return network;
}

void
cc_wifi_network_free (CcWifiNetwork *network)
{
  if (network == NULL)
    return;
  g_free (network->ssid);
  g_clear_object (&network->best_ap);
  g_ptr_array_unref (network->connections);
  g_free (network);
}

CcNetworkState *
cc_network_state_new (void)
{
  CcNetworkState *state = g_new0 (CcNetworkState, 1);

  state->primary_type = g_strdup ("");
  state->primary_iface = g_strdup ("");
  state->wired = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_wired_device_free);
  state->wifi_hardware_enabled = TRUE;
  state->wifi_networks = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_wifi_network_free);
  return state;
}

void
cc_network_state_free (CcNetworkState *state)
{
  if (state == NULL)
    return;
  g_free (state->primary_type);
  g_free (state->primary_iface);
  g_ptr_array_unref (state->wired);
  g_ptr_array_unref (state->wifi_networks);
  g_free (state);
}

char *
cc_network_text (const CcNetworkState *state)
{
  const char *kind = state->primary_type;

  if (kind == NULL || *kind == '\0')
    return g_strdup (_("No network"));
  if (strcmp (kind, "wifi") == 0)
    {
      const CcWifiNetwork *active = NULL;

      for (guint i = 0; i < state->wifi_networks->len; i++)
        {
          const CcWifiNetwork *network = g_ptr_array_index (state->wifi_networks, i);

          if (network->active)
            {
              active = network;
              break;
            }
        }
      return g_strdup_printf (_("%s: %s"), _("Wi‑Fi"), active != NULL ? active->ssid : cc_connectivity_text (state->connectivity));
    }
  if (strcmp (kind, "ethernet") == 0)
    return g_strdup_printf (_("%s: %s"), _("Wired network"), cc_connectivity_text (state->connectivity));
  return g_strdup (cc_connectivity_text (state->connectivity));
}

void
cc_vpn_profile_free (CcVpnProfile *profile)
{
  if (profile == NULL)
    return;
  g_free (profile->uuid);
  g_free (profile->name);
  g_free (profile->kind);
  g_free (profile);
}

char **
cc_split_nmcli (const char *line)
{
  GPtrArray *fields = g_ptr_array_new ();
  GString *current = g_string_new (NULL);
  gboolean escaped = FALSE;

  /* Bytes are enough: the separator and the escape are ASCII, which no UTF-8 sequence contains. */
  for (const char *p = line; *p != '\0'; p++)
    {
      if (escaped)
        {
          g_string_append_c (current, *p);
          escaped = FALSE;
        }
      else if (*p == '\\')
        escaped = TRUE;
      else if (*p == ':')
        {
          g_ptr_array_add (fields, g_string_free (current, FALSE));
          current = g_string_new (NULL);
        }
      else
        g_string_append_c (current, *p);
    }
  g_ptr_array_add (fields, g_string_free (current, FALSE));
  g_ptr_array_add (fields, NULL);
  return (char **) g_ptr_array_free (fields, FALSE);
}

/* The lines of TEXT as Python's splitlines() cuts them (the ASCII boundaries), without empty ones; g_strfreev. */
static char **
split_lines (const char *text)
{
  GPtrArray *lines = g_ptr_array_new ();
  const char *start = text;

  for (const char *p = text;; p++)
    {
      if (*p == '\0' || *p == '\n' || *p == '\r' || *p == '\v' || *p == '\f' || (*p >= 0x1c && *p <= 0x1e))
        {
          if (p > start)
            g_ptr_array_add (lines, g_strndup (start, p - start));
          start = p + 1;
          if (*p == '\0')
            break;
        }
    }
  g_ptr_array_add (lines, NULL);
  return (char **) g_ptr_array_free (lines, FALSE);
}

/* "vpn" or "wireguard" in any case, as the lower-case word; else NULL. */
static const char *
vpn_kind (const char *value)
{
  if (g_ascii_strcasecmp (value, "vpn") == 0)
    return "vpn";
  if (g_ascii_strcasecmp (value, "wireguard") == 0)
    return "wireguard";
  return NULL;
}

GPtrArray *
cc_parse_vpn_profiles (const char *saved, const char *active)
{
  GPtrArray *profiles = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_vpn_profile_free);
  GHashTable *active_uuids = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, NULL);
  char **lines = split_lines (active != NULL ? active : "");

  for (char **line = lines; *line != NULL; line++)
    {
      char **fields = cc_split_nmcli (*line);

      if (g_strv_length (fields) >= 3 && vpn_kind (fields[2]) != NULL)
        g_hash_table_add (active_uuids, g_strdup (fields[0]));
      g_strfreev (fields);
    }
  g_strfreev (lines);
  lines = split_lines (saved != NULL ? saved : "");
  for (char **line = lines; *line != NULL; line++)
    {
      char **fields = cc_split_nmcli (*line);

      if (g_strv_length (fields) >= 3 && fields[0][0] != '\0' && vpn_kind (fields[2]) != NULL)
        {
          CcVpnProfile *profile = g_new0 (CcVpnProfile, 1);

          profile->uuid = g_strdup (fields[0]);
          profile->name = g_strdup (fields[1][0] != '\0' ? fields[1] : _("VPN"));
          profile->kind = g_strdup (vpn_kind (fields[2]));
          profile->active = g_hash_table_contains (active_uuids, fields[0]);
          g_ptr_array_add (profiles, profile);
        }
      g_strfreev (fields);
    }
  g_strfreev (lines);
  g_hash_table_unref (active_uuids);
  return profiles;
}

/* ---- power ---- */

CcBattery *
cc_battery_new (void)
{
  CcBattery *battery = g_new0 (CcBattery, 1);

  battery->icon = g_strdup ("battery-full-symbolic");
  return battery;
}

void
cc_battery_free (CcBattery *battery)
{
  if (battery == NULL)
    return;
  g_free (battery->icon);
  g_free (battery);
}

const char *
cc_profile_label (const char *profile)
{
  if (strcmp (profile, "performance") == 0)
    return _("Performance");
  if (strcmp (profile, "balanced") == 0)
    return _("Balanced");
  if (strcmp (profile, "power-saver") == 0)
    return _("Power saver");
  return profile;
}

char *
cc_estimate_text (gint64 seconds)
{
  gint64 minutes, hours;

  if (seconds < 60)
    return g_strdup ("");
  minutes = (gint64) nearbyint (seconds / 60.0);
  hours = minutes / 60;
  if (hours > 0)
    return g_strdup_printf (_("%dh %dm"), (int) hours, (int) (minutes % 60));
  return g_strdup_printf (_("%dm"), (int) minutes);
}

char *
cc_battery_text (const CcBattery *battery)
{
  char *estimate = cc_estimate_text (battery->seconds);
  char *text;

  if (*estimate != '\0')
    text = g_strdup_printf ("%d%% · %s", ROUND (battery->percentage), estimate);
  else
    text = g_strdup_printf ("%d%%", ROUND (battery->percentage));
  g_free (estimate);
  return text;
}

/* ---- appearance ---- */

static gboolean
parse_color (const char *color, int rgb[3])
{
  if (color == NULL || color[0] != '#' || strlen (color) < 7)
    return FALSE;
  for (int i = 0; i < 3; i++)
    {
      char pair[3] = { color[1 + 2 * i], color[2 + 2 * i], '\0' };
      char *end;

      rgb[i] = (int) strtol (pair, &end, 16);
      if (*end != '\0' || !g_ascii_isxdigit (pair[0]) || !g_ascii_isxdigit (pair[1]))
        return FALSE;
    }
  return TRUE;
}

char *
cc_mix (const char *color, const char *other, double amount)
{
  int a[3], b[3], mixed[3];

  if (!parse_color (color, a) || !parse_color (other, b))
    return NULL;
  for (int i = 0; i < 3; i++)
    mixed[i] = CLAMP (ROUND (a[i] + (b[i] - a[i]) * amount), 0, 255);
  return g_strdup_printf ("#%02x%02x%02x", mixed[0], mixed[1], mixed[2]);
}

/* The part of a slider not filled yet, in light mode: Cinnamon-Delight's own colour, the one the Cinnamon applet
 * shows with it. A look's theme (MacTahoe, Fluent, Ambiance...) gets a neutral grey, as the volume OSD's. */
#define DELIGHT_TROUGH "#a39394"
#define NEUTRAL_TROUGH "rgba(0, 0, 0, 0.16)"

static gboolean
is_delight (const char *gtk_theme)
{
  return g_ascii_strncasecmp (gtk_theme, "cinnamon-delight", 16) == 0;
}

const char *
cc_trough_for_theme (const char *gtk_theme)
{
  return is_delight (gtk_theme) ? DELIGHT_TROUGH : NEUTRAL_TROUGH;
}

static const struct
{
  const char *key, *color;
} ACCENTS[] = {
  { "orange", "#f59f22" }, { "blue", "#3584e4" },   { "teal", "#1a9aa0" }, { "green", "#2e9e57" },
  { "purple", "#8c5dd8" }, { "pink", "#d9488b" },   { "red", "#e0353b" },  { "graphite", "#66707c" },
};

static const struct
{
  const char *word, *key;
} ACCENT_WORDS[] = {
  { "aqua", "blue" },     { "blue", "blue" },   { "teal", "teal" },       { "green", "green" },
  { "purple", "purple" }, { "magenta", "purple" }, { "pink", "pink" },    { "red", "red" },
  { "grey", "graphite" }, { "gray", "graphite" }, { "orange", "orange" }, { "yellow", "orange" },
  { "sand", "orange" },   { "brown", "orange" },
};

static const char *
accent_color (const char *key)
{
  for (guint i = 0; i < G_N_ELEMENTS (ACCENTS); i++)
    if (strcmp (ACCENTS[i].key, key) == 0)
      return ACCENTS[i].color;
  return ACCENTS[0].color;
}

/* "mint-x", "mint-y-dark", "mint-l-darker": Mint's own themes, which carry no colour word (the regex
 * ^mint-[xyl](-dark(er)?)?$ of the Python code). */
static gboolean
is_plain_mint (const char *name)
{
  if (strncmp (name, "mint-", 5) != 0 || (name[5] != 'x' && name[5] != 'y' && name[5] != 'l'))
    return FALSE;
  return name[6] == '\0' || strcmp (name + 6, "-dark") == 0 || strcmp (name + 6, "-darker") == 0;
}

const char *
cc_accent_for_theme (const char *gtk_theme)
{
  char *name = g_ascii_strdown (gtk_theme, -1);
  const char *key = NULL;
  const char *color;

  if (g_str_has_prefix (name, "cinnamon-delight"))
    key = "orange";
  /* The new CaramOS look's themes: its quick settings are green. */
  else if (g_str_has_prefix (name, "caramos-light") || g_str_has_prefix (name, "caramos-dark"))
    key = "green";
  else
    {
      for (guint i = 0; i < G_N_ELEMENTS (ACCENT_WORDS) && key == NULL; i++)
        if (strstr (name, ACCENT_WORDS[i].word) != NULL)
          key = ACCENT_WORDS[i].key;
      if (key == NULL)
        key = is_plain_mint (name) ? "green" : g_str_has_prefix (name, "adwaita") ? "blue" : "orange";
    }
  color = accent_color (key);
  g_free (name);
  return color;
}

/* ---- night light ---- */

static void
blackbody (int kelvin, double rgb[3])
{
  double t = kelvin / 100.0;
  double red = t <= 66 ? 255.0 : 329.698727446 * pow (t - 60, -0.1332047592);
  double green = t <= 66 ? 99.4708025861 * log (t) - 161.1195681661 : 288.1221695283 * pow (t - 60, -0.0755148492);
  double blue = t >= 66 ? 255.0 : t <= 19 ? 0.0 : 138.5177312231 * log (t - 10) - 305.0447927307;
  double channels[3] = { red, green, blue };

  for (int i = 0; i < 3; i++)
    rgb[i] = MIN (MAX (channels[i], 0.0), 255.0) / 255;
}

void
cc_white_point (int kelvin, double rgb[3])
{
  double warm[3], white[3];

  blackbody (kelvin, warm);
  blackbody (6500, white);
  for (int i = 0; i < 3; i++)
    rgb[i] = white[i] != 0 ? MIN (warm[i] / white[i], 1.0) : 1.0;
}

/* ---- event sounds ---- */

#define CANBERRA_MODULE "canberra-gtk-module"

char *
cc_modules_for (const char *modules, gboolean sounds)
{
  char **names = g_strsplit (modules, ":", -1);
  GPtrArray *kept = g_ptr_array_new ();
  char *joined;

  for (char **name = names; *name != NULL; name++)
    if (**name != '\0' && strcmp (*name, CANBERRA_MODULE) != 0)
      g_ptr_array_add (kept, *name);
  if (sounds)
    g_ptr_array_add (kept, (char *) CANBERRA_MODULE);
  g_ptr_array_add (kept, NULL);
  joined = g_strjoinv (":", (char **) kept->pdata);
  g_ptr_array_free (kept, TRUE);
  g_strfreev (names);
  return joined;
}

/* ---- taskbar and the panel's clock ---- */

#define MENU_PANEL 1
#define DOCK_PANEL 2
#define MENU "whiskermenu"
#define DOCK "docklike"
#define CLOCK "clock"

CcPanelLayout *
cc_panel_layout_new (void)
{
  CcPanelLayout *layout = g_new0 (CcPanelLayout, 1);

  layout->panels = g_array_new (FALSE, FALSE, sizeof (int));
  layout->plugin_ids = g_hash_table_new_full (g_direct_hash, g_direct_equal, NULL, (GDestroyNotify) g_array_unref);
  layout->names = g_hash_table_new_full (g_direct_hash, g_direct_equal, NULL, g_free);
  return layout;
}

void
cc_panel_layout_free (CcPanelLayout *layout)
{
  if (layout == NULL)
    return;
  g_array_unref (layout->panels);
  g_hash_table_unref (layout->plugin_ids);
  g_hash_table_unref (layout->names);
  g_free (layout);
}

void
cc_panel_value_free (CcPanelValue *value)
{
  if (value == NULL)
    return;
  g_free (value->property);
  g_array_unref (value->ints);
  g_free (value);
}

static GArray *
ids_of (const CcPanelLayout *layout, int panel)
{
  return g_hash_table_lookup (layout->plugin_ids, GINT_TO_POINTER (panel));
}

static gboolean
is_named (const CcPanelLayout *layout, int plugin, const char *name)
{
  const char *found = g_hash_table_lookup (layout->names, GINT_TO_POINTER (plugin));

  return found != NULL && strcmp (found, name) == 0;
}

static gboolean
has_panel (const CcPanelLayout *layout, int panel)
{
  for (guint i = 0; i < layout->panels->len; i++)
    if (g_array_index (layout->panels, int, i) == panel)
      return TRUE;
  return FALSE;
}

/* How many plugins of PANEL are named NAME, and the first of them (-1 when none). */
static guint
count_named (const CcPanelLayout *layout, int panel, const char *name, int *first)
{
  GArray *ids = ids_of (layout, panel);
  guint count = 0;

  *first = -1;
  for (guint i = 0; ids != NULL && i < ids->len; i++)
    {
      int plugin = g_array_index (ids, int, i);

      if (is_named (layout, plugin, name))
        {
          if (count++ == 0)
            *first = plugin;
        }
    }
  return count;
}

const char *
cc_taskbar_alignment (const CcPanelLayout *layout)
{
  int menu, dock_left, dock_centre;
  guint docks_left, docks_centre;

  if (!has_panel (layout, MENU_PANEL) || count_named (layout, MENU_PANEL, MENU, &menu) == 0)
    return NULL;
  docks_left = count_named (layout, MENU_PANEL, DOCK, &dock_left);
  docks_centre = count_named (layout, DOCK_PANEL, DOCK, &dock_centre);
  if (has_panel (layout, DOCK_PANEL) && docks_centre > 0 && docks_left == 0)
    return CC_TASKBAR_CENTER;
  if (!has_panel (layout, DOCK_PANEL) && docks_left == 1)
    return CC_TASKBAR_LEFT;
  return NULL;
}

static CcPanelValue *
panel_value (const char *property)
{
  CcPanelValue *value = g_new0 (CcPanelValue, 1);

  value->property = g_strdup (property);
  value->ints = g_array_new (FALSE, FALSE, sizeof (int));
  return value;
}

static CcPanelValue *
plugin_ids_value (int panel)
{
  char *property = g_strdup_printf ("/panels/panel-%d/plugin-ids", panel);
  CcPanelValue *value = panel_value (property);

  g_free (property);
  return value;
}

static void
append_int (GArray *array, int value)
{
  g_array_append_val (array, value);
}

GPtrArray *
cc_taskbar_plan (const CcPanelLayout *layout, const char *wanted)
{
  const char *current = cc_taskbar_alignment (layout);
  GPtrArray *plan;
  CcPanelValue *panels, *menu_value;
  GArray *menu_ids = ids_of (layout, MENU_PANEL);
  int dock;

  if (current == NULL || wanted == NULL
      || (strcmp (wanted, CC_TASKBAR_CENTER) != 0 && strcmp (wanted, CC_TASKBAR_LEFT) != 0))
    return NULL;
  plan = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_panel_value_free);
  if (strcmp (current, wanted) == 0)
    return plan;
  panels = panel_value ("/panels");
  menu_value = plugin_ids_value (MENU_PANEL);
  if (strcmp (wanted, CC_TASKBAR_LEFT) == 0)
    {
      /* The dock leaves panel-2, which leaves the list of panels (its settings stay, for Centre), and goes last in the
       * menu's panel. */
      count_named (layout, DOCK_PANEL, DOCK, &dock);
      for (guint i = 0; i < layout->panels->len; i++)
        if (g_array_index (layout->panels, int, i) != DOCK_PANEL)
          append_int (panels->ints, g_array_index (layout->panels, int, i));
      for (guint i = 0; i < menu_ids->len; i++)
        if (g_array_index (menu_ids, int, i) != dock)
          append_int (menu_value->ints, g_array_index (menu_ids, int, i));
      append_int (menu_value->ints, dock);
      g_ptr_array_add (plan, panels);
      g_ptr_array_add (plan, menu_value);
    }
  else
    {
      CcPanelValue *dock_value = plugin_ids_value (DOCK_PANEL);
      guint after = 0;

      count_named (layout, MENU_PANEL, DOCK, &dock);
      /* panel-2 goes back to its place in the list: right after the menu's panel. */
      while (g_array_index (layout->panels, int, after) != MENU_PANEL)
        after++;
      after++;
      for (guint i = 0; i < layout->panels->len; i++)
        {
          if (i == after)
            append_int (panels->ints, DOCK_PANEL);
          append_int (panels->ints, g_array_index (layout->panels, int, i));
        }
      if (after >= layout->panels->len)
        append_int (panels->ints, DOCK_PANEL);
      for (guint i = 0; i < menu_ids->len; i++)
        if (g_array_index (menu_ids, int, i) != dock)
          append_int (menu_value->ints, g_array_index (menu_ids, int, i));
      append_int (dock_value->ints, dock);
      g_ptr_array_add (plan, panels);
      g_ptr_array_add (plan, menu_value);
      g_ptr_array_add (plan, dock_value);
    }
  return plan;
}

gboolean
cc_xfce_clock_shown (const CcPanelLayout *layout)
{
  for (guint i = 0; i < layout->panels->len; i++)
    {
      int first;

      if (count_named (layout, g_array_index (layout->panels, int, i), CLOCK, &first) > 0)
        return TRUE;
    }
  return FALSE;
}

/* ---- drives, DDC, Bluetooth, session ---- */

char *
cc_drive_name (const char *label, char **volume_names)
{
  const char *only = NULL, *first = NULL;
  guint count = 0;

  for (char **name = volume_names; name != NULL && *name != NULL; name++)
    if (**name != '\0')
      {
        if (count++ == 0)
          first = *name;
      }
  if (count == 1)
    only = first;
  if (only != NULL)
    return g_strdup (only);
  if (label != NULL && *label != '\0')
    return g_strdup (label);
  return g_strdup (first != NULL ? first : "");
}

void
cc_ddc_display_free (CcDdcDisplay *display)
{
  if (display == NULL)
    return;
  g_free (display->name);
  g_free (display);
}

/* The member MEMBER of OBJECT when it is a JSON integer (not a boolean, not a float, not text), else FALSE. */
static gboolean
integer_member (JsonObject *object, const char *member, gint64 *value)
{
  JsonNode *node = json_object_get_member (object, member);

  if (node == NULL || json_node_get_node_type (node) != JSON_NODE_VALUE || json_node_get_value_type (node) != G_TYPE_INT64)
    return FALSE;
  *value = json_node_get_int (node);
  return TRUE;
}

GPtrArray *
cc_ddc_displays (const char *json_output)
{
  GPtrArray *shown = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_ddc_display_free);
  JsonParser *parser = json_parser_new ();
  JsonNode *root;

  if (json_output == NULL || *json_output == '\0')
    json_output = "[]";
  if (json_parser_load_from_data (parser, json_output, -1, NULL) && (root = json_parser_get_root (parser)) != NULL
      && JSON_NODE_HOLDS_ARRAY (root))
    {
      JsonArray *found = json_node_get_array (root);

      for (guint i = 0; i < json_array_get_length (found); i++)
        {
          JsonNode *item = json_array_get_element (found, i);
          JsonObject *display;
          gint64 bus, level, top;
          JsonNode *name;
          CcDdcDisplay *entry;

          if (!JSON_NODE_HOLDS_OBJECT (item))
            continue;
          display = json_node_get_object (item);
          if (!integer_member (display, "bus", &bus) || !integer_member (display, "brightness", &level)
              || !integer_member (display, "max", &top))
            continue;
          if (bus < 0 || bus > G_MAXINT || top <= 0 || top > G_MAXINT || level < 0 || level > top)
            continue;
          entry = g_new0 (CcDdcDisplay, 1);
          name = json_object_get_member (display, "name");
          entry->bus = (int) bus;
          entry->name = g_strdup (name != NULL && json_node_get_node_type (name) == JSON_NODE_VALUE
                                          && json_node_get_value_type (name) == G_TYPE_STRING
                                      ? json_node_get_string (name)
                                      : "");
          entry->fraction = (double) level / (double) top;
          entry->max = (int) top;
          g_ptr_array_add (shown, entry);
        }
    }
  g_object_unref (parser);
  return shown;
}

CcBluetoothDevice *
cc_bluetooth_device_new (void)
{
  CcBluetoothDevice *device = g_new0 (CcBluetoothDevice, 1);

  device->path = g_strdup ("");
  device->name = g_strdup ("");
  device->battery = -1;
  return device;
}

void
cc_bluetooth_device_free (CcBluetoothDevice *device)
{
  if (device == NULL)
    return;
  g_free (device->path);
  g_free (device->name);
  g_free (device);
}

/* Connected first, then paired, then by name without regard to case. The sort is stable, so equal ones keep their
 * order. */
static int
compare_devices (gconstpointer a, gconstpointer b, gpointer unused)
{
  const CcBluetoothDevice *x = *(CcBluetoothDevice *const *) a;
  const CcBluetoothDevice *y = *(CcBluetoothDevice *const *) b;
  char *lower_x, *lower_y;
  int result;

  if (x->connected != y->connected)
    return x->connected ? -1 : 1;
  if (x->paired != y->paired)
    return x->paired ? -1 : 1;
  lower_x = g_utf8_strdown (x->name, -1);
  lower_y = g_utf8_strdown (y->name, -1);
  result = strcmp (lower_x, lower_y);
  g_free (lower_x);
  g_free (lower_y);
  return result;
}

GPtrArray *
cc_bluetooth_visible (GPtrArray *devices, gboolean discovering)
{
  GPtrArray *shown = g_ptr_array_new ();

  for (guint i = 0; i < devices->len; i++)
    {
      CcBluetoothDevice *device = g_ptr_array_index (devices, i);

      if (device->connected || device->paired || discovering)
        g_ptr_array_add (shown, device);
    }
  g_ptr_array_sort_with_data (shown, compare_devices, NULL);
  if (shown->len > CC_BLUETOOTH_LIST_LIMIT)
    g_ptr_array_set_size (shown, CC_BLUETOOTH_LIST_LIMIT);
  return shown;
}

gboolean
cc_logind_can (const char *answer)
{
  return answer != NULL && (strcmp (answer, "yes") == 0 || strcmp (answer, "challenge") == 0);
}

/* ---- clock ---- */

static GDate *
date_of (GDateTime *now)
{
  int year, month, day;

  g_date_time_get_ymd (now, &year, &month, &day);
  return g_date_new_dmy (day, month, year);
}

/* Xfce's clock in CaramOS 1.4.0 had "%A %H:%M, %e %B", with a double space before the 1st to the 9th. */
char *
cc_time_label (GDateTime *now, const char *language)
{
  char *text;

  if (cc_lunar_is_vietnamese (language))
    {
      GDate *date = date_of (now);
      char *head = g_date_time_format (now, "%A %H:%M");
      char *tail = cc_vietnamese_day_and_month (date);

      text = g_strdup_printf ("%s, %s", head != NULL ? head : "", tail);
      g_free (head);
      g_free (tail);
      g_date_free (date);
      return text;
    }
  text = g_date_time_format (now, "%A %H:%M, %-d %B");
  return text != NULL ? text : g_strdup ("");
}

char *
cc_long_date (GDateTime *now, const char *language)
{
  char *text;

  if (cc_lunar_is_vietnamese (language))
    {
      GDate *date = date_of (now);
      char *head = g_date_time_format (now, "%A");
      char *tail = cc_vietnamese_date (date);

      text = g_strdup_printf ("%s, %s", head != NULL ? head : "", tail);
      g_free (head);
      g_free (tail);
      g_date_free (date);
      return text;
    }
  text = g_date_time_format (now, "%A %-d %B %Y");
  return text != NULL ? text : g_strdup ("");
}
