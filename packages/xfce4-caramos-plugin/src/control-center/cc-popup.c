/*
 * CaramOS Control Center for the Xfce panel: the Control Center's popup.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-popup.h. The functions keep the names and the order of popup.py's methods, so the two can be read side by
 * side. List rows remember what they stand for (a device name, a Wi-Fi name, a profile...) as object data, and look it
 * up in the backend's state when clicked: a state is only valid until the backend's next "changed".
 */

#include <gdk/gdkkeysyms.h>
#include <string.h>

#include "cc-i18n.h"
#include "cc-lunar.h"
#include "cc-popup.h"
#include "cc-text.h"
#include "cc-util.h"
#include "cc-weak.h"
#include "cc-widgets.h"
#include "cc-xfconf.h"
#include "../unsaved-work.h"

#define ACCENT_PICKER "/usr/share/caramos-ota/control-center/caramos-accent-picker"
#define ITEM "cc-item" /* the object data of a list row: what it stands for */

typedef void (*FillFunc) (CcPopup *popup);

/* What the Cinnamon applet runs with cinnamon-settings and cinnamon-session-quit, in Xfce (util.py's COMMANDS). */
static const struct
{
  const char *name;
  const char *argv[3];
} COMMANDS[] = {
  { "settings", { "xfce4-settings-manager", NULL } },
  { "soundSettings", { "pavucontrol", NULL } },
  { "networkSettings", { "nm-connection-editor", NULL } },
  { "bluetoothSettings", { "blueman-manager", NULL } },
  { "powerSettings", { "xfce4-power-manager-settings", NULL } },
  { "lock", { "xflock4", NULL } },
  { "switchUser", { "dm-tool", "switch-to-greeter", NULL } },
  { "screenshot", { "flameshot", "gui", NULL } },
  { "accentPicker", { ACCENT_PICKER, NULL } },
  { "customize", { "caramos-customize", NULL } },
};

static const int VOLUME_STEPS[] = { 2, 5, 10 };

/* A slider of an external monitor (ticket H-1183) and the monitor it sets. */
typedef struct
{
  CcPopup *popup;
  CcDdcDisplay display;
} DdcRow;

struct _CcPopup
{
  CcCardPopup parent_instance;

  CcBackends *b;
  GtkWidget *card;
  GtkWidget *inline_card; /* a reference of ours: it is taken out of the card and put back */
  char *inline_kind;
  FillFunc inline_fill;
  GtkWidget *inline_anchor; /* the row the inline card stands under */
  GPtrArray *aside; /* of GtkWidget (not owned): rows that make room for the inline card (make_room) */
  const char *confirming; /* a static action name, "" when not asking */
  gint64 asked_at; /* when that question could be seen first (confirmed) */

  GtkWidget *header, *pill;
  GtkWidget *drives, *drive_rows;
  char *drive_keys; /* the drives listed, as one string of key, name and busy for each */
  GtkWidget *volume, *mic, *brightness;
  GtkWidget *ddc_box;
  GArray *ddc_buses;  /* of int, in the order of ddc_rows */
  GPtrArray *ddc_rows; /* of GtkWidget (not owned) */
  GtkWidget *wired, *wifi, *vpn, *bluetooth, *dark, *night, *power_mode, *accent, *dnd, *taskbar;
  gboolean looks_tile; /* the taskbar slot opens CaramOS Looks (cc_look_installed), as on Cinnamon */
  GtkWidget *network_row, *connections_row, *display_row, *power_row, *notifications_row;
  gboolean tiles_held;   /* each tile has a reference of ours: they leave their rows and come back (cc-tiles) */
  char **tiles;          /* cc-tiles: the ids shown, NULL for all */
  XfconfChannel *channel; /* following PROPERTY_BASE/tiles, NULL otherwise */
  char *tiles_property;
  GtkWidget *quick_date, *quick_lunar; /* the last lines of the new CaramOS look's quick settings */
  int quick; /* the layout in the card: -1 none yet, 0 CaramOS's, 1 the quick settings, 2 Tahoe's (LAYOUT_*) */
  /* The Tahoe layout's glass modules, each a title over its sliders (references of ours: in the card only then). */
  GtkWidget *sound_module, *mic_module, *display_module;
  GtkWidget *header_buttons;

  guint screenshot_id;
  guint bluetooth_loading_id;
  guint appearance_id;
  guint confirm_focus_id;
};

G_DEFINE_FINAL_TYPE (CcPopup, cc_popup, CC_TYPE_CARD_POPUP)

const char *const CC_POPUP_TILE_IDS[] = { "wired", "wifi", "vpn", "bluetooth", "dark", "night-light", "power-mode",
                                          "accent", "dnd", "taskbar", NULL };
#define N_TILES 10
#define N_TILE_ROWS 5

enum
{
  LAYOUT_CARAMOS,
  LAYOUT_QUICK,
  LAYOUT_TAHOE,
};

static void refresh (CcPopup *popup);
static void close_inline (CcPopup *popup);
static void make_room (CcPopup *popup);
static void apply_visibility (CcPopup *popup);
static void apply_look (CcPopup *popup);
static void fill_power (CcPopup *popup);
static void tile_widgets (CcPopup *popup, GtkWidget **tiles);
static void tile_rows (CcPopup *popup, GtkWidget **rows);
static void tahoe_show (CcPopup *popup);
static void stop_following (CcPopup *popup);
static void on_xfconf_gone (gpointer data);

/* ---- small helpers ---- */

static const char *const *
command_argv (const char *name)
{
  for (guint i = 0; i < G_N_ELEMENTS (COMMANDS); i++)
    if (strcmp (COMMANDS[i].name, name) == 0)
      return COMMANDS[i].argv;
  return NULL;
}

/* The screenshot button does what Super+Shift+S does: caramos-screenshot-area (caramos-settings-common) also knows the
 * Flameshot from Flathub, which has no command flameshot. */
#define SCREENSHOT_AREA "caramos-screenshot-area"

static gboolean
spawn_named (const char *name)
{
  const char *const *argv = command_argv (name);

  if (strcmp (name, "screenshot") == 0)
    {
      g_autofree char *area = g_find_program_in_path (SCREENSHOT_AREA);
      const char *mine[] = { area, NULL };

      if (area != NULL)
        return cc_spawn (mine);
    }

  return argv != NULL && cc_spawn (argv);
}

static void
set_accessible_name (GtkWidget *widget, const char *name)
{
  AtkObject *accessible = gtk_widget_get_accessible (widget);

  if (accessible != NULL)
    atk_object_set_name (accessible, name);
}

static GtkWidget *
item_row (const char *lead, const char *text, const char *trail, GCallback on_click, CcPopup *popup,
          const char *item)
{
  GtkWidget *row = cc_list_row (lead, text, trail, on_click, popup);

  g_object_set_data_full (G_OBJECT (row), ITEM, g_strdup (item), g_free);
  return row;
}

static const char *
item_of (GtkWidget *widget)
{
  return g_object_get_data (G_OBJECT (widget), ITEM);
}

static void
append (CcPopup *popup, GtkWidget *widget)
{
  cc_inline_card_append (popup->inline_card, widget);
}

static void
hide_popup (CcPopup *popup)
{
  cc_card_popup_hide (CC_CARD_POPUP (popup));
}

static void
run (CcPopup *popup, const char *command)
{
  hide_popup (popup);
  spawn_named (command);
}

static GPtrArray *
active_vpn_profiles (CcVpnBackend *vpn)
{
  GPtrArray *profiles = cc_vpn_backend_profiles (vpn);
  GPtrArray *active = g_ptr_array_new ();

  for (guint i = 0; profiles != NULL && i < profiles->len; i++)
    if (((CcVpnProfile *) g_ptr_array_index (profiles, i))->active)
      g_ptr_array_add (active, g_ptr_array_index (profiles, i));
  return active;
}

static const CcWifiNetwork *
active_wifi (const CcNetworkState *state)
{
  for (guint i = 0; i < state->wifi_networks->len; i++)
    {
      const CcWifiNetwork *network = g_ptr_array_index (state->wifi_networks, i);

      if (network->active)
        return network;
    }
  return NULL;
}

static const char *
accent_name (const char *key)
{
  static const struct
  {
    const char *key, *name;
  } names[] = {
    { "orange", N_("Orange") }, { "blue", N_("Blue") },     { "teal", N_("Teal") }, { "green", N_("Green") },
    { "purple", N_("Purple") }, { "pink", N_("Pink") },     { "red", N_("Red") },   { "graphite", N_("Graphite") },
  };

  for (guint i = 0; i < G_N_ELEMENTS (names); i++)
    if (strcmp (names[i].key, key) == 0)
      return _(names[i].name);
  return NULL;
}

/* ---- the header's buttons ---- */

static void
on_pill (GtkWidget *widget, gpointer data)
{
  run (data, "powerSettings");
}

static gboolean
take_screenshot (gpointer data)
{
  CcPopup *popup = data;

  popup->screenshot_id = 0;
  spawn_named ("screenshot");
  return G_SOURCE_REMOVE;
}

static void
on_screenshot (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  hide_popup (popup);
  if (popup->screenshot_id != 0)
    g_source_remove (popup->screenshot_id);
  popup->screenshot_id = g_timeout_add (350, take_screenshot, popup);
}

static void
on_settings (GtkWidget *widget, gpointer data)
{
  run (data, "settings");
}

static void
on_lock (GtkWidget *widget, gpointer data)
{
  run (data, "lock");
}

/* ---- the inline card ---- */

static int
window_height (CcPopup *popup)
{
  GtkRequisition size;

  gtk_widget_get_preferred_size (GTK_WIDGET (popup), &size, NULL);
  return size.height;
}

/* What the inline card adds to the window's height. Not measured by hiding it: make_room runs at each word of the battery,
 * the network or the sound while the card is open, and a card that hides for a moment loses the keyboard's place and the
 * click whose button is down ("Shut down…" did nothing). */
static int
inline_height (CcPopup *popup)
{
  int height;

  gtk_widget_get_preferred_height_for_width (popup->inline_card, gtk_widget_get_allocated_width (popup->header), &height,
                                             NULL);
  return height + gtk_box_get_spacing (GTK_BOX (popup->card));
}

/* The rows that stood aside are back, each as visible as its state says. */
static void
rows_back (CcPopup *popup)
{
  gtk_widget_set_size_request (GTK_WIDGET (popup), -1, -1);
  cc_inline_card_set_room (popup->inline_card, -1);
  if (popup->aside->len == 0)
    return;
  for (guint i = 0; i < popup->aside->len; i++)
    gtk_widget_show (g_ptr_array_index (popup->aside, i));
  g_ptr_array_set_size (popup->aside, 0);
  apply_visibility (popup);
  tahoe_show (popup);
}

#define INLINE_ROW 40 /* about the height of a row of a part (a network, a sound output) */

/* On a low screen (1280x800, 1366x768) the card fits, but not with a part open: its last rows lay below the screen. The
 * rows nearest its end now stand aside until the part closes, and the card keeps the height it had, so the button
 * that opened the part stays under the pointer. */
static void
make_room (CcPopup *popup)
{
  GList *children;
  int total, plain, room;

  rows_back (popup);
  if (gtk_widget_get_parent (popup->inline_card) == NULL)
    return;
  total = window_height (popup);
  room = cc_card_popup_room (CC_CARD_POPUP (popup));
  if (total <= room)
    return;
  plain = MIN (total - inline_height (popup), room);
  children = gtk_container_get_children (GTK_CONTAINER (popup->card));
  for (GList *l = g_list_last (children); l != NULL && total > plain; l = l->prev)
    {
      if (l->data == popup->inline_card || l->data == popup->inline_anchor || !gtk_widget_get_visible (l->data))
        continue;
      gtk_widget_hide (l->data);
      g_ptr_array_add (popup->aside, l->data);
      total = window_height (popup);
    }
  g_list_free (children);
  /* No row is left to stand aside, and the list of the part is still too long (Wi-Fi at 1366x768): it scrolls, with
   * room for two rows at least. */
  if (total > room)
    {
      int body = cc_inline_card_body_height (popup->inline_card);

      cc_inline_card_set_room (popup->inline_card, MAX (MIN (body, 2 * INLINE_ROW), body - (total - room)));
      total = window_height (popup);
    }
  /* Tahoe draws no card and has its buttons at the end: nothing to keep in place. */
  if (total < plain && popup->quick != LAYOUT_TAHOE)
    gtk_widget_set_size_request (GTK_WIDGET (popup), -1, plain);
}

