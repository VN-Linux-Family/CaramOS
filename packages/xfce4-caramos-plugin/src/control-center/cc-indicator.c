/*
 * CaramOS Control Center for the Xfce panel: the Control Center's button in the taskbar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-indicator.h.
 */

#include <math.h>

#include <string.h>
#include <xfconf/xfconf.h>

#include "cc-i18n.h"
#include "cc-indicator.h"
#include "cc-popupbase.h"
#include "cc-status.h"
#include "cc-text.h"
#include "cc-util.h"
#include "cc-widgets.h"
#include "cc-xfconf.h"

/* The settings of CaramOS Looks (cc-status.h), GObject properties of the indicator bound to the plugin's xfconf
 * properties. Each is only read: no notify is ever emitted (G_PARAM_EXPLICIT_NOTIFY), so the binding never writes a
 * value back, and a value the indicator does not know stays as CaramOS Looks wrote it. */
enum
{
  PROP_0,
  PROP_SHOW_NETWORK,
  PROP_SHOW_VOLUME,
  PROP_SHOW_BLUETOOTH,
  PROP_SHOW_VPN,
  PROP_SHOW_MIC,
  PROP_VOLUME_PERCENT,
  PROP_BATTERY_PERCENT,
  PROP_BATTERY_CHARGING,
  PROP_BATTERY_LOW,
  PROP_BATTERY_LOW_AT,
  PROP_NOTIFY_COUNT,
  PROP_NOTIFY_SUMMARY,
  N_PROPS
};
static GParamSpec *props[N_PROPS];

/* The string settings' words (cc-status.h). */
static const char *const *const WORDS[N_PROPS] = {
  [PROP_SHOW_BLUETOOTH] = CC_STATUS_BLUETOOTH_WORDS,
  [PROP_SHOW_VPN] = CC_STATUS_ACTIVE_WORDS,
  [PROP_SHOW_MIC] = CC_STATUS_ACTIVE_WORDS,
  [PROP_BATTERY_PERCENT] = CC_STATUS_BATTERY_PERCENT_WORDS,
  [PROP_BATTERY_CHARGING] = CC_STATUS_BATTERY_CHARGING_WORDS,
  [PROP_BATTERY_LOW] = CC_STATUS_BATTERY_LOW_WORDS,
  [PROP_NOTIFY_COUNT] = CC_STATUS_NOTIFY_COUNT_WORDS,
};

struct _CcIndicator
{
  GtkButton parent_instance;

  CcAudioBackend *audio;
  CcNetworkBackend *network;
  CcVpnBackend *vpn;
  CcBatteryBackend *battery;
  CcNotifications *notifications;
  CcDrivesBackend *drives;
  CcLook *look;
  CcBluetoothBackend *bluetooth;
  CcNotifyLog *notify_log;
  CcAppearance *appearance;
  CcIndicatorClicked on_click;
  gpointer user_data;
  GtkWidget *time, *network_icon, *vpn_icon, *bluetooth_icon, *mic, *volume, *quiet, *usb;
  GtkWidget *volume_box, *volume_label;
  GtkWidget *battery_box, *battery_icon, *battery_label, *battery_bolt;
  GtkWidget *notify_box, *notify_bell, *notify_label, *notify_pill;
  CcCardPopup *summary; /* made the first time it shows */
  GtkWidget *summary_label;
  gboolean popup_open, calendar_open;

  GValue settings[N_PROPS];
  XfconfChannel *channel; /* xfce4-panel's, while the settings follow it */
  char *property_base;
  gboolean xfconf_started;
};

G_DEFINE_FINAL_TYPE (CcIndicator, cc_indicator, GTK_TYPE_BUTTON)

static gboolean
any_vpn_active (CcVpnBackend *vpn)
{
  GPtrArray *profiles = cc_vpn_backend_profiles (vpn);

  for (guint i = 0; profiles != NULL && i < profiles->len; i++)
    if (((CcVpnProfile *) g_ptr_array_index (profiles, i))->active)
      return TRUE;
  return FALSE;
}

static gboolean
setting_on (CcIndicator *indicator, guint prop)
{
  return g_value_get_boolean (&indicator->settings[prop]);
}

static guint
setting_word (CcIndicator *indicator, guint prop)
{
  return cc_status_word (WORDS[prop], g_value_get_string (&indicator->settings[prop]));
}

