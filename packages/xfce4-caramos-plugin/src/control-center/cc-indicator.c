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

#include "cc-i18n.h"
#include "cc-indicator.h"
#include "cc-text.h"
#include "cc-util.h"
#include "cc-widgets.h"

struct _CcIndicator
{
  GtkButton parent_instance;

  CcAudioBackend *audio;
  CcNetworkBackend *network;
  CcVpnBackend *vpn;
  CcBatteryBackend *battery;
  CcNotifications *notifications;
  CcDrivesBackend *drives;
  CcIndicatorClicked on_click;
  gpointer user_data;
  GtkWidget *network_icon, *vpn_icon, *mic, *volume, *quiet, *usb;
  GtkWidget *battery_box, *battery_icon, *battery_label;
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

void
cc_indicator_update (CcIndicator *indicator)
{
  const CcNetworkState *network = cc_network_backend_state (indicator->network);
  const char *kind = network->primary_type != NULL ? network->primary_type : "";
  const CcAudioDevice *output = cc_audio_state_device (cc_audio_backend_state (indicator->audio), "output");
  const CcBattery *battery = cc_battery_backend_battery (indicator->battery);
  GPtrArray *drives = cc_drives_backend_drives (indicator->drives);
  GString *lines = g_string_new (_("CaramOS Control Center"));
  char *text;

  cc_icon_set (indicator->network_icon,
               CC_ICON (*kind == '\0'                       ? "network-offline-symbolic"
                        : g_strcmp0 (kind, "ethernet") == 0 ? "network-wired-symbolic"
                        : g_strcmp0 (kind, "wifi") == 0     ? "network-wireless-symbolic"
                                                            : "network-transmit-receive-symbolic"));
  gtk_widget_set_visible (indicator->vpn_icon, any_vpn_active (indicator->vpn));
  gtk_widget_set_visible (indicator->mic, cc_audio_backend_recording (indicator->audio));
  cc_icon_set (indicator->volume, CC_ICON (output != NULL ? cc_volume_icon (output->volume, output->muted, FALSE)
                                                          : "audio-volume-muted-symbolic"));
  gtk_widget_set_visible (indicator->quiet, cc_notifications_quiet (indicator->notifications));
  gtk_widget_set_visible (indicator->usb, drives->len > 0);
  gtk_widget_set_visible (indicator->battery_box, battery->present);
  /* Pointing at the button says what the icons show (ticket H-1205 asked for a network icon, not knowing the
   * screen-shaped one is the wired network). */
  text = cc_network_text (network);
  g_string_append_printf (lines, "\n%s", text);
  g_free (text);
  if (battery->present)
    {
      char *percent = g_strdup_printf ("%d%%", (int) nearbyint (battery->percentage));

      cc_icon_set (indicator->battery_icon, CC_ICON (battery->icon));
      gtk_label_set_text (GTK_LABEL (indicator->battery_label), percent);
      text = cc_battery_text (battery);
      g_string_append_printf (lines, "\n%s: %s", _("Battery"), text);
      g_free (text);
      g_free (percent);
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

/* Right-click does what left-click does, as in the Python Control Center: students in a lab must not find "Remove" one
 * right-click away. Ctrl+right-click still gives Xfce's plugin menu (Move, Remove). */
static gboolean
on_button_press (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  return event->button == 3 && (event->state & GDK_CONTROL_MASK) == 0;
}

static gboolean
on_button_release (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  CcIndicator *indicator = CC_INDICATOR (widget);

  if (event->button == 3 && (event->state & GDK_CONTROL_MASK) != 0)
    return FALSE; /* the Xfce menu was shown on the press */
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

static void
cc_indicator_dispose (GObject *object)
{
  CcIndicator *indicator = CC_INDICATOR (object);

  drop (indicator, (gpointer *) &indicator->audio);
  drop (indicator, (gpointer *) &indicator->network);
  drop (indicator, (gpointer *) &indicator->vpn);
  drop (indicator, (gpointer *) &indicator->battery);
  drop (indicator, (gpointer *) &indicator->notifications);
  drop (indicator, (gpointer *) &indicator->drives);
  G_OBJECT_CLASS (cc_indicator_parent_class)->dispose (object);
}

static void
cc_indicator_class_init (CcIndicatorClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_indicator_dispose;
}

static void
cc_indicator_init (CcIndicator *indicator)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
  GtkWidget *children[7];
  AtkObject *accessible;

  gtk_widget_set_name (GTK_WIDGET (indicator), "caramos-cc-indicator");
  gtk_button_set_relief (GTK_BUTTON (indicator), GTK_RELIEF_NONE);
  gtk_widget_set_tooltip_text (GTK_WIDGET (indicator), _("CaramOS Control Center"));
  accessible = gtk_widget_get_accessible (GTK_WIDGET (indicator));
  if (accessible != NULL)
    atk_object_set_name (accessible, _("CaramOS Control Center"));
  indicator->network_icon = cc_icon_new (CC_ICON ("network-offline-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->vpn_icon = cc_icon_new (CC_ICON ("network-vpn-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->mic = cc_icon_new (CC_ICON ("microphone-sensitivity-high-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->volume = cc_icon_new (CC_ICON ("audio-volume-high-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->quiet = cc_icon_new ((const char *const[]){ "notifications-disabled-symbolic",
                                                         "preferences-system-notifications-symbolic", NULL },
                                  16, "caramos-cc-panel-icon");
  indicator->usb = cc_icon_new (CC_ICON ("drive-removable-media-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->battery_box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 3);
  indicator->battery_icon = cc_icon_new (CC_ICON ("battery-full-symbolic"), 16, "caramos-cc-panel-icon");
  indicator->battery_label = cc_label_new ("", "caramos-cc-panel-battery", FALSE);
  gtk_box_pack_start (GTK_BOX (indicator->battery_box), indicator->battery_icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (indicator->battery_box), indicator->battery_label, FALSE, FALSE, 0);
  children[0] = indicator->quiet;
  children[1] = indicator->usb;
  children[2] = indicator->network_icon;
  children[3] = indicator->vpn_icon;
  children[4] = indicator->mic;
  children[5] = indicator->volume;
  children[6] = indicator->battery_box;
  for (guint i = 0; i < G_N_ELEMENTS (children); i++)
    gtk_box_pack_start (GTK_BOX (box), children[i], FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (indicator), box);
  gtk_widget_show_all (GTK_WIDGET (indicator));
  g_signal_connect (indicator, "button-press-event", G_CALLBACK (on_button_press), NULL);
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
  gpointer sources[] = { backends->audio, backends->network, backends->vpn, backends->battery,
                         backends->notifications, backends->drives };

  indicator->audio = g_object_ref (backends->audio);
  indicator->network = g_object_ref (backends->network);
  indicator->vpn = g_object_ref (backends->vpn);
  indicator->battery = g_object_ref (backends->battery);
  indicator->notifications = g_object_ref (backends->notifications);
  indicator->drives = g_object_ref (backends->drives);
  indicator->on_click = on_click;
  indicator->user_data = user_data;
  for (guint i = 0; i < G_N_ELEMENTS (sources); i++)
    g_signal_connect_swapped (sources[i], "changed", G_CALLBACK (cc_indicator_update), indicator);
  cc_indicator_update (indicator);
  return GTK_WIDGET (indicator);
}