static void
toggle_inline (CcPopup *popup, const char *kind, const char *icon_name, const char *title, FillFunc fill,
               GtkWidget *anchor, FillFunc on_open)
{
  GList *children;
  int index;

  if (strcmp (popup->inline_kind, kind) == 0 && gtk_widget_get_parent (popup->inline_card) != NULL)
    {
      close_inline (popup);
      return;
    }
  close_inline (popup);
  g_free (popup->inline_kind);
  popup->inline_kind = g_strdup (kind);
  cc_inline_card_set_heading (popup->inline_card, icon_name, title);
  popup->inline_fill = fill;
  popup->confirming = "";
  children = gtk_container_get_children (GTK_CONTAINER (popup->card));
  index = g_list_index (children, anchor);
  g_list_free (children);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->inline_card, FALSE, FALSE, 0);
  gtk_box_reorder_child (GTK_BOX (popup->card), popup->inline_card, index + 1);
  fill (popup);
  gtk_widget_show_all (popup->inline_card);
  popup->inline_anchor = anchor;
  make_room (popup);
  if (on_open != NULL)
    on_open (popup);
}

static void
close_inline (CcPopup *popup)
{
  if (strcmp (popup->inline_kind, "bluetooth") == 0 && cc_bluetooth_backend_state (popup->b->bluetooth)->discovering)
    cc_bluetooth_backend_set_discovering (popup->b->bluetooth, FALSE);
  if (gtk_widget_get_parent (popup->inline_card) != NULL)
    gtk_container_remove (GTK_CONTAINER (popup->card), popup->inline_card);
  cc_inline_card_clear (popup->inline_card); /* the next card starts empty */
  rows_back (popup);
  g_free (popup->inline_kind);
  popup->inline_kind = g_strdup ("");
  popup->inline_fill = NULL;
  popup->confirming = "";
  gtk_window_resize (GTK_WINDOW (popup), 1, 1);
}

static void
on_inline_close (GtkWidget *widget, gpointer data)
{
  close_inline (data);
}

static void
refill (CcPopup *popup, const char *kind)
{
  if (popup->inline_fill != NULL && gtk_widget_get_parent (popup->inline_card) != NULL
      && (kind == NULL || strcmp (popup->inline_kind, kind) == 0))
    {
      cc_inline_card_clear (popup->inline_card);
      popup->inline_fill (popup);
      gtk_widget_show_all (popup->inline_card);
      make_room (popup);
    }
}

/* ---- state ---- */

static void
apply_visibility (CcPopup *popup)
{
  /* Tahoe keeps the battery in the menu bar. */
  gtk_widget_set_visible (popup->pill, cc_battery_backend_battery (popup->b->battery)->present
                                           && popup->quick != LAYOUT_TAHOE);
  gtk_widget_set_visible (popup->brightness, cc_brightness_available (popup->b->brightness));
  gtk_widget_set_visible (popup->drives, popup->drive_keys[0] != '\0');
}

static void
open_drive_uri (const char *uri, gpointer user_data)
{
  cc_spawn ((const char *const[]){ "xdg-open", uri, NULL });
}

static void
open_drive (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  char *key = g_strdup (item_of (widget));

  hide_popup (popup);
  cc_drives_backend_open (popup->b->drives, key, open_drive_uri, NULL, NULL);
  g_free (key);
}

/* As the menu of Windows' Safely Remove: it closes, and a notification tells when to unplug. Closed, the popup lets go
 * of the keyboard and pointer, which the dialog naming the programs that still use the drive needs. */
static void
remove_drive (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  char *key = g_strdup (item_of (widget));

  hide_popup (popup);
  cc_drives_backend_remove (popup->b->drives, key, NULL);
  g_free (key);
}

/* The drive's name, which opens it in Files, and the eject button, which removes it safely. */
static GtkWidget *
drive_row (CcPopup *popup, const CcRemovable *drive)
{
  GtkWidget *row = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 4);
  char *text = drive->busy ? g_strdup_printf (_("Safely removing %s…"), drive->name) : g_strdup (drive->name);
  char *tooltip = g_strdup_printf (_("Open %s in Files"), drive->name);
  char *remove = g_strdup_printf (_("Safely remove %s"), drive->name);
  GtkWidget *opener = item_row (drive->icon, text, NULL, G_CALLBACK (open_drive), popup, drive->key);
  GtkWidget *eject = cc_round_button ("media-eject-symbolic", remove, G_CALLBACK (remove_drive), popup);

  gtk_widget_set_tooltip_text (opener, tooltip);
  gtk_widget_set_sensitive (opener, !drive->busy);
  gtk_box_pack_start (GTK_BOX (row), opener, TRUE, TRUE, 0);
  g_object_set_data_full (G_OBJECT (eject), ITEM, g_strdup (drive->key), g_free);
  gtk_widget_set_valign (eject, GTK_ALIGN_CENTER);
  gtk_widget_set_sensitive (eject, !drive->busy);
  gtk_box_pack_end (GTK_BOX (row), eject, FALSE, FALSE, 0);
  g_free (remove);
  g_free (tooltip);
  g_free (text);
  return row;
}

static void
refresh_drives (CcPopup *popup)
{
  GPtrArray *drives = cc_drives_backend_drives (popup->b->drives);
  GString *keys = g_string_new (NULL);

  for (guint i = 0; i < drives->len; i++)
    {
      CcRemovable *drive = g_ptr_array_index (drives, i);

      g_string_append_printf (keys, "%s\n%s\n%d\n", drive->key, drive->name, drive->busy);
    }
  if (strcmp (keys->str, popup->drive_keys) != 0)
    {
      GList *children = gtk_container_get_children (GTK_CONTAINER (popup->drive_rows));

      g_free (popup->drive_keys);
      popup->drive_keys = g_strdup (keys->str);
      for (GList *child = children; child != NULL; child = child->next)
        gtk_widget_destroy (child->data);
      g_list_free (children);
      for (guint i = 0; i < drives->len; i++)
        gtk_box_pack_start (GTK_BOX (popup->drive_rows), drive_row (popup, g_ptr_array_index (drives, i)), FALSE,
                            FALSE, 0);
      gtk_widget_show_all (popup->drive_rows);
    }
  gtk_widget_set_visible (popup->drives, drives->len > 0 && gtk_widget_get_visible (GTK_WIDGET (popup)));
  make_room (popup);
  g_string_free (keys, TRUE);
  g_ptr_array_unref (drives);
}

static void
on_drive_writing (CcDrivesBackend *drives, const char *name, gpointer data)
{
  char *summary = g_strdup_printf (_("Writing the last files to %s"), name);

  cc_notify (_("CaramOS Control Center"), summary, _("Do not unplug it yet."), "drive-removable-media", TRUE);
  g_free (summary);
}

static void
on_drive_removed (CcDrivesBackend *drives, const char *name, gboolean removed, const char *error, gpointer data)
{
  char *summary, *body;

  if (removed)
    {
      summary = g_strdup_printf (_("You can unplug %s now"), name);
      cc_notify (_("CaramOS Control Center"), summary, _("It was removed safely."), "drive-removable-media", FALSE);
    }
  else
    {
      summary = g_strdup_printf (_("%s was not removed"), name);
      body = error != NULL && *error != '\0'
                 ? g_strdup_printf ("%s\n%s", _("Close the files and windows that use it, then try again."), error)
                 : g_strdup (_("Close the files and windows that use it, then try again."));
      cc_notify (_("CaramOS Control Center"), summary, body, "drive-removable-media", FALSE);
      g_free (body);
    }
  g_free (summary);
}

static void
refresh_audio (CcPopup *popup)
{
  const CcAudioState *state = cc_audio_backend_state (popup->b->audio);
  const char *kinds[] = { "output", "input" };
  GtkWidget *rows[] = { popup->volume, popup->mic };

  for (guint i = 0; i < G_N_ELEMENTS (kinds); i++)
    {
      const CcAudioDevice *device = cc_audio_state_device (state, kinds[i]);

      cc_slider_row_set_enabled (rows[i], state->available && device != NULL);
      if (device != NULL)
        {
          cc_slider_row_set_value (rows[i], device->volume);
          cc_slider_row_set_icon_name (rows[i], cc_volume_icon (device->volume, device->muted, i == 1));
        }
    }
}

static void
refresh_network (CcPopup *popup)
{
  const CcNetworkState *state = cc_network_backend_state (popup->b->network);
  const CcWiredDevice *wired = state->wired->len > 0 ? g_ptr_array_index (state->wired, 0) : NULL;
  gboolean wired_connected = wired != NULL && wired->state == 100;
  const CcWifiNetwork *active = active_wifi (state);
  const char *text;

  cc_tile_set_enabled (popup->wired, state->available && wired != NULL);
  if (!state->available)
    text = _("Unavailable");
  else if (wired == NULL)
    text = _("No device");
  else if (wired_connected && g_strcmp0 (state->primary_iface, wired->iface) == 0)
    text = state->connectivity == 0 || state->connectivity == 4 ? _("In use for Internet")
                                                                 : cc_connectivity_text (state->connectivity);
  else
    text = cc_device_state_text (wired->state);
  cc_tile_set_subtitle (popup->wired, text);
  cc_tile_set_active (popup->wired, wired_connected);

  cc_tile_set_enabled (popup->wifi, state->available && state->wifi_available && state->wifi_hardware_enabled);
  if (!state->available)
    text = _("Unavailable");
  else if (!state->wifi_available)
    text = _("No device");
  else if (!state->wifi_hardware_enabled)
    text = _("Blocked by hardware");
  else if (!state->wifi_enabled)
    text = _("Off");
  else
    text = active != NULL ? active->ssid : _("On");
  cc_tile_set_subtitle (popup->wifi, text);
  cc_tile_set_active (popup->wifi,
                      state->available && state->wifi_available && state->wifi_enabled && state->wifi_hardware_enabled);
  cc_tile_set_loading (popup->wifi, state->wifi_scanning);
}

static void
refresh_vpn (CcPopup *popup)
{
  CcVpnBackend *vpn = popup->b->vpn;
  GPtrArray *profiles = cc_vpn_backend_profiles (vpn);
  GPtrArray *active = active_vpn_profiles (vpn);
  char *text;

  if (!cc_vpn_backend_loaded (vpn))
    text = g_strdup (_("Not connected"));
  else if (*cc_vpn_backend_error (vpn) != '\0')
    text = g_strdup (cc_vpn_backend_error (vpn));
  else if (active->len == 1)
    text = g_strdup (((CcVpnProfile *) g_ptr_array_index (active, 0))->name);
  else if (active->len > 0)
    text = g_strdup_printf (cc_ngettext ("%d active connection", "%d active connections", active->len),
                            (int) active->len);
  else if (profiles == NULL || profiles->len == 0)
    text = g_strdup (_("No profiles"));
  else
    text = g_strdup (_("Not connected"));
  cc_tile_set_subtitle (popup->vpn, text);
  cc_tile_set_active (popup->vpn, active->len > 0);
  g_free (text);
  g_ptr_array_unref (active);
}

static void
refresh_bluetooth (CcPopup *popup)
{
  const CcBluetoothState *state = cc_bluetooth_backend_state (popup->b->bluetooth);

  cc_tile_set_enabled (popup->bluetooth, state->available);
  cc_tile_set_subtitle (popup->bluetooth, state->powered     ? _("On")
                                          : state->available ? _("Off")
                                                             : _("Unavailable"));
  cc_tile_set_active (popup->bluetooth, state->available && state->powered);
}