static gboolean
any_bluetooth_connected (const CcBluetoothState *state)
{
  for (guint i = 0; state->devices != NULL && i < state->devices->len; i++)
    if (((CcBluetoothDevice *) g_ptr_array_index (state->devices, i))->connected)
      return TRUE;
  return FALSE;
}

static gboolean
counts_notifications (CcIndicator *indicator)
{
  return setting_word (indicator, PROP_NOTIFY_COUNT) != CC_STATUS_NOTIFY_NONE
         || setting_on (indicator, PROP_NOTIFY_SUMMARY);
}

static gboolean
on_summary_release (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  CcIndicator *indicator = user_data;

  if (event->button == 1 && indicator->on_click != NULL)
    indicator->on_click (indicator, event->time, indicator->user_data);
  return TRUE;
}

/* The small card above the right island that says how many notifications are unread (notify-summary). */
static void
update_summary (CcIndicator *indicator, const char *text, gboolean wanted)
{
  GdkRectangle anchor;

  if (!wanted || indicator->popup_open || indicator->calendar_open || !gtk_widget_get_mapped (GTK_WIDGET (indicator))
      || !cc_indicator_anchor (indicator, &anchor))
    {
      if (indicator->summary != NULL)
        cc_card_popup_hide (indicator->summary);
      return;
    }
  if (indicator->summary == NULL)
    {
      GtkWidget *card;

      indicator->summary = cc_card_popup_new (text);
      cc_card_popup_set_grabs (indicator->summary, FALSE);
      cc_set_class (GTK_WIDGET (indicator->summary), "caramos-cc-notify-summary", TRUE);
      card = cc_card_popup_card (indicator->summary);
      indicator->summary_label = cc_label_new ("", "caramos-cc-notify-summary-text", FALSE);
      gtk_box_pack_start (GTK_BOX (card), indicator->summary_label, FALSE, FALSE, 0);
      gtk_widget_add_events (GTK_WIDGET (indicator->summary), GDK_BUTTON_RELEASE_MASK);
      g_signal_connect (indicator->summary, "button-release-event", G_CALLBACK (on_summary_release), indicator);
    }
  gtk_label_set_text (GTK_LABEL (indicator->summary_label), text);
  cc_card_popup_set_dark (indicator->summary, cc_appearance_is_dark (indicator->appearance));
  cc_card_popup_set_margins (indicator->summary, cc_look_popup_edge (indicator->look),
                             cc_look_popup_gap (indicator->look));
  cc_card_popup_show (indicator->summary, &anchor, GDK_CURRENT_TIME);
}

/* The notification part: a bell with the count, the count alone, or "3 new" (notify-count), and the summary. */
static void
update_notifications (CcIndicator *indicator, gboolean quiet)
{
  guint mode = setting_word (indicator, PROP_NOTIFY_COUNT);
  guint unread;
  char *count, *words;

  cc_notify_log_set_active (indicator->notify_log, counts_notifications (indicator));
  unread = cc_notify_log_unread (indicator->notify_log);
  count = unread > 99 ? g_strdup ("99+") : g_strdup_printf ("%u", unread);
  words = g_strdup_printf (P_ ("%d new notifications"), (int) MIN (unread, 999));
  gtk_widget_set_visible (indicator->notify_box, unread > 0
                                                     && (mode == CC_STATUS_NOTIFY_NUMBER
                                                         || (mode == CC_STATUS_NOTIFY_BELL && !quiet)));
  /* While Do not disturb is on its crossed bell stands for the bell: the count follows it. */
  gtk_widget_set_visible (indicator->notify_bell, !quiet);
  gtk_widget_set_visible (indicator->notify_label, mode == CC_STATUS_NOTIFY_NUMBER);
  gtk_label_set_text (GTK_LABEL (indicator->notify_label), count);
  gtk_widget_set_visible (indicator->notify_pill, unread > 0 && mode == CC_STATUS_NOTIFY_PILL);
  gtk_label_set_text (GTK_LABEL (indicator->notify_pill), words);
  update_summary (indicator, words, setting_on (indicator, PROP_NOTIFY_SUMMARY) && unread > 0 && !quiet);
  g_free (count);
  g_free (words);
}

