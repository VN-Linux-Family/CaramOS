/*
 * CaramOS Control Center for the Xfce panel: what the plugin shows, and the Control Center behind it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-control-center.h. The Python Control Center was one process per session; here each instance of the plugin
 * has its own Control Center, and only the first one gets the D-Bus name (cc-dbus.h). The panel runs gtk_init, which
 * calls setlocale (LC_ALL, ""): the calendar's first day of the week (LC_TIME) relies on it, nothing here changes the
 * process's locale.
 */

#include "cc-calendar.h"
#include "cc-clock.h"
#include "cc-control-center.h"
#include "cc-copied-files.h"
#include "cc-dbus.h"
#include "cc-event-sounds.h"
#include "cc-i18n.h"
#include "cc-indicator.h"
#include "cc-low-disk.h"
#include "cc-text.h"
#include "cc-tray-icons.h"
#include "cc-widgets.h"

#define DATA_KEY "cc-control-center"

typedef struct
{
  GtkWidget *box;
  CcBackends *b;
  GtkWidget *clock;
  GtkWidget *indicator;
  CcPopup *popup;
  CcCalendar *calendar;
  CcOsd *osd;
  GSimpleActionGroup *actions;
  guint owner_id;
  const char *osd_kind; /* "output", "input", or NULL before the first sound key */
  gint64 osd_until;
  GObject *copied_files;
  GObject *low_disk;
  CcEventSounds *event_sounds;
  CcTrayIcons *tray_icons;
  char *style_accent; /* what the style sheet was last loaded with */
  char *style_trough;
} CcControlCenter;

static CcControlCenter *
control_center (GtkWidget *box)
{
  return g_object_get_data (G_OBJECT (box), DATA_KEY);
}

/* Appearance changes for many reasons (night light, icon theme...). A reload restyles the whole panel, the Whisker
 * menu included, since they share this process: only a new accent or trough colour reloads. */
static void
load_style (CcControlCenter *cc)
{
  char *accent = cc_appearance_accent_color (cc->b->appearance);
  char *theme = cc_appearance_gtk_theme (cc->b->appearance);
  const char *trough = cc_trough_for_theme (theme);

  if (g_strcmp0 (accent, cc->style_accent) != 0 || g_strcmp0 (trough, cc->style_trough) != 0)
    {
      cc_style_load (accent, trough);
      g_free (cc->style_accent);
      g_free (cc->style_trough);
      cc->style_accent = g_strdup (accent);
      cc->style_trough = g_strdup (trough);
    }
  g_free (theme);
  g_free (accent);
}

/* The indicator hides the notification summary while a card is open, and reads the notifications when the Control
 * Center's opens. */
static void
cards_changed (CcControlCenter *cc)
{
  if (cc->indicator != NULL)
    cc_indicator_set_open_cards (CC_INDICATOR (cc->indicator),
                                 cc->popup != NULL && gtk_widget_get_visible (GTK_WIDGET (cc->popup)),
                                 cc->calendar != NULL && gtk_widget_get_visible (GTK_WIDGET (cc->calendar)));
}

static void
hide_calendar (CcControlCenter *cc)
{
  if (cc->calendar != NULL)
    cc_card_popup_hide (CC_CARD_POPUP (cc->calendar));
}

static void
toggle_popup (CcControlCenter *cc, guint32 time)
{
  GdkRectangle anchor;
  gboolean anchored = cc_indicator_anchor (CC_INDICATOR (cc->indicator), &anchor);

  hide_calendar (cc);
  cc_card_popup_toggle (CC_CARD_POPUP (cc->popup), anchored ? &anchor : NULL, time);
}

static void
on_indicator (CcIndicator *indicator, guint32 time, gpointer user_data)
{
  toggle_popup (user_data, time);
}

static void
on_calendar_shown (GtkWidget *calendar, gpointer user_data)
{
  cc_clock_set_open (CC_CLOCK (user_data), TRUE);
}

static void
on_calendar_hidden (GtkWidget *calendar, gpointer user_data)
{
  cc_clock_set_open (CC_CLOCK (user_data), FALSE);
}

/* The time in the status pill under the new CaramOS look follows the clock's minute. */
static void
on_clock_tick (CcClock *clock, gpointer user_data)
{
  CcControlCenter *cc = user_data;

  if (cc->indicator != NULL)
    cc_indicator_update (CC_INDICATOR (cc->indicator));
}