static void
refresh_power (CcPopup *popup)
{
  const CcBattery *battery = cc_battery_backend_battery (popup->b->battery);
  const CcProfilesState *profiles = cc_profiles_backend_state (popup->b->profiles);
  char *text;

  gtk_widget_set_visible (popup->pill, battery->present && gtk_widget_get_visible (GTK_WIDGET (popup))
                                           && popup->quick != LAYOUT_TAHOE);
  if (battery->present)
    {
      char *name;

      text = cc_battery_text (battery);
      cc_pill_set (popup->pill, battery->icon, text);
      name = g_strdup_printf (_("%s: %s"), battery->ups ? _("UPS") : _("Battery"), text);
      set_accessible_name (popup->pill, name);
      g_free (name);
      g_free (text);
    }
  if (*profiles->pending != '\0')
    text = g_strdup (_("Changing…"));
  else if (profiles->error && profiles->available)
    text = g_strdup (_("Change failed"));
  else if (profiles->loading)
    text = g_strdup (_("Loading…"));
  else if (profiles->available)
    {
      const char *label = cc_profile_label (profiles->active);

      if (*profiles->degraded != '\0' && strcmp (profiles->active, "performance") == 0)
        text = g_strdup_printf (_("%s · limited"), label);
      else
        text = g_strdup (label);
    }
  else
    text = g_strdup (_("Unavailable"));
  cc_tile_set_subtitle (popup->power_mode, text);
  cc_tile_set_enabled (popup->power_mode, profiles->available || profiles->loading);
  cc_tile_set_active (popup->power_mode, profiles->available && *profiles->active != '\0');
  cc_tile_set_loading (popup->power_mode, *profiles->pending != '\0' || profiles->loading);
  g_free (text);
}

static char *
accent_subtitle (CcPopup *popup)
{
  char *choice = cc_appearance_accent_choice (popup->b->appearance);
  const char *themed = cc_appearance_accent_for_mode (popup->b->appearance);
  const char *themed_key = "orange";
  char *text;

  if (strcmp (choice, "custom") == 0)
    text = g_strdup (_("Custom colour"));
  else if (accent_name (choice) != NULL)
    text = g_strdup (accent_name (choice));
  else
    {
      for (guint i = 0; i < G_N_ELEMENTS (CC_ACCENTS); i++)
        if (strcmp (CC_ACCENTS[i].color, themed) == 0)
          {
            themed_key = CC_ACCENTS[i].name;
            break;
          }
      text = g_strdup_printf (_("%s · from the theme"), accent_name (themed_key));
    }
  g_free (choice);
  return text;
}

static void
refresh_appearance (CcPopup *popup)
{
  CcAppearance *appearance = popup->b->appearance;
  gboolean available = cc_appearance_available (appearance);
  gboolean dark = cc_appearance_is_dark (appearance);
  gboolean night = cc_night_light_enabled (popup->b->night_light);
  gboolean notifications = cc_notifications_available (popup->b->notifications);
  gboolean quiet = cc_notifications_quiet (popup->b->notifications);
  const char *place = cc_taskbar_get_alignment (popup->b->taskbar);
  gboolean left = g_strcmp0 (place, CC_TASKBAR_LEFT) == 0;
  char *accent;

  gboolean pending = cc_appearance_dark_pending (appearance);

  /* A look's engine switches the other half in a few seconds: the tile waits for it. */
  cc_tile_set_enabled (popup->dark, available && !pending);
  cc_tile_set_subtitle (popup->dark, dark ? _("Enabled") : available ? _("Disabled") : _("Unavailable"));
  cc_tile_set_active (popup->dark, dark);
  cc_tile_set_loading (popup->dark, pending || popup->appearance_id != 0);
  cc_card_popup_set_dark (CC_CARD_POPUP (popup), dark);
  cc_tile_set_subtitle (popup->night, night ? _("Enabled") : _("Disabled"));
  cc_tile_set_active (popup->night, night);
  accent = accent_subtitle (popup);
  cc_tile_set_subtitle (popup->accent, accent);
  g_free (accent);
  cc_tile_set_enabled (popup->dnd, notifications);
  cc_tile_set_subtitle (popup->dnd, quiet           ? _("Notifications hidden")
                                    : notifications ? _("Disabled")
                                                    : _("Unavailable"));
  cc_tile_set_active (popup->dnd, quiet);
  if (popup->looks_tile)
    {
      const char *const *languages = g_get_language_names ();
      g_autofree char *name = cc_look_name (popup->b->look, g_str_has_prefix (languages[0], "vi") ? "vi" : "en");

      cc_tile_set_subtitle (popup->taskbar, name != NULL ? name : "CaramOS");
      return;
    }
  cc_tile_set_enabled (popup->taskbar, place != NULL);
  cc_tile_set_subtitle (popup->taskbar, left                                           ? _("Left")
                                        : g_strcmp0 (place, CC_TASKBAR_CENTER) == 0 ? _("Centre")
                                                                                       : _("Unavailable"));
  cc_tile_set_icon_names (popup->taskbar,
                          CC_ICON (left ? "format-justify-left-symbolic" : "format-justify-center-symbolic"));
}

static void
refresh (CcPopup *popup)
{
  static const char *const refilled[] = { "output", "input", "wired", "wifi", "vpn", "bluetooth", "power-mode",
                                          "accent" };

  refresh_drives (popup);
  refresh_audio (popup);
  refresh_network (popup);
  refresh_vpn (popup);
  refresh_bluetooth (popup);
  refresh_power (popup);
  refresh_appearance (popup);
  for (guint i = 0; i < G_N_ELEMENTS (refilled); i++)
    if (strcmp (popup->inline_kind, refilled[i]) == 0)
      {
        refill (popup, NULL);
        break;
      }
}

/* The reads below get a weak reference to the popup (freed by the backend with free_weak): the helper can answer after
 * the popup is gone. */
static void
free_weak (gpointer data)
{
  g_weak_ref_clear (data);
  g_free (data);
}

static void
got_brightness (double fraction, gpointer data)
{
  CcPopup *popup = g_weak_ref_get (data);

  if (popup == NULL)
    return;
  if (popup->b == NULL) /* destroyed, not yet finalized */
    {
      g_object_unref (popup);
      return;
    }
  gtk_widget_set_visible (popup->brightness, fraction >= 0 && gtk_widget_get_visible (GTK_WIDGET (popup)));
  make_room (popup);
  if (fraction >= 0)
    cc_slider_row_set_value (popup->brightness, fraction);
  g_object_unref (popup);
}

static void
ddc_changed (double value, gpointer data)
{
  DdcRow *row = data;

  cc_ddc_set (row->popup->b->ddc, &row->display, value);
}

static void
ddc_row_free (gpointer data)
{
  DdcRow *row = data;

  g_free (row->display.name);
  g_free (row);
}

static void
show_ddc (GPtrArray *displays, gpointer data)
{
  CcPopup *popup = g_weak_ref_get (data);
  gboolean same;

  if (popup == NULL)
    return;
  if (popup->b == NULL)
    {
      g_object_unref (popup);
      return;
    }
  same = displays->len == popup->ddc_buses->len;

  for (guint i = 0; same && i < displays->len; i++)
    same = ((CcDdcDisplay *) g_ptr_array_index (displays, i))->bus == g_array_index (popup->ddc_buses, int, i);
  if (!same)
    {
      for (guint i = 0; i < popup->ddc_rows->len; i++)
        gtk_widget_destroy (g_ptr_array_index (popup->ddc_rows, i));
      g_ptr_array_set_size (popup->ddc_rows, 0);
      g_array_set_size (popup->ddc_buses, 0);
      for (guint i = 0; i < displays->len; i++)
        {
          const CcDdcDisplay *display = g_ptr_array_index (displays, i);
          DdcRow *data = g_new0 (DdcRow, 1);
          /* Translators: accessible name of the brightness slider of an external monitor; %s is its model. */
          char *name = display->name != NULL && *display->name != '\0'
                           ? g_strdup_printf (_("Brightness of %s"), display->name)
                           : g_strdup (_("Monitor brightness"));
          GtkWidget *row;

          data->popup = popup;
          data->display = *display;
          data->display.name = g_strdup (display->name);
          row = cc_slider_row_new ("video-display-symbolic", name, ddc_changed, data, NULL);
          g_object_set_data_full (G_OBJECT (row), "cc-ddc", data, ddc_row_free);
          g_ptr_array_add (popup->ddc_rows, row);
          g_array_append_val (popup->ddc_buses, display->bus);
          gtk_box_pack_start (GTK_BOX (popup->ddc_box), row, FALSE, FALSE, 0);
          g_free (name);
        }
      gtk_widget_show_all (popup->ddc_box);
      tahoe_show (popup);
      make_room (popup);
    }
  for (guint i = 0; i < displays->len; i++)
    {
      const CcDdcDisplay *display = g_ptr_array_index (displays, i);

      /* The slider ignores values while it is dragged; a monitor still busy with a write would send an old one. */
      if (!cc_ddc_busy (popup->b->ddc, display->bus))
        cc_slider_row_set_value (g_ptr_array_index (popup->ddc_rows, i), display->fraction);
    }
  g_object_unref (popup);
}

/* ---- tiles ---- */

static void
fill_wired (CcPopup *popup);
static void
fill_wifi (CcPopup *popup);
static void
fill_vpn (CcPopup *popup);
static void
fill_bluetooth (CcPopup *popup);
static void
fill_power_mode (CcPopup *popup);
static void
fill_accent (CcPopup *popup);
static void
fill_taskbar (CcPopup *popup);

static void
request_scan (CcPopup *popup)
{
  cc_network_backend_request_scan (popup->b->network);
}

static void
refresh_vpn_profiles (CcPopup *popup)
{
  cc_vpn_backend_refresh (popup->b->vpn);
}

static void
on_wired (GtkWidget *widget, gpointer data)
{
  run (data, "networkSettings");
}

static void
on_wired_more (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "wired", "network-wired-symbolic", _("Wired network"), fill_wired,
                 gtk_widget_get_parent (popup->wired), NULL);
}

static void
on_wifi_more (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "wifi", "network-wireless-symbolic", _("Wi‑Fi"), fill_wifi, gtk_widget_get_parent (popup->wifi),
                 request_scan);
}

static void
open_vpn (CcPopup *popup)
{
  toggle_inline (popup, "vpn", "network-vpn-symbolic", _("VPN"), fill_vpn, gtk_widget_get_parent (popup->vpn),
                 refresh_vpn_profiles);
}

static void
on_vpn_more (GtkWidget *widget, gpointer data)
{
  open_vpn (data);
}

static void
on_bluetooth_more (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "bluetooth", "bluetooth-symbolic", _("Bluetooth"), fill_bluetooth,
                 gtk_widget_get_parent (popup->bluetooth), NULL);
}

static void
on_wifi (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  const CcNetworkState *state = cc_network_backend_state (popup->b->network);
  gboolean enabled = state->wifi_enabled;

  if (!(state->available && state->wifi_available && state->wifi_hardware_enabled))
    {
      run (popup, "networkSettings");
      return;
    }
  cc_tile_set_subtitle (popup->wifi, enabled ? _("Off") : _("On"));
  cc_tile_set_loading (popup->wifi, TRUE);
  cc_network_backend_set_wifi_enabled (popup->b->network, !enabled);
}

static void
on_vpn (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  CcVpnBackend *vpn = popup->b->vpn;
  GPtrArray *active;

  if (!cc_vpn_backend_available (vpn))
    {
      run (popup, "networkSettings");
      return;
    }
  active = active_vpn_profiles (vpn);
  if (active->len == 1)
    {
      CcVpnProfile *profile = g_ptr_array_index (active, 0);

      g_ptr_array_unref (active);
      cc_tile_set_loading (popup->vpn, TRUE);
      cc_vpn_backend_set_active (vpn, profile, FALSE);
      return;
    }
  g_ptr_array_unref (active);
  open_vpn (popup);
}

static gboolean
bluetooth_settled (gpointer data)
{
  CcPopup *popup = data;

  popup->bluetooth_loading_id = 0;
  cc_tile_set_loading (popup->bluetooth, FALSE);
  return G_SOURCE_REMOVE;
}

static void
on_bluetooth (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  const CcBluetoothState *state = cc_bluetooth_backend_state (popup->b->bluetooth);
  gboolean powered = state->powered;

  if (!state->available)
    {
      run (popup, "bluetoothSettings");
      return;
    }
  cc_tile_set_subtitle (popup->bluetooth, powered ? _("Off") : _("On"));
  cc_tile_set_loading (popup->bluetooth, TRUE);
  cc_bluetooth_backend_set_powered (popup->b->bluetooth, !powered);
  if (popup->bluetooth_loading_id != 0)
    g_source_remove (popup->bluetooth_loading_id);
  popup->bluetooth_loading_id = g_timeout_add (1500, bluetooth_settled, popup);
}