/* The battery part, as cc_battery_view says. */
static void
update_battery (CcIndicator *indicator, const CcBattery *battery)
{
  CcBatteryView view;
  char *percent = g_strdup_printf ("%d%%", (int) nearbyint (battery->percentage));

  cc_battery_view (battery, setting_word (indicator, PROP_BATTERY_PERCENT),
                   setting_word (indicator, PROP_BATTERY_CHARGING), setting_word (indicator, PROP_BATTERY_LOW),
                   cc_status_low_at (g_value_get_uint (&indicator->settings[PROP_BATTERY_LOW_AT])), &view);
  gtk_widget_set_visible (indicator->battery_box, view.box);
  gtk_widget_set_visible (indicator->battery_icon, view.icon);
  gtk_widget_set_visible (indicator->battery_label, view.label);
  gtk_widget_set_visible (indicator->battery_bolt, view.bolt);
  cc_set_class (indicator->battery_box, "caramos-cc-battery-charging", view.charging);
  cc_set_class (indicator->battery_box, "caramos-cc-battery-low", view.low);
  cc_set_class (indicator->battery_box, "caramos-cc-battery-critical", view.critical);
  if (battery->present)
    {
      cc_icon_set (indicator->battery_icon, CC_ICON (view.icon_name));
      gtk_label_set_text (GTK_LABEL (indicator->battery_label), percent);
    }
  cc_battery_view_clear (&view);
  g_free (percent);
}

void
cc_indicator_update (CcIndicator *indicator)
{
  const CcNetworkState *network = cc_network_backend_state (indicator->network);
  const char *kind = network->primary_type != NULL ? network->primary_type : "";
  const CcAudioDevice *output = cc_audio_state_device (cc_audio_backend_state (indicator->audio), "output");
  const CcBattery *battery = cc_battery_backend_battery (indicator->battery);
  GPtrArray *drives = cc_drives_backend_drives (indicator->drives);
  const CcBluetoothState *bluetooth = cc_bluetooth_backend_state (indicator->bluetooth);
  gboolean quiet = cc_notifications_quiet (indicator->notifications);
  GString *lines = g_string_new (_("CaramOS Control Center"));
  gboolean time_shown = cc_look_date_lunar (indicator->look);
  char *text;

  /* The new CaramOS look's clock is the date pill: the time starts the status pill (the clock's minute updates it). */
  gtk_widget_set_visible (indicator->time, time_shown);
  if (time_shown)
    {
      GDateTime *now = g_date_time_new_now_local ();

      text = g_date_time_format (now, "%H:%M");
      gtk_label_set_text (GTK_LABEL (indicator->time), text != NULL ? text : "");
      g_free (text);
      g_date_time_unref (now);
    }

  cc_icon_set (indicator->network_icon,
               CC_ICON (*kind == '\0'                       ? "network-offline-symbolic"
                        : g_strcmp0 (kind, "ethernet") == 0 ? "network-wired-symbolic"
                        : g_strcmp0 (kind, "wifi") == 0     ? "network-wireless-symbolic"
                                                            : "network-transmit-receive-symbolic"));
  gtk_widget_set_visible (indicator->network_icon, setting_on (indicator, PROP_SHOW_NETWORK));
  gtk_widget_set_visible (indicator->vpn_icon,
                          setting_word (indicator, PROP_SHOW_VPN) == 0 && any_vpn_active (indicator->vpn));
  gtk_widget_set_visible (indicator->bluetooth_icon,
                          cc_status_bluetooth_shown (setting_word (indicator, PROP_SHOW_BLUETOOTH),
                                                     bluetooth->available && bluetooth->powered,
                                                     any_bluetooth_connected (bluetooth)));
  gtk_widget_set_visible (indicator->mic,
                          setting_word (indicator, PROP_SHOW_MIC) == 0 && cc_audio_backend_recording (indicator->audio));
  cc_icon_set (indicator->volume, CC_ICON (output != NULL ? cc_volume_icon (output->volume, output->muted, FALSE)
                                                          : "audio-volume-muted-symbolic"));
  gtk_widget_set_visible (indicator->volume_box, setting_on (indicator, PROP_SHOW_VOLUME));
  gtk_widget_set_visible (indicator->volume_label, setting_on (indicator, PROP_VOLUME_PERCENT));
  text = g_strdup_printf ("%d%%", output != NULL && !output->muted ? (int) nearbyint (MAX (output->volume, 0.0) * 100)
                                                                   : 0);
  gtk_label_set_text (GTK_LABEL (indicator->volume_label), text);
  g_free (text);
  gtk_widget_set_visible (indicator->quiet, quiet);
  update_notifications (indicator, quiet);
  gtk_widget_set_visible (indicator->usb, drives->len > 0);
  update_battery (indicator, battery);
  /* Pointing at the button says what the icons show (ticket H-1205 asked for a network icon, not knowing the
   * screen-shaped one is the wired network). */
  text = cc_network_text (network);
  g_string_append_printf (lines, "\n%s", text);
  g_free (text);
  if (battery->present)
    {
      text = cc_battery_text (battery);
      g_string_append_printf (lines, "\n%s: %s", _("Battery"), text);
      g_free (text);
    }
  gtk_widget_set_tooltip_text (GTK_WIDGET (indicator), lines->str);
  g_string_free (lines, TRUE);
  g_ptr_array_unref (drives);
}