/* The calendar, never together with the Control Center's popup. */
static void
on_clock (CcClock *clock, guint32 time, gpointer user_data)
{
  CcControlCenter *cc = user_data;
  GdkRectangle anchor;
  gboolean anchored;

  cc_card_popup_hide (CC_CARD_POPUP (cc->popup));
  if (cc->calendar == NULL)
    {
      cc->calendar = cc_calendar_new (cc->b->appearance);
      g_signal_connect (cc->calendar, "show", G_CALLBACK (on_calendar_shown), clock);
      g_signal_connect (cc->calendar, "hide", G_CALLBACK (on_calendar_hidden), clock);
      g_signal_connect_swapped (cc->calendar, "show", G_CALLBACK (cards_changed), cc);
      g_signal_connect_swapped (cc->calendar, "hide", G_CALLBACK (cards_changed), cc);
    }
  /* Under the new CaramOS look the month marks mùng 1 and rằm orange, as its date pill does. */
  cc_set_class (GTK_WIDGET (cc->calendar), "caramos-cc-look-lunar", cc_look_date_lunar (cc->b->look));
  cc_card_popup_set_margins (CC_CARD_POPUP (cc->calendar), cc_look_popup_edge (cc->b->look),
                             cc_look_popup_gap (cc->b->look));
  anchored = cc_clock_anchor (clock, &anchor);
  cc_card_popup_toggle (CC_CARD_POPUP (cc->calendar), anchored ? &anchor : NULL, time);
}

static void
follow_osd (CcControlCenter *cc)
{
  const CcAudioDevice *device;
  gboolean microphone;

  if (cc->osd_kind == NULL || g_get_monotonic_time () > cc->osd_until)
    return;
  device = cc_audio_state_device (cc_audio_backend_state (cc->b->audio), cc->osd_kind);
  if (device == NULL)
    return;
  if (cc->osd == NULL)
    cc->osd = cc_osd_new ();
  microphone = g_strcmp0 (cc->osd_kind, "input") == 0;
  cc_osd_show_level (cc->osd, cc_volume_icon (device->volume, device->muted, microphone), device->volume,
                     device->muted, cc_appearance_is_dark (cc->b->appearance));
}

/* A sound key was pressed (it already changed the sound): show the level once the sound server has it. */
static void
on_osd (GSimpleAction *action, GVariant *parameter, gpointer user_data)
{
  CcControlCenter *cc = user_data;
  const char *kind = parameter != NULL ? g_variant_get_string (parameter, NULL) : "";

  cc->osd_kind = g_strcmp0 (kind, "input") == 0 ? "input" : "output";
  cc->osd_until = g_get_monotonic_time () + CC_OSD_FOLLOW_US;
  cc_audio_backend_refresh (cc->b->audio);
  /* Without a sound server the refresh asks nothing and no "changed" follows; the state, all unavailable, has no
   * device to show either. This shows nothing then, as the Python code did, and a connection made within the second
   * still shows the level. */
  if (!cc_audio_backend_state (cc->b->audio)->available)
    follow_osd (cc);
}

static void
on_toggle (GSimpleAction *action, GVariant *parameter, gpointer user_data)
{
  toggle_popup (user_data, GDK_CURRENT_TIME);
}

static char *
tray_colour (gpointer user_data)
{
  CcControlCenter *cc = user_data;

  return cc_tray_widget_colour (cc->indicator != NULL ? cc_indicator_volume_image (CC_INDICATOR (cc->indicator))
                                                      : NULL);
}

static void
destroy_window (gpointer window)
{
  if (window != NULL)
    gtk_widget_destroy (window);
}

/* Everything goes in an order that keeps each part's callbacks away from freed ones: nothing more from the bus, the
 * background jobs, the windows and the panel widgets, and the services last. */
static void
on_box_destroyed (GtkWidget *box, gpointer user_data)
{
  CcControlCenter *cc = user_data;
  char **names = g_action_group_list_actions (G_ACTION_GROUP (cc->actions));

  for (char **name = names; *name != NULL; name++)
    g_signal_handlers_disconnect_by_data (g_action_map_lookup_action (G_ACTION_MAP (cc->actions), *name), cc);
  g_strfreev (names);
  cc_dbus_unown (cc->owner_id);
  cc->owner_id = 0;
  g_clear_object (&cc->actions);
  g_clear_object (&cc->tray_icons);
  g_clear_object (&cc->event_sounds);
  g_clear_object (&cc->copied_files);
  g_clear_object (&cc->low_disk);
  g_signal_handlers_disconnect_by_data (cc->b->appearance, cc);
  g_signal_handlers_disconnect_by_data (cc->b->audio, cc);
  if (cc->calendar != NULL)
    g_signal_handlers_disconnect_by_data (cc->calendar, cc);
  g_signal_handlers_disconnect_by_data (cc->popup, cc);
  destroy_window (cc->calendar);
  destroy_window (cc->popup);
  destroy_window (cc->osd);
  cc->calendar = NULL;
  cc->popup = NULL;
  cc->osd = NULL;
  gtk_widget_destroy (cc->clock);
  gtk_widget_destroy (cc->indicator);
  cc->clock = NULL;
  cc->indicator = NULL;
  cc_backends_free (cc->b);
  cc->b = NULL;
  g_object_set_data (G_OBJECT (box), DATA_KEY, NULL);
  g_free (cc->style_accent);
  g_free (cc->style_trough);
  g_free (cc);
}