static gboolean
appearance_settled (gpointer data)
{
  CcPopup *popup = data;

  popup->appearance_id = 0;
  cc_tile_set_loading (popup->dark, FALSE);
  refresh (popup);
  return G_SOURCE_REMOVE;
}

static void
on_dark (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  gboolean dark = !cc_appearance_is_dark (popup->b->appearance);

  cc_tile_set_subtitle (popup->dark, dark ? _("Enabled") : _("Disabled"));
  cc_tile_set_active (popup->dark, dark);
  cc_tile_set_loading (popup->dark, TRUE);
  cc_appearance_set_dark (popup->b->appearance, dark);
  if (popup->appearance_id != 0)
    g_source_remove (popup->appearance_id);
  popup->appearance_id = g_timeout_add (1500, appearance_settled, popup);
}

static void
on_night (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  cc_night_light_set_enabled (popup->b->night_light, !cc_night_light_enabled (popup->b->night_light));
  refresh (popup);
}

static void
on_dnd (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  cc_notifications_set_quiet (popup->b->notifications, !cc_notifications_quiet (popup->b->notifications));
  refresh (popup);
}

static void
on_taskbar (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  if (popup->looks_tile)
    {
      run (popup, "customize");
      return;
    }
  toggle_inline (popup, "taskbar", "format-justify-center-symbolic", _("Taskbar"), fill_taskbar,
                 gtk_widget_get_parent (popup->taskbar), NULL);
}

static void
set_taskbar (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  char *place = g_strdup (item_of (widget));

  if (g_strcmp0 (place, cc_taskbar_get_alignment (popup->b->taskbar)) != 0)
    {
      /* xfce4-panel restarts to move the dock, and takes this popup with it. */
      hide_popup (popup);
      cc_taskbar_set_alignment (popup->b->taskbar, place);
    }
  g_free (place);
}

static void
on_power_mode (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "power-mode", "preferences-system-power-symbolic", _("Power mode"), fill_power_mode,
                 gtk_widget_get_parent (popup->power_mode), NULL);
}

static void
on_accent (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "accent", "applications-graphics-symbolic", _("Accent colour"), fill_accent,
                 gtk_widget_get_parent (popup->accent),
                 NULL);
}

static void
on_power_menu (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "power", "system-shutdown-symbolic", _("Power"), fill_power, popup->header, NULL);
}

/* ---- inline lists ---- */

static void
open_settings_row (GtkWidget *widget, gpointer data)
{
  run (data, item_of (widget));
}

static GtkWidget *
settings_row (CcPopup *popup, const char *text, const char *command)
{
  return item_row ("preferences-system-symbolic", text, NULL, G_CALLBACK (open_settings_row), popup, command);
}

/* The row's own copy of the name goes if the backend reports the change at once (the card is filled again). */
static void
set_default_device (GtkWidget *widget, CcPopup *popup, const char *kind)
{
  char *name = g_strdup (item_of (widget));

  cc_audio_backend_set_default (popup->b->audio, kind, name);
  g_free (name);
}

static void
set_default_output (GtkWidget *widget, gpointer data)
{
  set_default_device (widget, data, "output");
}

static void
set_default_input (GtkWidget *widget, gpointer data)
{
  set_default_device (widget, data, "input");
}

static void
pick_volume_step (int step, gpointer data)
{
  CcPopup *popup = data;

  cc_appearance_set_volume_step (popup->b->appearance, step);
  refill (popup, "output");
}

static void
fill_audio (CcPopup *popup, const char *kind)
{
  const CcAudioState *state = cc_audio_backend_state (popup->b->audio);
  gboolean output = strcmp (kind, "output") == 0;
  GPtrArray *devices = output ? state->outputs : state->inputs;

  if (devices->len == 0)
    append (popup, cc_empty_text (_("No sound devices")));
  for (guint i = 0; i < devices->len; i++)
    {
      const CcAudioDevice *device = g_ptr_array_index (devices, i);

      append (popup, item_row (output ? "audio-speakers-symbolic" : "audio-input-microphone-symbolic",
                               device->description, device->is_default ? "object-select-symbolic" : NULL,
                               output ? G_CALLBACK (set_default_output) : G_CALLBACK (set_default_input), popup,
                               device->name));
    }
  if (output && cc_appearance_has_volume_step (popup->b->appearance))
    {
      append (popup, cc_separator ());
      append (popup, cc_step_chooser (_("Volume step"), VOLUME_STEPS, G_N_ELEMENTS (VOLUME_STEPS),
                                      cc_appearance_volume_step (popup->b->appearance), pick_volume_step, popup));
    }
  append (popup, cc_separator ());
  append (popup, settings_row (popup, _("Open sound settings"), "soundSettings"));
}

static void
fill_output (CcPopup *popup)
{
  fill_audio (popup, "output");
}

static void
fill_input (CcPopup *popup)
{
  fill_audio (popup, "input");
}

static void
on_output_more (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "output", "audio-speakers-symbolic", _("Output device"), fill_output, popup->volume, NULL);
}

static void
on_input_more (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  toggle_inline (popup, "input", "audio-input-microphone-symbolic", _("Input device"), fill_input, popup->mic, NULL);
}

static void
mute_output (GtkWidget *widget, gpointer data)
{
  cc_audio_backend_toggle_mute (((CcPopup *) data)->b->audio, "output");
}

static void
mute_input (GtkWidget *widget, gpointer data)
{
  cc_audio_backend_toggle_mute (((CcPopup *) data)->b->audio, "input");
}

static void
output_changed (double value, gpointer data)
{
  cc_audio_backend_set_volume (((CcPopup *) data)->b->audio, "output", value);
}

static void
input_changed (double value, gpointer data)
{
  cc_audio_backend_set_volume (((CcPopup *) data)->b->audio, "input", value);
}

static void
brightness_changed (double value, gpointer data)
{
  cc_brightness_set (((CcPopup *) data)->b->brightness, value);
}

static void
open_portal (GtkWidget *widget, gpointer data)
{
  hide_popup (data);
  cc_spawn ((const char *const[]){ "xdg-open", "http://nmcheck.gnome.org/", NULL });
}

static void
fill_wired (CcPopup *popup)
{
  const CcNetworkState *state = cc_network_backend_state (popup->b->network);

  if (state->wired->len == 0)
    append (popup, cc_empty_text (_("No wired network devices")));
  for (guint i = 0; i < state->wired->len; i++)
    {
      const CcWiredDevice *device = g_ptr_array_index (state->wired, i);
      char *status = device->state == 100 && g_strcmp0 (device->iface, state->primary_iface) == 0
                         ? g_strdup_printf (_("%s · default route"), cc_device_state_text (device->state))
                         : g_strdup (cc_device_state_text (device->state));
      char *speed = device->speed ? g_strdup_printf ("%d Mb/s", device->speed) : g_strdup ("");
      char *dns = g_strjoinv (", ", device->dns);
      const char *rows[][2] = {
        { _("Status"), status },
        { _("Profile"), device->connection },
        { _("Link"), device->carrier ? _("Signal detected") : _("No signal") },
        { _("Speed"), speed },
        { _("Address"), device->address },
        { _("Gateway"), device->gateway },
        { _("DNS"), dns },
      };
      GtkWidget *grid = gtk_grid_new ();
      int line = 0;

      gtk_grid_set_column_spacing (GTK_GRID (grid), 10);
      gtk_grid_set_row_spacing (GTK_GRID (grid), 3);
      gtk_widget_set_margin_start (grid, 6);
      gtk_widget_set_margin_end (grid, 6);
      for (guint j = 0; j < G_N_ELEMENTS (rows); j++)
        {
          GtkWidget *value;

          if (rows[j][1] == NULL || *rows[j][1] == '\0')
            continue;
          gtk_grid_attach (GTK_GRID (grid), cc_label_new (rows[j][0], "caramos-cc-detail-key", FALSE), 0, line, 1, 1);
          value = cc_label_new (rows[j][1], "caramos-cc-detail-value", TRUE);
          gtk_label_set_selectable (GTK_LABEL (value), TRUE);
          gtk_widget_set_hexpand (value, TRUE);
          gtk_grid_attach (GTK_GRID (grid), value, 1, line, 1, 1);
          line++;
        }
      append (popup, grid);
      g_free (dns);
      g_free (speed);
      g_free (status);
    }
  if (state->connectivity == 3)
    append (popup, cc_list_row ("web-browser-symbolic", _("Open network sign-in page"), NULL, G_CALLBACK (open_portal),
                                popup));
  append (popup, cc_separator ());
  append (popup, settings_row (popup, _("Open network settings"), "networkSettings"));
}

static void
join_wifi (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  const CcNetworkState *state = cc_network_backend_state (popup->b->network);
  const char *ssid = item_of (widget);
  const CcWifiNetwork *network = NULL;
  gboolean active, saved, secure;

  for (guint i = 0; network == NULL && i < state->wifi_networks->len; i++)
    if (g_strcmp0 (((CcWifiNetwork *) g_ptr_array_index (state->wifi_networks, i))->ssid, ssid) == 0)
      network = g_ptr_array_index (state->wifi_networks, i);
  cc_tile_set_loading (popup->wifi, TRUE);
  if (network == NULL)
    {
      run (popup, "networkSettings");
      return;
    }
  /* activate_wifi may report a change at once, which ends this state: keep what the decision below needs. */
  active = network->active;
  saved = network->saved;
  secure = network->secure;
  if (!cc_network_backend_activate_wifi (popup->b->network, network))
    run (popup, "networkSettings");
  else if (!active && !saved && secure)
    /* NetworkManager asks for the password in its own window: get out of its way. */
    hide_popup (popup);
}

static void
scan_again (GtkWidget *widget, gpointer data)
{
  request_scan (data);
}

static void
fill_wifi (CcPopup *popup)
{
  const CcNetworkState *state = cc_network_backend_state (popup->b->network);

  if (!state->wifi_available)
    append (popup, cc_empty_text (_("No Wi‑Fi device")));
  else if (!state->wifi_hardware_enabled)
    append (popup, cc_empty_text (_("Wi‑Fi is blocked by hardware")));
  else if (!state->wifi_enabled)
    append (popup, cc_empty_text (_("Wi‑Fi is off")));
  else if (state->wifi_networks->len == 0)
    append (popup, cc_empty_text (state->wifi_scanning ? _("Searching for Wi‑Fi networks…")
                                                       : _("No Wi‑Fi networks found")));
  else
    for (guint i = 0; i < state->wifi_networks->len && i < CC_POPUP_WIFI_LIST_LIMIT; i++)
      {
        const CcWifiNetwork *network = g_ptr_array_index (state->wifi_networks, i);

        append (popup, item_row (cc_wifi_signal_icon (network->strength, network->secure), network->ssid,
                                 network->active ? "object-select-symbolic" : NULL, G_CALLBACK (join_wifi), popup,
                                 network->ssid));
      }
  append (popup, cc_separator ());
  if (state->wifi_available && state->wifi_enabled)
    append (popup, cc_list_row ("view-refresh-symbolic", _("Scan for Wi‑Fi networks again"), NULL,
                                G_CALLBACK (scan_again), popup));
  append (popup, settings_row (popup, _("Open network settings"), "networkSettings"));
}

static void
vpn_retry (GtkWidget *widget, gpointer data)
{
  refresh_vpn_profiles (data);
}

static void
toggle_vpn_profile (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  GPtrArray *profiles = cc_vpn_backend_profiles (popup->b->vpn);
  const char *uuid = item_of (widget);

  for (guint i = 0; profiles != NULL && i < profiles->len; i++)
    {
      CcVpnProfile *profile = g_ptr_array_index (profiles, i);

      if (g_strcmp0 (profile->uuid, uuid) == 0)
        {
          cc_vpn_backend_set_active (popup->b->vpn, profile, !profile->active);
          return;
        }
    }
}