static gboolean
on_scroll (GtkWidget *widget, GdkEventScroll *event, gpointer user_data)
{
  const char *direction = event->direction == GDK_SCROLL_UP     ? "up"
                          : event->direction == GDK_SCROLL_DOWN ? "down"
                                                                : NULL;

  if (direction != NULL)
    cc_spawn ((const char *const[]){ CC_VOLUME_COMMAND, direction, NULL });
  return TRUE;
}

static gboolean
on_button_release (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  CcIndicator *indicator = CC_INDICATOR (widget);

  if (cc_button_release_is_menu (widget))
    return FALSE; /* the click was for Xfce's plugin menu */
  if (indicator->on_click != NULL)
    indicator->on_click (indicator, event->time, indicator->user_data);
  return FALSE;
}

gboolean
cc_indicator_anchor (CcIndicator *indicator, GdkRectangle *rect)
{
  GdkWindow *window = gtk_widget_get_window (GTK_WIDGET (indicator));
  GtkAllocation allocation;
  int x, y;

  if (window == NULL)
    return FALSE;
  gdk_window_get_origin (window, &x, &y);
  gtk_widget_get_allocation (GTK_WIDGET (indicator), &allocation);
  rect->x = x + allocation.x;
  rect->y = y + allocation.y;
  rect->width = allocation.width;
  rect->height = allocation.height;
  return TRUE;
}

GtkWidget *
cc_indicator_volume_image (CcIndicator *indicator)
{
  return indicator->volume;
}

static void
drop (CcIndicator *indicator, gpointer *backend)
{
  if (*backend != NULL)
    {
      g_signal_handlers_disconnect_by_data (*backend, indicator);
      g_clear_object (backend);
    }
}

/* ---- the settings ---- */

static void
reset_setting (CcIndicator *indicator, guint prop)
{
  g_value_reset (&indicator->settings[prop]);
  g_param_value_set_default (props[prop], &indicator->settings[prop]);
}

static void
cc_indicator_set_property (GObject *object, guint prop, const GValue *value, GParamSpec *pspec)
{
  CcIndicator *indicator = CC_INDICATOR (object);

  if (prop == PROP_0 || prop >= N_PROPS)
    {
      G_OBJECT_WARN_INVALID_PROPERTY_ID (object, prop, pspec);
      return;
    }
  g_value_copy (value, g_value_reset (&indicator->settings[prop]));
  if (indicator->network != NULL) /* not while g_object_new sets the defaults */
    cc_indicator_update (indicator);
}

static void
cc_indicator_get_property (GObject *object, guint prop, GValue *value, GParamSpec *pspec)
{
  CcIndicator *indicator = CC_INDICATOR (object);

  if (prop == PROP_0 || prop >= N_PROPS)
    {
      G_OBJECT_WARN_INVALID_PROPERTY_ID (object, prop, pspec);
      return;
    }
  g_value_copy (&indicator->settings[prop], value);
}

/* xfconf's binding does nothing when CaramOS Looks takes a property away (its look without the setting, or
 * "CaramOS cổ điển"): the setting goes back to its default here. */
static void
on_panel_property_changed (XfconfChannel *channel, const char *property, const GValue *value, gpointer user_data)
{
  CcIndicator *indicator = user_data;
  size_t length = strlen (indicator->property_base);

  if (G_VALUE_TYPE (value) != G_TYPE_INVALID || strncmp (property, indicator->property_base, length) != 0
      || property[length] != '/')
    return;
  for (guint prop = 1; prop < N_PROPS; prop++)
    if (strcmp (property + length + 1, g_param_spec_get_name (props[prop])) == 0)
      {
        reset_setting (indicator, prop);
        cc_indicator_update (indicator);
        return;
      }
}

