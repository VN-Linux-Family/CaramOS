/*
 * CaramOS Control Center for the Xfce panel: the CaramOS clock, a panel item of its own (clock-2).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-clockitem.h. Only what a clock needs: the look and the appearance (the calendar's colours and margins), no
 * sound, network or other service of the Control Center.
 */

#include "cc-appearance.h"
#include "cc-calendar.h"
#include "cc-clock.h"
#include "cc-clockitem.h"
#include "cc-i18n.h"
#include "cc-look.h"
#include "cc-text.h"
#include "cc-widgets.h"

#define DATA_KEY "cc-clock-item"

typedef struct
{
  GtkWidget *box;
  GtkWidget *clock;
  CcLook *look;
  CcAppearance *appearance;
  CcCalendar *calendar;
} ClockItem;

static ClockItem *
clock_item (GtkWidget *box)
{
  return g_object_get_data (G_OBJECT (box), DATA_KEY);
}

/* The calendar's style sheet is the Control Center's: loaded once per panel, again when the accent changes. */
static void
load_style (ClockItem *item)
{
  char *accent = cc_appearance_accent_color (item->appearance);
  char *theme = cc_appearance_gtk_theme (item->appearance);
  const char *trough = cc_trough_for_theme (theme);

  if (!cc_style_loaded_with (accent, trough))
    cc_style_load (accent, trough);
  g_free (theme);
  g_free (accent);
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

/* As the Control Center's clock (cc-control-center.c): the calendar with lunar dates, under the button. */
static void
on_clock (CcClock *clock, guint32 time, gpointer user_data)
{
  ClockItem *item = user_data;
  GdkRectangle anchor;
  gboolean anchored;

  if (item->calendar == NULL)
    {
      item->calendar = cc_calendar_new (item->appearance);
      g_signal_connect (item->calendar, "show", G_CALLBACK (on_calendar_shown), clock);
      g_signal_connect (item->calendar, "hide", G_CALLBACK (on_calendar_hidden), clock);
    }
  cc_set_class (GTK_WIDGET (item->calendar), "caramos-cc-look-lunar", cc_look_date_lunar (item->look));
  cc_card_popup_set_margins (CC_CARD_POPUP (item->calendar), cc_look_popup_edge (item->look),
                             cc_look_popup_gap (item->look));
  anchored = cc_clock_anchor (clock, &anchor);
  cc_card_popup_toggle (CC_CARD_POPUP (item->calendar), anchored ? &anchor : NULL, time);
}

static void
on_box_destroyed (GtkWidget *box, gpointer user_data)
{
  ClockItem *item = user_data;

  g_signal_handlers_disconnect_by_data (item->appearance, item);
  if (item->calendar != NULL)
    gtk_widget_destroy (GTK_WIDGET (item->calendar));
  item->calendar = NULL;
  gtk_widget_destroy (item->clock);
  item->clock = NULL;
  g_clear_object (&item->appearance);
  g_clear_object (&item->look);
  g_object_set_data (G_OBJECT (box), DATA_KEY, NULL);
  g_free (item);
}

GtkWidget *
cc_clock_item_new (void)
{
  ClockItem *item = g_new0 (ClockItem, 1);

  cc_i18n_init ();
  item->look = cc_look_new ();
  item->appearance = cc_appearance_new ();
  cc_appearance_set_look (item->appearance, item->look);
  g_signal_connect_swapped (item->appearance, "changed", G_CALLBACK (load_style), item);
  load_style (item);

  item->box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  gtk_widget_set_name (item->box, "caramos-clock");
  /* No look: the time, not the date pill of the new CaramOS look (the time is this clock's whole job); no panel
   * clock: it always shows. */
  item->clock = cc_clock_new (NULL, NULL, on_clock, item);
  gtk_box_pack_start (GTK_BOX (item->box), item->clock, FALSE, FALSE, 0);
  gtk_widget_show (item->box);

  g_object_set_data (G_OBJECT (item->box), DATA_KEY, item);
  g_signal_connect (item->box, "destroy", G_CALLBACK (on_box_destroyed), item);
  return item->box;
}

void
cc_clock_item_follow_settings (GtkWidget *box, const char *property_base)
{
  cc_clock_follow_settings (CC_CLOCK (clock_item (box)->clock), property_base);
}

void
cc_clock_item_set_orientation (GtkWidget *box, GtkOrientation orientation)
{
  gtk_orientable_set_orientation (GTK_ORIENTABLE (box), orientation);
  cc_clock_set_orientation (CC_CLOCK (clock_item (box)->clock), orientation);
}

GtkWidget *
cc_clock_item_clock (GtkWidget *box)
{
  return clock_item (box)->clock;
}

GtkWidget *
cc_clock_item_calendar (GtkWidget *box)
{
  ClockItem *item = clock_item (box);

  return item->calendar != NULL ? GTK_WIDGET (item->calendar) : NULL;
}