static void
fill_vpn (CcPopup *popup)
{
  CcVpnBackend *vpn = popup->b->vpn;
  GPtrArray *profiles = cc_vpn_backend_profiles (vpn);
  const char *error = cc_vpn_backend_error (vpn);

  if (!cc_vpn_backend_loaded (vpn))
    append (popup, cc_empty_text (_("Reading VPN profiles…")));
  else if (!cc_vpn_backend_available (vpn))
    {
      append (popup, cc_empty_text (*error != '\0' ? error : _("NetworkManager unavailable")));
      append (popup, cc_list_row ("view-refresh-symbolic", _("Try again"), NULL, G_CALLBACK (vpn_retry), popup));
    }
  else if (profiles == NULL || profiles->len == 0)
    append (popup, cc_empty_text (_("No VPN profiles")));
  else
    {
      if (*error != '\0')
        append (popup, cc_empty_text (error));
      for (guint i = 0; i < profiles->len && i < CC_POPUP_VPN_LIST_LIMIT; i++)
        {
          CcVpnProfile *profile = g_ptr_array_index (profiles, i);
          char *name = g_strcmp0 (profile->kind, "wireguard") != 0
                           ? g_strdup (profile->name)
                           : g_strdup_printf ("%s · %s", profile->name, _("WireGuard"));

          append (popup, item_row ("network-vpn-symbolic", name, profile->active ? "object-select-symbolic" : NULL,
                                   G_CALLBACK (toggle_vpn_profile), popup, profile->uuid));
          g_free (name);
        }
    }
  append (popup, cc_separator ());
  append (popup, settings_row (popup, _("Open VPN settings"), "networkSettings"));
}

static void
toggle_bluetooth_device (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  const CcBluetoothState *state = cc_bluetooth_backend_state (popup->b->bluetooth);
  const char *path = item_of (widget);

  for (guint i = 0; i < state->devices->len; i++)
    {
      const CcBluetoothDevice *device = g_ptr_array_index (state->devices, i);

      if (g_strcmp0 (device->path, path) == 0)
        {
          cc_bluetooth_backend_toggle_device (popup->b->bluetooth, device);
          return;
        }
    }
}

static void
toggle_discovering (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  cc_bluetooth_backend_set_discovering (popup->b->bluetooth,
                                        !cc_bluetooth_backend_state (popup->b->bluetooth)->discovering);
}

static void
fill_bluetooth (CcPopup *popup)
{
  const CcBluetoothState *state = cc_bluetooth_backend_state (popup->b->bluetooth);

  /* Off: nothing to search with and nothing to connect, as the Wi-Fi list says it. The tile switches it on. */
  if (state->available && !state->powered)
    {
      append (popup, cc_empty_text (_("Bluetooth is off")));
      append (popup, cc_separator ());
      append (popup, settings_row (popup, _("Bluetooth settings"), "bluetoothSettings"));
      return;
    }
  if (state->discovering)
    append (popup, cc_empty_text (_("Searching for Bluetooth devices…")));
  if (state->devices->len > 0)
    for (guint i = 0; i < state->devices->len; i++)
      {
        const CcBluetoothDevice *device = g_ptr_array_index (state->devices, i);
        char *text = device->battery < 0 ? g_strdup (device->name)
                                         : g_strdup_printf ("%s · %d%%", device->name, device->battery);

        append (popup, item_row ("bluetooth-symbolic", text, device->connected ? "object-select-symbolic" : NULL,
                                 G_CALLBACK (toggle_bluetooth_device), popup, device->path));
        g_free (text);
      }
  else if (!state->discovering)
    append (popup, cc_empty_text (state->available ? _("No available or connected devices")
                                                   : _("BlueZ unavailable; open Bluetooth settings")));
  append (popup, cc_separator ());
  if (state->available)
    append (popup, cc_list_row (state->discovering ? "media-playback-stop-symbolic" : "view-refresh-symbolic",
                                state->discovering ? _("Stop searching") : _("Search for new devices"), NULL,
                                G_CALLBACK (toggle_discovering), popup));
  append (popup, settings_row (popup, _("Bluetooth settings"), "bluetoothSettings"));
}

static const char *
profile_icon (const char *profile)
{
  if (strcmp (profile, "performance") == 0)
    return "power-profile-performance-symbolic";
  if (strcmp (profile, "balanced") == 0)
    return "power-profile-balanced-symbolic";
  if (strcmp (profile, "power-saver") == 0)
    return "power-profile-power-saver-symbolic";
  return "preferences-system-power-symbolic";
}

static void
set_profile (GtkWidget *widget, gpointer data)
{
  char *profile = g_strdup (item_of (widget));

  cc_profiles_backend_set_profile (((CcPopup *) data)->b->profiles, profile);
  g_free (profile);
}

static void
fill_power_mode (CcPopup *popup)
{
  const CcProfilesState *state = cc_profiles_backend_state (popup->b->profiles);
  const char *selected = *state->pending != '\0' ? state->pending : state->active;
  guint n_profiles = state->profiles != NULL ? g_strv_length (state->profiles) : 0;

  if (state->loading)
    append (popup, cc_empty_text (_("Loading power modes…")));
  else if (!state->available)
    append (popup, cc_empty_text (_("Power mode service unavailable")));
  else if (n_profiles == 0)
    append (popup, cc_empty_text (_("No power modes")));
  if (state->error)
    append (popup, cc_empty_text (_("Could not change the power mode")));
  for (guint i = 0; i < n_profiles; i++)
    {
      const char *profile = state->profiles[i];

      append (popup, item_row (profile_icon (profile), cc_profile_label (profile),
                               g_strcmp0 (profile, selected) == 0 ? "object-select-symbolic" : NULL,
                               G_CALLBACK (set_profile), popup, profile));
    }
  append (popup, cc_separator ());
  append (popup, settings_row (popup, _("Power settings"), "powerSettings"));
}

static void
fill_taskbar (CcPopup *popup)
{
  const char *place = cc_taskbar_get_alignment (popup->b->taskbar);
  const struct
  {
    const char *choice, *icon_name, *text;
  } choices[] = {
    { CC_TASKBAR_CENTER, "format-justify-center-symbolic", _("Centre") },
    { CC_TASKBAR_LEFT, "format-justify-left-symbolic", _("Left") },
  };

  if (place == NULL)
    {
      /* Translators: the taskbar's panels were changed, so the Taskbar choices cannot move the apps' island. */
      append (popup, cc_empty_text (_("The taskbar was changed in the panel settings")));
      return;
    }
  for (guint i = 0; i < G_N_ELEMENTS (choices); i++)
    append (popup, item_row (choices[i].icon_name, choices[i].text,
                             strcmp (choices[i].choice, place) == 0 ? "object-select-symbolic" : NULL,
                             G_CALLBACK (set_taskbar), popup, choices[i].choice));
  append (popup, cc_empty_text (_("The taskbar reloads for a second or two.")));
}

/* ---- the power menu ---- */

static void
on_session (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  const char *action = g_intern_string (item_of (widget));

  if (cc_session_needs_confirm (action))
    {
      popup->confirming = action;
      refill (popup, "power");
      popup->asked_at = g_get_monotonic_time ();
      return;
    }
  hide_popup (popup);
  cc_session_run (action);
}

static void
cancel_confirm (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;

  popup->confirming = "";
  refill (popup, "power");
}

static void
confirmed (GtkWidget *widget, gpointer data)
{
  CcPopup *popup = data;
  const char *action = popup->confirming;
  int twice = 400;

  /* As the launcher's on_menu_yes: the second click of a double click on "Restart…", or Enter held down, is no answer. */
  g_object_get (gtk_widget_get_settings (widget), "gtk-double-click-time", &twice, NULL);
  if (g_get_monotonic_time () - popup->asked_at < (gint64) MAX (twice, 400) * 1000)
    return;
  hide_popup (popup);
  cc_session_run (action);
}

static gboolean
focus_confirm (gpointer data)
{
  CcPopup *popup = g_object_get_data (G_OBJECT (data), "cc-popup");

  popup->confirm_focus_id = 0;
  if (gtk_widget_get_parent (data) != NULL)
    gtk_widget_grab_focus (data);
  return G_SOURCE_REMOVE;
}

static void
fill_confirm (CcPopup *popup, const char *action)
{
  const char *question, *verb;
  GtkWidget *buttons, *cancel, *go, *unsaved;

  if (strcmp (action, "restart") == 0)
    {
      question = _("Restart the computer?");
      verb = _("Restart");
    }
  else if (strcmp (action, "shutdown") == 0)
    {
      question = _("Shut down the computer?");
      verb = _("Shut down");
    }
  else
    {
      question = _("Log out of CaramOS?");
      verb = _("Log out");
    }
  append (popup, cc_label_new (question, "caramos-cc-dialog-question", FALSE));
  unsaved = cc_empty_text (_("An app is busy or has unsaved work. What is not saved will be lost."));
  caramos_unsaved_work_watch (unsaved);
  g_signal_connect_swapped (unsaved, "show", G_CALLBACK (make_room), popup); /* or the buttons go below the card */
  append (popup, unsaved);
  buttons = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 10);
  gtk_box_set_homogeneous (GTK_BOX (buttons), TRUE);
  cancel = cc_styled (gtk_button_new_with_label (_("Cancel")), "caramos-cc-dialog-btn", NULL);
  g_signal_connect (cancel, "clicked", G_CALLBACK (cancel_confirm), popup);
  go = cc_styled (gtk_button_new_with_label (verb), "caramos-cc-dialog-btn", "caramos-cc-dialog-btn-primary", NULL);
  g_signal_connect (go, "clicked", G_CALLBACK (confirmed), popup);
  gtk_box_pack_start (GTK_BOX (buttons), cancel, TRUE, TRUE, 0);
  gtk_box_pack_start (GTK_BOX (buttons), go, TRUE, TRUE, 0);
  append (popup, buttons);
  /* The button may be gone before the idle runs (the card refilled): the idle holds a reference, and the popup
   * removes the idle when it goes. */
  if (popup->confirm_focus_id != 0)
    g_source_remove (popup->confirm_focus_id);
  g_object_set_data (G_OBJECT (go), "cc-popup", popup);
  popup->confirm_focus_id = g_idle_add_full (G_PRIORITY_DEFAULT_IDLE, focus_confirm, g_object_ref (go), g_object_unref);
}

static void
fill_power (CcPopup *popup)
{
  const CcSessionState *state = &popup->b->session_state;
  const struct
  {
    const char *action, *icon_name, *text;
    gboolean capable;
  } first[] = {
    { "suspend", "media-playback-pause-symbolic", _("Suspend"), state->can_suspend },
    { "hibernate", "weather-clear-night-symbolic", _("Hibernate"), state->can_hibernate },
    { "restart", "view-refresh-symbolic", _("Restart…"), state->can_restart },
    { "shutdown", "system-shutdown-symbolic", _("Shut down…"), state->can_shutdown },
  }, second[] = {
    { "logout", "system-log-out-symbolic", _("Log out…"), state->can_logout },
    { "switchUser", "system-users-symbolic", _("Switch user…"), state->can_switch_user },
  };

  if (*popup->confirming != '\0')
    {
      fill_confirm (popup, popup->confirming);
      return;
    }
  if (!state->available)
    {
      append (popup, cc_empty_text (_("Session service unavailable")));
      return;
    }
  for (guint i = 0; i < G_N_ELEMENTS (first); i++)
    if (first[i].capable)
      append (popup, item_row (first[i].icon_name, first[i].text, NULL, G_CALLBACK (on_session), popup,
                               first[i].action));
  append (popup, cc_separator ());
  for (guint i = 0; i < G_N_ELEMENTS (second); i++)
    if (second[i].capable)
      append (popup, item_row (second[i].icon_name, second[i].text, NULL, G_CALLBACK (on_session), popup,
                               second[i].action));
}

/* ---- the accent colour ---- */

static void
paint (GtkWidget *widget, const char *color, gboolean radius)
{
  GtkCssProvider *provider = gtk_css_provider_new ();
  char *css = g_strdup_printf ("* { background-color: %s;%s }", color, radius ? " border-radius: 999px;" : "");

  gtk_css_provider_load_from_data (provider, css, -1, NULL);
  gtk_style_context_add_provider (gtk_widget_get_style_context (widget), GTK_STYLE_PROVIDER (provider),
                                  GTK_STYLE_PROVIDER_PRIORITY_APPLICATION + 1);
  g_object_unref (provider);
  g_free (css);
}