static void
stop_following (CcIndicator *indicator)
{
  if (indicator->channel != NULL)
    {
      xfconf_g_property_unbind_all (indicator);
      g_signal_handlers_disconnect_by_data (indicator->channel, indicator);
      indicator->channel = NULL;
    }
  if (indicator->xfconf_started)
    {
      indicator->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
}

/* The probe found no xfconfd: the settings keep the values they have. */
static void
on_xfconf_gone (gpointer data)
{
  stop_following (data);
}

void
cc_indicator_follow_settings (CcIndicator *indicator, const char *property_base)
{
  if (indicator->property_base != NULL || property_base == NULL || *property_base != '/')
    return;
  indicator->property_base = g_strdup (property_base);
  if (!cc_xfconf_start ("xfce4-panel"))
    return;
  indicator->xfconf_started = TRUE;
  indicator->channel = xfconf_channel_get ("xfce4-panel");
  for (guint prop = 1; prop < N_PROPS; prop++)
    {
      const char *name = g_param_spec_get_name (props[prop]);
      char *path = g_strdup_printf ("%s/%s", property_base, name);

      xfconf_g_property_bind (indicator->channel, path, G_PARAM_SPEC_VALUE_TYPE (props[prop]), indicator, name);
      g_free (path);
    }
  g_signal_connect (indicator->channel, "property-changed", G_CALLBACK (on_panel_property_changed), indicator);
  cc_xfconf_watch (on_xfconf_gone, indicator);
}

void
cc_indicator_set_open_cards (CcIndicator *indicator, gboolean popup, gboolean calendar)
{
  gboolean opened = popup && !indicator->popup_open;

  indicator->popup_open = popup;
  indicator->calendar_open = calendar;
  /* The Control Center's card stands for the notifications: opening it reads them (the count and summary go). */
  if (opened && counts_notifications (indicator))
    cc_notify_log_mark_all_read (indicator->notify_log);
  cc_indicator_update (indicator);
}

static void
cc_indicator_dispose (GObject *object)
{
  CcIndicator *indicator = CC_INDICATOR (object);

  cc_xfconf_unwatch (on_xfconf_gone, indicator);
  stop_following (indicator);
  if (indicator->summary != NULL)
    {
      gtk_widget_destroy (GTK_WIDGET (indicator->summary));
      indicator->summary = NULL;
    }

  drop (indicator, (gpointer *) &indicator->audio);
  drop (indicator, (gpointer *) &indicator->network);
  drop (indicator, (gpointer *) &indicator->vpn);
  drop (indicator, (gpointer *) &indicator->battery);
  drop (indicator, (gpointer *) &indicator->notifications);
  drop (indicator, (gpointer *) &indicator->drives);
  drop (indicator, (gpointer *) &indicator->look);
  drop (indicator, (gpointer *) &indicator->bluetooth);
  drop (indicator, (gpointer *) &indicator->notify_log);
  drop (indicator, (gpointer *) &indicator->appearance);
  G_OBJECT_CLASS (cc_indicator_parent_class)->dispose (object);
}

static void
cc_indicator_finalize (GObject *object)
{
  CcIndicator *indicator = CC_INDICATOR (object);

  for (guint prop = 1; prop < N_PROPS; prop++)
    g_value_unset (&indicator->settings[prop]);
  g_free (indicator->property_base);
  G_OBJECT_CLASS (cc_indicator_parent_class)->finalize (object);
}

static GParamSpec *
word_spec (const char *name, const char *const *words)
{
  return g_param_spec_string (name, NULL, NULL, words[0],
                              G_PARAM_READWRITE | G_PARAM_EXPLICIT_NOTIFY | G_PARAM_STATIC_STRINGS);
}

static GParamSpec *
bool_spec (const char *name, gboolean value)
{
  return g_param_spec_boolean (name, NULL, NULL, value,
                               G_PARAM_READWRITE | G_PARAM_EXPLICIT_NOTIFY | G_PARAM_STATIC_STRINGS);
}

static void
cc_indicator_class_init (CcIndicatorClass *klass)
{
  GObjectClass *object_class = G_OBJECT_CLASS (klass);

  object_class->dispose = cc_indicator_dispose;
  object_class->finalize = cc_indicator_finalize;
  object_class->set_property = cc_indicator_set_property;
  object_class->get_property = cc_indicator_get_property;
  props[PROP_SHOW_NETWORK] = bool_spec (CC_STATUS_SHOW_NETWORK, TRUE);
  props[PROP_SHOW_VOLUME] = bool_spec (CC_STATUS_SHOW_VOLUME, TRUE);
  props[PROP_SHOW_BLUETOOTH] = word_spec (CC_STATUS_SHOW_BLUETOOTH, CC_STATUS_BLUETOOTH_WORDS);
  props[PROP_SHOW_VPN] = word_spec (CC_STATUS_SHOW_VPN, CC_STATUS_ACTIVE_WORDS);
  props[PROP_SHOW_MIC] = word_spec (CC_STATUS_SHOW_MIC, CC_STATUS_ACTIVE_WORDS);
  props[PROP_VOLUME_PERCENT] = bool_spec (CC_STATUS_VOLUME_PERCENT, FALSE);
  props[PROP_BATTERY_PERCENT] = word_spec (CC_STATUS_BATTERY_PERCENT, CC_STATUS_BATTERY_PERCENT_WORDS);
  props[PROP_BATTERY_CHARGING] = word_spec (CC_STATUS_BATTERY_CHARGING, CC_STATUS_BATTERY_CHARGING_WORDS);
  props[PROP_BATTERY_LOW] = word_spec (CC_STATUS_BATTERY_LOW, CC_STATUS_BATTERY_LOW_WORDS);
  /* Any number: one outside 10-40 counts as 20 (cc_status_low_at), and is not refused with a warning. */
  props[PROP_BATTERY_LOW_AT]
      = g_param_spec_uint (CC_STATUS_BATTERY_LOW_AT, NULL, NULL, 0, G_MAXUINT, CC_STATUS_LOW_AT_DEFAULT,
                           G_PARAM_READWRITE | G_PARAM_EXPLICIT_NOTIFY | G_PARAM_STATIC_STRINGS);
  props[PROP_NOTIFY_COUNT] = word_spec (CC_STATUS_NOTIFY_COUNT, CC_STATUS_NOTIFY_COUNT_WORDS);
  props[PROP_NOTIFY_SUMMARY] = bool_spec (CC_STATUS_NOTIFY_SUMMARY, FALSE);
  g_object_class_install_properties (object_class, N_PROPS, props);
}

static void
cc_indicator_init (CcIndicator *indicator)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
  GtkWidget *children[11];
  AtkObject *accessible;

  for (guint prop = 1; prop < N_PROPS; prop++)
    {
      g_value_init (&indicator->settings[prop], G_PARAM_SPEC_VALUE_TYPE (props[prop]));
      g_param_value_set_default (props[prop], &indicator->settings[prop]);
    }

  gtk_widget_set_name (GTK_WIDGET (indicator), "caramos-cc-indicator");
  gtk_button_set_relief (GTK_BUTTON (indicator), GTK_RELIEF_NONE);
  gtk_widget_set_tooltip_text (GTK_WIDGET (indicator), _("CaramOS Control Center"));
  accessible = gtk_widget_get_accessible (GTK_WIDGET (indicator));
  if (accessible != NULL)
    atk_object_set_name (accessible, _("CaramOS Control Center"));
  indicator->time = cc_label_new ("", "caramos-cc-panel-time", FALSE);
  gtk_widget_set_no_show_all (indicator->time, TRUE); /* shown by cc_indicator_update only */
  indicator->network_icon = cc_icon_new (CC_ICON ("network-offline-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->vpn_icon = cc_icon_new (CC_ICON ("network-vpn-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->bluetooth_icon = cc_icon_new (CC_ICON ("bluetooth-active-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->mic = cc_icon_new (CC_ICON ("microphone-sensitivity-high-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->volume = cc_icon_new (CC_ICON ("audio-volume-high-symbolic"), 16, "caramos-cc-panel-icon");
  /* The volume and its percentage (volume-percent), as the battery and its own. */
  indicator->volume_box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 3);
  indicator->volume_label = cc_label_new ("", "caramos-cc-panel-volume", FALSE);
  gtk_box_pack_start (GTK_BOX (indicator->volume_box), indicator->volume, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (indicator->volume_box), indicator->volume_label, FALSE, FALSE, 0);
  /* Unread notifications (notify-count): a bell with the count, or a pill of words. */
  indicator->notify_box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 3);
  /* The bell of Do not disturb's crossed one (notifications-disabled-symbolic); the spec's name when the theme has no
   * such bell. */
  indicator->notify_bell = cc_icon_new ((const char *const[]){ "notifications-symbolic",
                                                               "preferences-system-notifications-symbolic", NULL },
                                        16, "caramos-cc-panel-icon");
  indicator->notify_label = cc_label_new ("", "caramos-cc-notify-count", FALSE);
  gtk_box_pack_start (GTK_BOX (indicator->notify_box), indicator->notify_bell, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (indicator->notify_box), indicator->notify_label, FALSE, FALSE, 0);
  indicator->notify_pill = cc_label_new ("", "caramos-cc-notify-pill", FALSE);
  indicator->quiet = cc_icon_new ((const char *const[]){ "notifications-disabled-symbolic",
                                                         "preferences-system-notifications-symbolic", NULL },
                                  16, "caramos-cc-panel-icon");
  indicator->usb = cc_icon_new (CC_ICON ("drive-removable-media-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->battery_box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 3);
  indicator->battery_icon = cc_icon_new (CC_ICON ("battery-full-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->battery_label = cc_label_new ("", "caramos-cc-panel-battery", FALSE);
  /* The small bolt of battery-charging = bolt: CaramOS's own icon (data/icons). */
  indicator->battery_bolt = cc_icon_new (CC_ICON ("caramos-cc-bolt-symbolic"), 10, "caramos-cc-battery-bolt");
  gtk_box_pack_start (GTK_BOX (indicator->battery_box), indicator->battery_icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (indicator->battery_box), indicator->battery_label, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (indicator->battery_box), indicator->battery_bolt, FALSE, FALSE, 0);
  children[0] = indicator->time;
  children[1] = indicator->quiet;
  children[2] = indicator->notify_box;
  children[3] = indicator->notify_pill;
  children[4] = indicator->usb;
  children[5] = indicator->network_icon;
  children[6] = indicator->vpn_icon;
  children[7] = indicator->bluetooth_icon;
  children[8] = indicator->mic;
  children[9] = indicator->volume_box;
  children[10] = indicator->battery_box;
  for (guint i = 0; i < G_N_ELEMENTS (children); i++)
    gtk_box_pack_start (GTK_BOX (box), children[i], FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (indicator), box);
  gtk_widget_show_all (GTK_WIDGET (indicator));
  g_signal_connect (indicator, "button-press-event", G_CALLBACK (cc_button_press_filter), NULL);
  g_signal_connect (indicator, "button-release-event", G_CALLBACK (on_button_release), NULL);
  /* Notches only: with the smooth-scroll mask, GTK on X11 reports a wheel click as a smooth scroll whose delta is 0
   * after the pointer enters the window, so the first clicks would do nothing. */
  gtk_widget_add_events (GTK_WIDGET (indicator), GDK_SCROLL_MASK);
  g_signal_connect (indicator, "scroll-event", G_CALLBACK (on_scroll), NULL);
}

GtkWidget *
cc_indicator_new (CcBackends *backends, CcIndicatorClicked on_click, gpointer user_data)
{
  CcIndicator *indicator = g_object_new (CC_TYPE_INDICATOR, NULL);
  gpointer sources[] = { backends->audio,         backends->network, backends->vpn,        backends->battery,
                         backends->notifications, backends->drives,  backends->look,       backends->bluetooth,
                         backends->notify_log,    backends->appearance };

  indicator->audio = g_object_ref (backends->audio);
  indicator->network = g_object_ref (backends->network);
  indicator->vpn = g_object_ref (backends->vpn);
  indicator->battery = g_object_ref (backends->battery);
  indicator->notifications = g_object_ref (backends->notifications);
  indicator->drives = g_object_ref (backends->drives);
  indicator->look = g_object_ref (backends->look);
  indicator->bluetooth = g_object_ref (backends->bluetooth);
  indicator->notify_log = g_object_ref (backends->notify_log);
  indicator->appearance = g_object_ref (backends->appearance);
  indicator->on_click = on_click;
  indicator->user_data = user_data;
  for (guint i = 0; i < G_N_ELEMENTS (sources); i++)
    g_signal_connect_swapped (sources[i], "changed", G_CALLBACK (cc_indicator_update), indicator);
  /* The notification summary waits for the button to be on the screen. */
  g_signal_connect (indicator, "map", G_CALLBACK (cc_indicator_update), NULL);
  cc_indicator_update (indicator);
  return GTK_WIDGET (indicator);
}