GtkWidget *
cc_control_center_new (void)
{
  CcControlCenter *cc = g_new0 (CcControlCenter, 1);
  GSimpleAction *osd, *toggle;

  cc_i18n_init ();
  cc->b = cc_backends_new ();
  g_signal_connect_swapped (cc->b->appearance, "changed", G_CALLBACK (load_style), cc);
  load_style (cc);
  cc->popup = cc_popup_new (cc->b);
  g_signal_connect_swapped (cc->popup, "show", G_CALLBACK (cards_changed), cc);
  g_signal_connect_swapped (cc->popup, "hide", G_CALLBACK (cards_changed), cc);

  cc->actions = g_simple_action_group_new ();
  osd = g_simple_action_new ("osd", G_VARIANT_TYPE_STRING);
  g_signal_connect (osd, "activate", G_CALLBACK (on_osd), cc);
  g_action_map_add_action (G_ACTION_MAP (cc->actions), G_ACTION (osd));
  g_object_unref (osd);
  toggle = g_simple_action_new ("toggle", NULL);
  g_signal_connect (toggle, "activate", G_CALLBACK (on_toggle), cc);
  g_action_map_add_action (G_ACTION_MAP (cc->actions), G_ACTION (toggle));
  g_object_unref (toggle);
  g_signal_connect_swapped (cc->b->audio, "changed", G_CALLBACK (follow_osd), cc);
  cc->owner_id = cc_dbus_own (G_ACTION_GROUP (cc->actions));

  cc_night_light_apply (cc->b->night_light); /* the backend applies it again when the screens change */
  /* Files copied on the Desktop (xfdesktop) paste in Files (Nemo): ticket H-1204. */
  cc->copied_files = cc_copied_files_fix_new ();
  cc->low_disk = cc_low_disk_new (); /* Cinnamon has this warning from its settings daemon */
  /* Appearance's "Enable event sounds" loads GTK's sound module, as on Cinnamon: ticket H-1206. */
  cc->event_sounds = cc_event_sounds_new ();

  /* What the taskbar shows in the right island, between the tray and Feedback & Help. */
  cc->box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  gtk_widget_set_name (cc->box, "caramos-control-center");
  cc->clock = cc_clock_new (cc->b->panel_clock, cc->b->look, on_clock, cc);
  cc->indicator = cc_indicator_new (cc->b, on_indicator, cc);
  cc_clock_set_tick_handler (CC_CLOCK (cc->clock), on_clock_tick, cc);
  gtk_box_pack_start (GTK_BOX (cc->box), cc->clock, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (cc->box), cc->indicator, FALSE, FALSE, 0);
  gtk_widget_show (cc->box);

  /* Tray icons that their programs drew in the old theme's colours follow a new one: ticket H-1211. */
  cc->tray_icons = cc_tray_icons_new (tray_colour, cc);

  g_object_set_data (G_OBJECT (cc->box), DATA_KEY, cc);
  g_signal_connect (cc->box, "destroy", G_CALLBACK (on_box_destroyed), cc);
  return cc->box;
}

void
cc_control_center_follow_settings (GtkWidget *box, const char *property_base)
{
  cc_indicator_follow_settings (CC_INDICATOR (control_center (box)->indicator), property_base);
  cc_clock_follow_settings (CC_CLOCK (control_center (box)->clock), property_base);
  cc_popup_follow_settings (control_center (box)->popup, property_base);
}

void
cc_control_center_set_orientation (GtkWidget *box, GtkOrientation orientation)
{
  CcControlCenter *cc = control_center (box);

  gtk_orientable_set_orientation (GTK_ORIENTABLE (cc->box), orientation);
  cc_clock_set_orientation (CC_CLOCK (cc->clock), orientation);
  cc_indicator_set_orientation (CC_INDICATOR (cc->indicator), orientation);
}

CcBackends *
cc_control_center_backends (GtkWidget *box)
{
  return control_center (box)->b;
}

CcPopup *
cc_control_center_popup (GtkWidget *box)
{
  return control_center (box)->popup;
}

CcOsd *
cc_control_center_osd (GtkWidget *box)
{
  return control_center (box)->osd;
}

CcCalendar *
cc_control_center_calendar (GtkWidget *box)
{
  return control_center (box)->calendar;
}

GtkWidget *
cc_control_center_clock (GtkWidget *box)
{
  return control_center (box)->clock;
}

GtkWidget *
cc_control_center_indicator (GtkWidget *box)
{
  return control_center (box)->indicator;
}

GActionGroup *
cc_control_center_actions (GtkWidget *box)
{
  return G_ACTION_GROUP (control_center (box)->actions);
}