static void
set_accent (GtkWidget *widget, gpointer data)
{
  char *choice = g_strdup (item_of (widget));

  cc_appearance_set_accent (((CcPopup *) data)->b->appearance, choice);
  g_free (choice);
}

static void
open_accent_picker (GtkWidget *widget, gpointer data)
{
  run (data, "accentPicker");
}

static GtkWidget *
accent_row (CcPopup *popup, const char *color, const char *text, gboolean selected, GCallback on_click,
            const char *item)
{
  GtkWidget *button = cc_styled (gtk_button_new (), "caramos-cc-list-row", NULL);
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
  GtkWidget *dot = cc_styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-cc-accent-dot", NULL);

  gtk_widget_set_size_request (dot, 14, 14);
  gtk_widget_set_valign (dot, GTK_ALIGN_CENTER);
  paint (dot, color, TRUE);
  gtk_box_pack_start (GTK_BOX (box), dot, FALSE, FALSE, 4);
  gtk_box_pack_start (GTK_BOX (box), cc_label_new (text, "caramos-cc-list-label", TRUE), TRUE, TRUE, 0);
  if (selected)
    gtk_box_pack_end (GTK_BOX (box), cc_icon_new (CC_ICON ("object-select-symbolic"), 12, "caramos-cc-row-trail-icon"),
                      FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  g_object_set_data_full (G_OBJECT (button), ITEM, g_strdup (item), g_free);
  g_signal_connect (button, "clicked", on_click, popup);
  return button;
}

static void
fill_accent (CcPopup *popup)
{
  CcAppearance *appearance = popup->b->appearance;
  char *choice = cc_appearance_accent_choice (appearance);
  const char *themed = cc_appearance_accent_for_mode (appearance);
  char *custom = cc_appearance_custom_accent (appearance);
  gboolean automatic = accent_name (choice) == NULL && strcmp (choice, "custom") != 0;
  GtkWidget *swatches = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 6);

  append (popup, accent_row (popup, themed, _("Follow the theme"), automatic, G_CALLBACK (set_accent), "auto"));
  gtk_box_set_homogeneous (GTK_BOX (swatches), TRUE);
  gtk_widget_set_margin_top (swatches, 4);
  gtk_widget_set_margin_bottom (swatches, 4);
  for (guint i = 0; i < G_N_ELEMENTS (CC_ACCENTS); i++)
    {
      GtkWidget *button = cc_styled (gtk_button_new (), "caramos-cc-accent-swatch", NULL);
      const char *name = accent_name (CC_ACCENTS[i].name);

      if (strcmp (CC_ACCENTS[i].name, choice) == 0)
        cc_styled (button, "selected", NULL);
      gtk_widget_set_tooltip_text (button, name);
      set_accessible_name (button, name);
      paint (button, CC_ACCENTS[i].color, FALSE);
      g_object_set_data_full (G_OBJECT (button), ITEM, g_strdup (CC_ACCENTS[i].name), g_free);
      g_signal_connect (button, "clicked", G_CALLBACK (set_accent), popup);
      gtk_box_pack_start (GTK_BOX (swatches), button, TRUE, FALSE, 0);
    }
  append (popup, swatches);
  append (popup, accent_row (popup, strlen (custom) == 7 ? custom : "#888888", _("Other colour…"),
                             strcmp (choice, "custom") == 0, G_CALLBACK (open_accent_picker), "custom"));
  g_free (custom);
  g_free (choice);
}

/* ---- showing ---- */

static void
popup_show_popup (CcCardPopup *card_popup, const GdkRectangle *anchor, guint32 time)
{
  CcPopup *popup = CC_POPUP (card_popup);

  close_inline (popup);
  apply_look (popup);
  cc_vpn_backend_refresh (popup->b->vpn);
  cc_brightness_read_async (popup->b->brightness, got_brightness, cc_weak_new (popup), free_weak);
  cc_ddc_read_async (popup->b->ddc, show_ddc, cc_weak_new (popup), free_weak);
  refresh (popup);
  CC_CARD_POPUP_CLASS (cc_popup_parent_class)->show_popup (card_popup, anchor, time);
  apply_visibility (popup);
  cc_card_popup_place (card_popup);
}

static void
popup_hide_popup (CcCardPopup *card_popup)
{
  CcPopup *popup = CC_POPUP (card_popup);

  CC_CARD_POPUP_CLASS (cc_popup_parent_class)->hide_popup (card_popup);
  if (popup->b != NULL && cc_bluetooth_backend_state (popup->b->bluetooth)->discovering)
    cc_bluetooth_backend_set_discovering (popup->b->bluetooth, FALSE);
}

static gboolean
popup_key_press (CcCardPopup *card_popup, GdkEventKey *event)
{
  CcPopup *popup = CC_POPUP (card_popup);

  /* Escape at "Tắt máy?" is its Cancel: back to the power menu, not the whole card. */
  if (event->keyval == GDK_KEY_Escape && *popup->confirming != '\0')
    {
      cancel_confirm (NULL, popup);
      return TRUE;
    }
  if (event->keyval == GDK_KEY_Escape && gtk_widget_get_parent (popup->inline_card) != NULL)
    {
      close_inline (popup);
      return TRUE;
    }
  return CC_CARD_POPUP_CLASS (cc_popup_parent_class)->key_press (card_popup, event);
}

const char *
cc_popup_inline_kind (CcPopup *popup)
{
  return popup->inline_kind;
}

static void
cc_popup_dispose (GObject *object)
{
  CcPopup *popup = CC_POPUP (object);
  guint *sources[] = { &popup->screenshot_id, &popup->bluetooth_loading_id, &popup->appearance_id,
                       &popup->confirm_focus_id };

  if (popup->tiles_property != NULL)
    {
      cc_xfconf_unwatch (on_xfconf_gone, popup);
      stop_following (popup);
    }
  for (guint i = 0; i < G_N_ELEMENTS (sources); i++)
    if (*sources[i] != 0)
      {
        g_source_remove (*sources[i]);
        *sources[i] = 0;
      }
  if (popup->b != NULL)
    {
      g_signal_handlers_disconnect_by_data (popup->b->look, popup);
      gpointer backends[] = { popup->b->audio,      popup->b->network,       popup->b->vpn,
                              popup->b->bluetooth,  popup->b->battery,       popup->b->profiles,
                              popup->b->appearance, popup->b->notifications, popup->b->taskbar,
                              popup->b->drives };

      for (guint i = 0; i < G_N_ELEMENTS (backends); i++)
        g_signal_handlers_disconnect_by_data (backends[i], popup);
    }
  G_OBJECT_CLASS (cc_popup_parent_class)->dispose (object);
  /* After the window's own dispose: hiding it (GTK does on destroy) still asks the backends. */
  popup->b = NULL;
  cc_card_popup_set_part (CC_CARD_POPUP (popup), NULL);
  g_clear_object (&popup->inline_card);
  g_clear_object (&popup->sound_module);
  g_clear_object (&popup->mic_module);
  g_clear_object (&popup->display_module);
  if (popup->tiles_held)
    {
      GtkWidget *tiles[N_TILES];

      tile_widgets (popup, tiles);
      for (guint i = 0; i < N_TILES; i++)
        {
          gtk_widget_destroy (tiles[i]); /* the ones not in a row now */
          g_object_unref (tiles[i]);
        }
      popup->tiles_held = FALSE;
    }
}

static void
cc_popup_finalize (GObject *object)
{
  CcPopup *popup = CC_POPUP (object);

  g_ptr_array_unref (popup->aside);
  g_free (popup->inline_kind);
  g_free (popup->drive_keys);
  g_strfreev (popup->tiles);
  g_free (popup->tiles_property);
  g_array_unref (popup->ddc_buses);
  g_ptr_array_unref (popup->ddc_rows);
  G_OBJECT_CLASS (cc_popup_parent_class)->finalize (object);
}

static void
cc_popup_class_init (CcPopupClass *klass)
{
  CcCardPopupClass *popup_class = CC_CARD_POPUP_CLASS (klass);

  G_OBJECT_CLASS (klass)->dispose = cc_popup_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_popup_finalize;
  popup_class->show_popup = popup_show_popup;
  popup_class->hide_popup = popup_hide_popup;
  popup_class->key_press = popup_key_press;
}

static void
cc_popup_init (CcPopup *popup)
{
  popup->aside = g_ptr_array_new ();
  popup->inline_kind = g_strdup ("");
  popup->confirming = "";
  popup->drive_keys = g_strdup ("");
  popup->ddc_buses = g_array_new (FALSE, FALSE, sizeof (int));
  popup->ddc_rows = g_ptr_array_new ();
}

/* A row of two tiles, as many as there are rows today; place_tiles fills them. */
static GtkWidget *
tile_row (CcPopup *popup)
{
  GtkWidget *row = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 10);

  gtk_box_set_homogeneous (GTK_BOX (row), TRUE);
  gtk_widget_set_no_show_all (row, TRUE); /* shown by place_tiles only */
  gtk_box_pack_start (GTK_BOX (popup->card), row, FALSE, FALSE, 0);
  return row;
}

/* ---- which tiles (cc-tiles) ---- */

static void
tile_widgets (CcPopup *popup, GtkWidget **tiles)
{
  GtkWidget *all[N_TILES] = { popup->wired, popup->wifi,       popup->vpn,    popup->bluetooth, popup->dark,
                              popup->night, popup->power_mode, popup->accent, popup->dnd,       popup->taskbar };

  memcpy (tiles, all, sizeof all);
}

static void
tile_rows (CcPopup *popup, GtkWidget **rows)
{
  GtkWidget *all[N_TILE_ROWS] = { popup->network_row, popup->connections_row, popup->display_row, popup->power_row,
                                  popup->notifications_row };

  memcpy (rows, all, sizeof all);
}

GtkWidget *
cc_popup_tile (CcPopup *popup, const char *id)
{
  GtkWidget *tiles[N_TILES];

  tile_widgets (popup, tiles);
  for (guint i = 0; i < N_TILES; i++)
    if (g_strcmp0 (CC_POPUP_TILE_IDS[i], id) == 0)
      return tiles[i];
  return NULL;
}

/* The tiles of popup->tiles, each in its own row (two tiles to a row, in the fixed order), as Cinnamon's Control
 * Center hides a tile where it is (caramos-looks, _caramosTiles; owner 21/12: Xfce must look like Cinnamon). A lone
 * tile takes its row's whole width (the row is homogeneous); a row with none hides. */
static void
place_tiles (CcPopup *popup)
{
  GtkWidget *tiles[N_TILES], *rows[N_TILE_ROWS];
  guint shown = 0;

  tile_widgets (popup, tiles);
  tile_rows (popup, rows);
  for (guint i = 0; i < N_TILE_ROWS; i++)
    {
      GList *children = gtk_container_get_children (GTK_CONTAINER (rows[i]));

      for (GList *l = children; l != NULL; l = l->next)
        gtk_container_remove (GTK_CONTAINER (rows[i]), l->data); /* each has a reference of ours */
      g_list_free (children);
    }
  for (guint i = 0; i < N_TILES; i++)
    if (popup->tiles == NULL || g_strv_contains ((const char *const *) popup->tiles, CC_POPUP_TILE_IDS[i]))
      {
        gtk_box_pack_start (GTK_BOX (rows[i / 2]), tiles[i], TRUE, TRUE, 0);
        gtk_widget_show_all (tiles[i]);
        shown |= 1u << (i / 2);
      }
  for (guint i = 0; i < N_TILE_ROWS; i++)
    gtk_widget_set_visible (rows[i], (shown & (1u << i)) != 0);
  tahoe_show (popup);
}

void
cc_popup_set_tiles (CcPopup *popup, const char *const *ids)
{
  if (ids == NULL && popup->tiles == NULL)
    return;
  if (ids != NULL && popup->tiles != NULL && g_strv_equal (ids, (const char *const *) popup->tiles))
    return;
  close_inline (popup); /* it sits under a row whose tiles move */
  g_strfreev (popup->tiles);
  popup->tiles = g_strdupv ((char **) ids);
  place_tiles (popup);
  gtk_window_resize (GTK_WINDOW (popup), 1, 1);
}

/* PROPERTY's value as a list of ids: an array's strings, a string alone, NULL for no value or another type. */
static char **
tile_ids_of (const GValue *value)
{
  GPtrArray *ids;

  if (value == NULL || G_VALUE_TYPE (value) == G_TYPE_INVALID)
    return NULL;
  if (G_VALUE_HOLDS_STRING (value))
    {
      char **one = g_new0 (char *, 2);

      one[0] = g_strdup (g_value_get_string (value) != NULL ? g_value_get_string (value) : "");
      return one;
    }
  if (G_VALUE_TYPE (value) != G_TYPE_PTR_ARRAY)
    return NULL;
  ids = g_ptr_array_new ();
  {
    GPtrArray *array = g_value_get_boxed (value);

    for (guint i = 0; array != NULL && i < array->len; i++)
      {
        const GValue *item = g_ptr_array_index (array, i);

        if (item != NULL && G_VALUE_HOLDS_STRING (item) && g_value_get_string (item) != NULL)
          g_ptr_array_add (ids, g_value_dup_string (item));
      }
  }
  g_ptr_array_add (ids, NULL);
  return (char **) g_ptr_array_free (ids, FALSE);
}

static void
read_tiles (CcPopup *popup)
{
  GValue value = G_VALUE_INIT;
  char **ids = NULL;

  if (xfconf_channel_get_property (popup->channel, popup->tiles_property, &value))
    {
      ids = tile_ids_of (&value);
      g_value_unset (&value);
    }
  cc_popup_set_tiles (popup, (const char *const *) ids);
  g_strfreev (ids);
}

static void
on_tiles_changed (XfconfChannel *channel, const char *property, const GValue *value, gpointer user_data)
{
  CcPopup *popup = user_data;

  if (g_strcmp0 (property, popup->tiles_property) == 0)
    read_tiles (popup);
}

static void
stop_following (CcPopup *popup)
{
  if (popup->channel == NULL)
    return;
  g_signal_handlers_disconnect_by_data (popup->channel, popup);
  popup->channel = NULL;
  cc_xfconf_stop ();
}

static void
on_xfconf_gone (gpointer data)
{
  stop_following (data);
}

void
cc_popup_follow_settings (CcPopup *popup, const char *property_base)
{
  if (popup->tiles_property != NULL || property_base == NULL || *property_base != '/'
      || !cc_xfconf_start ("xfce4-panel"))
    return;
  popup->channel = xfconf_channel_get ("xfce4-panel");
  popup->tiles_property = g_strdup_printf ("%s/%s", property_base, CC_POPUP_TILES);
  g_signal_connect (popup->channel, "property-changed", G_CALLBACK (on_tiles_changed), popup);
  cc_xfconf_watch (on_xfconf_gone, popup);
  read_tiles (popup);
}

/* "Thứ ba, 15 tháng 12" (or "Tuesday, December 15") and "Âm lịch: mùng 7 tháng 11 năm Bính Ngọ" for today. */
static void
set_quick_dates (CcPopup *popup)
{
  GDateTime *now = g_date_time_new_now_local ();
  GDate *today = g_date_new_dmy (g_date_time_get_day_of_month (now), g_date_time_get_month (now),
                                 g_date_time_get_year (now));
  char *time_language = cc_lunar_time_language ();
  char *text, *weekday, *day;

  if (cc_lunar_is_vietnamese (time_language))
    {
      weekday = g_date_time_format (now, "%A");
      day = cc_vietnamese_day_and_month (today);
      text = g_strdup_printf ("%s, %s", weekday != NULL ? weekday : "", day);
      g_free (weekday);
      g_free (day);
    }
  else
    text = g_date_time_format (now, "%A, %B %-d");
  gtk_label_set_text (GTK_LABEL (popup->quick_date), text != NULL ? text : "");
  g_free (text);
  text = cc_lunar_text (today, g_get_language_names ()[0]);
  gtk_label_set_text (GTK_LABEL (popup->quick_lunar), text);
  g_free (text);
  g_free (time_language);
  g_date_free (today);
  g_date_time_unref (now);
}

/* The Tahoe layout's glass module: TITLE over the sliders it gets (set_tahoe). */
static GtkWidget *
module_new (const char *title)
{
  GtkWidget *module = cc_styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 7), "caramos-cc-module", NULL);

  gtk_box_pack_start (GTK_BOX (module), cc_label_new (title, "caramos-cc-module-title", FALSE), FALSE, FALSE, 0);
  gtk_widget_show_all (module);
  return g_object_ref_sink (module);
}

/* WIDGET out of its parent, into BOX (NULL: nowhere, kept by our reference). */
static void
move_to (GtkWidget *widget, GtkWidget *box)
{
  GtkWidget *parent = gtk_widget_get_parent (widget);

  if (parent == box)
    return;
  g_object_ref (widget);
  if (parent != NULL)
    gtk_container_remove (GTK_CONTAINER (parent), widget);
  if (box != NULL)
    gtk_box_pack_start (GTK_BOX (box), widget, FALSE, FALSE, 0);
  g_object_unref (widget);
}

/* The display module shows while its brightness slider or a monitor's (DDC) does. */
static void
update_display_module (CcPopup *popup)
{
  GList *ddc;

  if (popup->display_module == NULL || popup->quick != LAYOUT_TAHOE)
    return;
  ddc = gtk_container_get_children (GTK_CONTAINER (popup->ddc_box));
  gtk_widget_set_visible (popup->display_module, gtk_widget_get_visible (popup->brightness) || ddc != NULL);
  g_list_free (ddc);
}

static void
on_display_part_changed (GtkWidget *widget, GParamSpec *pspec, gpointer data)
{
  update_display_module (data);
}

/* The Tahoe layout as CaramOS Looks' Cinnamon applet of "Kính kiểu macOS" sets it out (apply.py, _caramosTahoe): the
 * toggles as glass capsules whose round badge switches them and whose words open the details; a glass module for
 * each kind of slider, its name on top, no number, the icon at both ends; the round buttons last, in the middle,
 * without the battery. Back: every part where it was. */
static void
set_tahoe (CcPopup *popup, gboolean tahoe)
{
  GtkWidget *tiles[N_TILES];
  GtkWidget *sliders[] = { popup->volume, popup->mic, popup->brightness };
  GtkWidget *modules[] = { popup->sound_module, popup->mic_module, popup->display_module };
  GtkWidget *rows[N_TILE_ROWS];
  GList *ddc = gtk_container_get_children (GTK_CONTAINER (popup->ddc_box));

  tile_rows (popup, rows);
  tile_widgets (popup, tiles);
  for (guint i = 0; i < N_TILES; i++)
    cc_tile_set_badge (tiles[i], tahoe);
  for (guint i = 0; i < G_N_ELEMENTS (sliders); i++)
    {
      cc_slider_row_set_tahoe (sliders[i], tahoe);
      move_to (sliders[i], tahoe ? modules[i] : popup->card);
    }
  for (GList *l = ddc; l != NULL; l = l->next)
    cc_slider_row_set_tahoe (l->data, tahoe);
  g_list_free (ddc);
  move_to (popup->ddc_box, tahoe ? popup->display_module : popup->card);
  for (guint i = 0; i < G_N_ELEMENTS (modules); i++)
    move_to (modules[i], tahoe ? popup->card : NULL);
  /* Tahoe's sizes on Cinnamon (tahoe.css): 12 px between the parts and between two tiles; a 384 px column in 8 px
   * of free space (the card's padding, CaramOS Looks' CSS), no card drawn. */
  gtk_box_set_spacing (GTK_BOX (popup->card), tahoe ? 12 : 8);
  for (guint i = 0; i < N_TILE_ROWS; i++)
    gtk_box_set_spacing (GTK_BOX (rows[i]), tahoe ? 12 : 10);
  gtk_widget_set_size_request (popup->card, tahoe ? CC_POPUP_TAHOE_WIDTH : CC_POPUP_CARD_WIDTH, -1);
  /* Tahoe's round buttons: in the middle, 42 px apart (its spacing on Cinnamon). */
  gtk_box_set_spacing (GTK_BOX (popup->header_buttons), tahoe ? 42 : 8);

  gtk_box_set_child_packing (GTK_BOX (popup->header), popup->header_buttons, tahoe, FALSE, 0,
                             tahoe ? GTK_PACK_START : GTK_PACK_END);
  gtk_widget_set_halign (popup->header_buttons, tahoe ? GTK_ALIGN_CENTER : GTK_ALIGN_FILL);
}

/* cc-icons-1: the icons at the sizes of the Cinnamon applet's layout (icon-size in its stylesheet, quick/style.css,
 * tahoe.css), drawn at that size: the look's CSS scaled a 16 px icon before, blurred, and the icon theme may draw
 * another picture at the bigger size (MacTahoe's settings button: switches at 22 px, a gear at 16; owner 21/12). */
static void
set_icon_sizes (CcPopup *popup, int layout)
{
  GtkWidget *tiles[N_TILES];
  GList *buttons = gtk_container_get_children (GTK_CONTAINER (popup->header_buttons));

  tile_widgets (popup, tiles);
  for (guint i = 0; i < N_TILES; i++)
    cc_tile_set_icon_size (tiles[i], layout == LAYOUT_TAHOE ? 18 : layout == LAYOUT_QUICK ? 20 : 16);
  for (GList *l = buttons; l != NULL; l = l->next)
    cc_round_button_set_icon_size (l->data, layout == LAYOUT_TAHOE ? 22 : layout == LAYOUT_QUICK ? 16 : 15);
  g_list_free (buttons);
}

/* What a gtk_widget_show_all of the card (build, the monitors' sliders) shows again: in the Tahoe layout the numbers
 * and the arrows stay hidden, the display module shows with its sliders only. */
static void
tahoe_show (CcPopup *popup)
{
  GtkWidget *tiles[N_TILES];
  GtkWidget *sliders[] = { popup->volume, popup->mic, popup->brightness };
  GList *ddc;

  if (popup->quick != LAYOUT_TAHOE)
    return;
  tile_widgets (popup, tiles);
  for (guint i = 0; i < N_TILES; i++)
    {
      cc_tile_set_badge (tiles[i], FALSE); /* again, to hide what show_all showed */
      cc_tile_set_badge (tiles[i], TRUE);
    }
  for (guint i = 0; i < G_N_ELEMENTS (sliders); i++)
    cc_slider_row_set_tahoe (sliders[i], TRUE);
  ddc = gtk_container_get_children (GTK_CONTAINER (popup->ddc_box));
  for (GList *l = ddc; l != NULL; l = l->next)
    cc_slider_row_set_tahoe (l->data, TRUE);
  g_list_free (ddc);
  update_display_module (popup);
}

/* Under the new CaramOS look's quick settings (cc_look_quick) the card is laid out as its mockups: the header, the
 * tiles, the sliders, the USB drives, then today and its lunar date; the card stands 8 px from the screen's edge and
 * from the panel. Under "Kính kiểu macOS" (cc_look_tahoe) as Tahoe: the tiles, the glass modules, the USB drives, the
 * round buttons (set_tahoe). Otherwise CaramOS's own order: the header, the USB drives, the sliders, the tiles. */
static void
apply_look (CcPopup *popup)
{
  gboolean quick = cc_look_quick (popup->b->look);
  int layout = cc_look_tahoe (popup->b->look) ? LAYOUT_TAHOE : quick ? LAYOUT_QUICK : LAYOUT_CARAMOS;
  GtkWidget *rows[] = { popup->network_row, popup->connections_row, popup->display_row, popup->power_row,
                        popup->notifications_row };
  GtkWidget *sliders[] = { popup->volume, popup->mic, popup->brightness, popup->ddc_box };
  GtkWidget *modules[] = { popup->sound_module, popup->mic_module, popup->display_module };
  GPtrArray *order;

  /* On the screen's edge, as the Cinnamon applet's popup (POPUP_EDGE_MARGIN 0; Tahoe's padding is its gap); the quick
   * settings' 8 px off it, as their stylesheet there. Before, CaramOS's card and Windows 11's stood 4 px off. */
  cc_card_popup_set_margins (CC_CARD_POPUP (popup), layout == LAYOUT_QUICK ? cc_look_popup_edge (popup->b->look) : 0,
                             cc_look_popup_gap (popup->b->look));
  cc_set_class (GTK_WIDGET (popup), "caramos-cc-quick", quick);
  cc_set_class (GTK_WIDGET (popup), "caramos-cc-tahoe", layout == LAYOUT_TAHOE);
  set_icon_sizes (popup, layout);
  if (quick)
    set_quick_dates (popup);
  gtk_widget_set_visible (popup->quick_date, quick);
  gtk_widget_set_visible (popup->quick_lunar, quick);
  if (popup->quick == layout)
    return;
  close_inline (popup); /* it sits under a row that moves */
  if (popup->quick == LAYOUT_TAHOE || layout == LAYOUT_TAHOE)
    set_tahoe (popup, layout == LAYOUT_TAHOE);
  popup->quick = layout;
  tahoe_show (popup);
  apply_visibility (popup);
  order = g_ptr_array_new ();
  if (layout != LAYOUT_TAHOE)
    g_ptr_array_add (order, popup->header);
  if (layout == LAYOUT_CARAMOS)
    g_ptr_array_add (order, popup->drives);
  for (guint i = 0; i < G_N_ELEMENTS (sliders) && layout == LAYOUT_CARAMOS; i++)
    g_ptr_array_add (order, sliders[i]);
  for (guint i = 0; i < G_N_ELEMENTS (rows); i++)
    g_ptr_array_add (order, rows[i]);
  for (guint i = 0; i < G_N_ELEMENTS (sliders) && layout == LAYOUT_QUICK; i++)
    g_ptr_array_add (order, sliders[i]);
  for (guint i = 0; i < G_N_ELEMENTS (modules) && layout == LAYOUT_TAHOE; i++)
    g_ptr_array_add (order, modules[i]);
  if (layout != LAYOUT_CARAMOS)
    g_ptr_array_add (order, popup->drives);
  if (layout == LAYOUT_TAHOE)
    g_ptr_array_add (order, popup->header);
  g_ptr_array_add (order, popup->quick_date);
  g_ptr_array_add (order, popup->quick_lunar);
  for (guint i = 0; i < order->len; i++)
    gtk_box_reorder_child (GTK_BOX (popup->card), g_ptr_array_index (order, i), (int) i);
  g_ptr_array_free (order, TRUE);
}

static void
build (CcPopup *popup)
{
  GtkWidget *buttons, *drives_head;
  const struct
  {
    const char *icon_name, *tooltip;
    GCallback action;
  } header_buttons[] = {
    { "camera-photo-symbolic", _("Take a screenshot"), G_CALLBACK (on_screenshot) },
    { "preferences-system-symbolic", _("Open system settings"), G_CALLBACK (on_settings) },
    { "system-lock-screen-symbolic", _("Lock screen"), G_CALLBACK (on_lock) },
    { "system-shutdown-symbolic", _("Open power menu"), G_CALLBACK (on_power_menu) },
  };
  gpointer sources[] = { popup->b->audio,      popup->b->network,       popup->b->vpn,     popup->b->bluetooth,
                         popup->b->battery,    popup->b->profiles,      popup->b->appearance,
                         popup->b->notifications, popup->b->taskbar, popup->b->drives };

  /* The window and its card: cc-popupbase.h, as the clock's calendar. */
  popup->card = cc_card_popup_card (CC_CARD_POPUP (popup));
  gtk_widget_set_size_request (popup->card, CC_POPUP_CARD_WIDTH, -1);
  popup->inline_card = g_object_ref_sink (cc_inline_card_new (G_CALLBACK (on_inline_close), popup));
  cc_card_popup_set_part (CC_CARD_POPUP (popup), popup->inline_card);

  /* Header: battery, then screenshot, settings, lock and the power menu. */
  popup->header = cc_styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8), "caramos-cc-header", NULL);
  popup->pill = cc_pill_new (G_CALLBACK (on_pill), popup);
  gtk_box_pack_start (GTK_BOX (popup->header), popup->pill, FALSE, FALSE, 0);
  buttons = popup->header_buttons = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
  for (guint i = 0; i < G_N_ELEMENTS (header_buttons); i++)
    gtk_box_pack_start (GTK_BOX (buttons),
                        cc_round_button (header_buttons[i].icon_name, header_buttons[i].tooltip,
                                         header_buttons[i].action, popup),
                        FALSE, FALSE, 0);
  gtk_box_pack_end (GTK_BOX (popup->header), buttons, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->header, FALSE, FALSE, 0);

  /* USB drives and memory cards, while one is plugged in (ticket H-1195): open it, or remove it safely. */
  popup->drives = cc_styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 2), "caramos-cc-inline-card", "caramos-cc-drives",
                             NULL);
  drives_head = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
  gtk_box_pack_start (GTK_BOX (drives_head),
                      cc_icon_new (CC_ICON ("drive-removable-media-symbolic"), 16, "caramos-cc-inline-head-icon"),
                      FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (drives_head), cc_label_new (_("USB drives and memory cards"), "caramos-cc-inline-title",
                                                           TRUE),
                      TRUE, TRUE, 0);
  gtk_box_pack_start (GTK_BOX (popup->drives), drives_head, FALSE, FALSE, 0);
  popup->drive_rows = gtk_box_new (GTK_ORIENTATION_VERTICAL, 1);
  gtk_box_pack_start (GTK_BOX (popup->drives), popup->drive_rows, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->drives, FALSE, FALSE, 0);

  /* Sliders. */
  popup->volume = cc_slider_row_new ("audio-volume-high-symbolic", _("Volume"), output_changed, popup,
                                     G_CALLBACK (on_output_more));
  cc_slider_row_set_icon_handler (popup->volume, G_CALLBACK (mute_output), popup);
  popup->mic = cc_slider_row_new ("microphone-sensitivity-high-symbolic", _("Microphone"), input_changed, popup,
                                  G_CALLBACK (on_input_more));
  cc_slider_row_set_icon_handler (popup->mic, G_CALLBACK (mute_input), popup);
  popup->brightness = cc_slider_row_new ("display-brightness-symbolic", _("Brightness"), brightness_changed, popup,
                                         NULL);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->volume, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->mic, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->brightness, FALSE, FALSE, 0);
  /* External monitors' brightness (ticket H-1183): a slider for each monitor that answers DDC/CI. */
  popup->ddc_box = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->ddc_box, FALSE, FALSE, 0);
  /* The Tahoe layout's modules (set_tahoe): Cinnamon's applet names them so. */
  popup->sound_module = module_new (P_("Sound"));
  popup->mic_module = module_new (P_("Mic"));
  popup->display_module = module_new (P_("Display"));
  g_signal_connect (popup->brightness, "notify::visible", G_CALLBACK (on_display_part_changed), popup);

  /* Tiles, two per row. */
  popup->wired = cc_tile_new (CC_ICON ("network-wired-symbolic"), _("Wired network"), _("Checking…"),
                              G_CALLBACK (on_wired), G_CALLBACK (on_wired_more), popup);
  popup->wifi = cc_tile_new (CC_ICON ("network-wireless-symbolic"), _("Wi‑Fi"), _("Checking…"),
                             G_CALLBACK (on_wifi), G_CALLBACK (on_wifi_more), popup);
  popup->vpn = cc_tile_new (CC_ICON ("network-vpn-symbolic"), _("VPN"), _("Not connected"), G_CALLBACK (on_vpn),
                            G_CALLBACK (on_vpn_more), popup);
  popup->bluetooth = cc_tile_new (CC_ICON ("bluetooth-symbolic"), _("Bluetooth"), _("Checking…"),
                                  G_CALLBACK (on_bluetooth), G_CALLBACK (on_bluetooth_more), popup);
  popup->dark = cc_tile_new ((const char *const[]){ "dark-mode-symbolic", "weather-clear-night-symbolic", NULL },
                             _("Dark mode"), _("Disabled"), G_CALLBACK (on_dark), NULL, popup);
  popup->night = cc_tile_new ((const char *const[]){ "night-light-symbolic", "weather-clear-night-symbolic", NULL },
                              _("Night Light"), _("Disabled"), G_CALLBACK (on_night), NULL, popup);
  /* Unity's Humanity has no preferences-system-power-symbolic; Adwaita, which it inherits, has the profile's. */
  popup->power_mode = cc_tile_new ((const char *const[]){ "preferences-system-power-symbolic",
                                                          "power-profile-balanced-symbolic", NULL },
                                   _("Power mode"), _("Loading…"), G_CALLBACK (on_power_mode), G_CALLBACK (on_power_mode),
                                   popup);
  popup->accent = cc_tile_new ((const char *const[]){ "preferences-color-symbolic", "color-select-symbolic",
                                                      "applications-graphics-symbolic", NULL },
                               _("Accent colour"), "", G_CALLBACK (on_accent), NULL, popup);
  /* Do not disturb (ticket H-1179): xfce4-notifyd keeps notifications without showing them. */
  popup->dnd = cc_tile_new ((const char *const[]){ "notifications-disabled-symbolic",
                                                   "preferences-system-notifications-symbolic", NULL },
                            _("Do not disturb"), _("Disabled"), G_CALLBACK (on_dnd), NULL, popup);
  /* The taskbar's middle island in the middle or next to the menu (ticket H-1181). */
  /* With CaramOS Looks the slot opens it, as Cinnamon's Control Center does (its _lookTile): its looks lay the taskbar
   * out themselves, so the Taskbar tile only said "Unavailable" there (QA 20/12). "CaramOS Looks" is the app's name. */
  popup->looks_tile = cc_look_installed (popup->b->look);
  popup->taskbar = popup->looks_tile
                       ? cc_tile_new (CC_ICON ("applications-graphics-symbolic"), "CaramOS Looks", "CaramOS",
                                      G_CALLBACK (on_taskbar), NULL, popup)
                       : cc_tile_new (CC_ICON ("format-justify-center-symbolic"), _("Taskbar"), "",
                                      G_CALLBACK (on_taskbar), NULL, popup);
  popup->network_row = tile_row (popup);
  popup->connections_row = tile_row (popup);
  popup->display_row = tile_row (popup);
  popup->power_row = tile_row (popup);
  popup->notifications_row = tile_row (popup);
  /* The tiles leave their rows and come back (cc-tiles): each has a reference of ours. */
  popup->tiles_held = TRUE;
  {
    GtkWidget *tiles[N_TILES];

    tile_widgets (popup, tiles);
    for (guint i = 0; i < N_TILES; i++)
      g_object_ref_sink (tiles[i]);
  }
  place_tiles (popup);

  /* The new CaramOS look's quick settings end with today and its lunar date (apply_look shows them). */
  popup->quick_date = cc_label_new ("", "caramos-cc-quick-date", FALSE);
  popup->quick_lunar = cc_label_new ("", "caramos-cc-quick-lunar", FALSE);
  gtk_label_set_line_wrap (GTK_LABEL (popup->quick_lunar), TRUE);
  gtk_label_set_max_width_chars (GTK_LABEL (popup->quick_lunar), 1);
  gtk_widget_set_no_show_all (popup->quick_date, TRUE);
  gtk_widget_set_no_show_all (popup->quick_lunar, TRUE);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->quick_date, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (popup->card), popup->quick_lunar, FALSE, FALSE, 0);
  popup->quick = -1;
  apply_look (popup);
  g_signal_connect_swapped (popup->b->look, "changed", G_CALLBACK (apply_look), popup);

  gtk_widget_show_all (popup->card);
  gtk_widget_hide (popup->brightness);
  gtk_widget_hide (popup->pill);
  tahoe_show (popup);
  /* cc-popupbase shows the window with gtk_widget_show_all: the Tahoe layout's hidden parts again after it. */
  g_signal_connect_after (popup, "show", G_CALLBACK (tahoe_show), NULL);
  for (guint i = 0; i < G_N_ELEMENTS (sources); i++)
    g_signal_connect_swapped (sources[i], "changed", G_CALLBACK (refresh), popup);
  g_signal_connect (popup->b->drives, "removed", G_CALLBACK (on_drive_removed), popup);
  g_signal_connect (popup->b->drives, "writing", G_CALLBACK (on_drive_writing), popup);
  refresh (popup);
}

CcPopup *
cc_popup_new (CcBackends *backends)
{
  CcPopup *popup = g_object_new (CC_TYPE_POPUP, "type", GTK_WINDOW_POPUP, NULL);

  gtk_window_set_title (GTK_WINDOW (popup), _("CaramOS Control Center"));
  popup->b = backends;
  build (popup);
  return popup;
}
