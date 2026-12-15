/*
 * CaramOS Control Center for the Xfce panel: the taskbar's clock.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-clock.h. It keeps the font and format of Xfce's clock in CaramOS 1.4.0, without the double space that %e put
 * before the 1st to the 9th of a month (cc_time_label).
 */

#include "cc-clock.h"
#include "cc-lunar.h"
#include "cc-text.h"
#include "cc-widgets.h"

struct _CcClock
{
  GtkButton parent_instance;

  CcPanelClock *panel_clock;
  CcClockClicked on_click;
  gpointer user_data;
  GtkWidget *label;
  char *language;      /* the words, such as the lunar line */
  char *time_language; /* the dates */
  guint timer_id;
  GCancellable *cancellable;
  GDBusConnection *system_bus;
  guint sleep_id;
};

G_DEFINE_FINAL_TYPE (CcClock, cc_clock, GTK_TYPE_BUTTON)

static gboolean
tick (gpointer user_data)
{
  CcClock *clock = user_data;

  clock->timer_id = 0;
  cc_clock_update (clock);
  return G_SOURCE_REMOVE;
}

void
cc_clock_update (CcClock *clock)
{
  GDateTime *now = g_date_time_new_now_local ();
  GDate *today = g_date_new_dmy (g_date_time_get_day_of_month (now), g_date_time_get_month (now),
                                 g_date_time_get_year (now));
  char *label = cc_time_label (now, clock->time_language);
  char *date = cc_long_date (now, clock->time_language);
  char *lunar = cc_lunar_text (today, clock->language);
  char *text = g_strdup_printf ("%s\n%s", date, lunar);
  AtkObject *accessible = gtk_widget_get_accessible (GTK_WIDGET (clock));
  int delay;

  gtk_label_set_text (GTK_LABEL (clock->label), label);
  gtk_widget_set_tooltip_text (GTK_WIDGET (clock), text);
  if (accessible != NULL)
    atk_object_set_name (accessible, text);
  /* The next minute, a little after it starts. */
  if (clock->timer_id != 0)
    g_source_remove (clock->timer_id);
  delay = (60 - g_date_time_get_second (now)) * 1000 - g_date_time_get_microsecond (now) / 1000 + 50;
  clock->timer_id = g_timeout_add (MAX (delay, 50), tick, clock);
  g_free (text);
  g_free (lunar);
  g_free (date);
  g_free (label);
  g_date_free (today);
  g_date_time_unref (now);
}

static void
show_or_hide (CcClock *clock)
{
  gtk_widget_set_visible (GTK_WIDGET (clock), !cc_panel_clock_shown (clock->panel_clock));
}

/* A timer does not count the time the computer slept: after waking up, the clock is set again at once. */
static void
on_sleep (GDBusConnection *connection, const char *sender, const char *path, const char *interface,
          const char *signal, GVariant *parameters, gpointer user_data)
{
  gboolean going_to_sleep = TRUE;

  if (g_variant_is_of_type (parameters, G_VARIANT_TYPE ("(b)")))
    g_variant_get (parameters, "(b)", &going_to_sleep);
  if (!going_to_sleep)
    cc_clock_update (CC_CLOCK (user_data));
}

static void
on_system_bus (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GError *error = NULL;
  GDBusConnection *bus = g_bus_get_finish (result, &error);
  CcClock *clock;

  if (bus == NULL)
    {
      /* Cancelled: the clock is gone, do not touch it. */
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_debug ("clock: no system bus: %s", error->message);
      g_error_free (error);
      return;
    }
  clock = user_data;
  clock->system_bus = bus;
  clock->sleep_id = g_dbus_connection_signal_subscribe (bus, "org.freedesktop.login1", "org.freedesktop.login1.Manager",
                                                        "PrepareForSleep", "/org/freedesktop/login1", NULL,
                                                        G_DBUS_SIGNAL_FLAGS_NONE, on_sleep, clock, NULL);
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
  CcClock *clock = CC_CLOCK (widget);

  if (event->button == 3 && (event->state & GDK_CONTROL_MASK) != 0)
    return FALSE; /* the Xfce menu was shown on the press */
  if (clock->on_click != NULL)
    clock->on_click (clock, event->time, clock->user_data);
  return FALSE;
}

void
cc_clock_set_open (CcClock *clock, gboolean open)
{
  if (open)
    gtk_widget_set_state_flags (GTK_WIDGET (clock), GTK_STATE_FLAG_CHECKED, FALSE);
  else
    gtk_widget_unset_state_flags (GTK_WIDGET (clock), GTK_STATE_FLAG_CHECKED);
}

gboolean
cc_clock_anchor (CcClock *clock, GdkRectangle *rect)
{
  GdkWindow *window = gtk_widget_get_window (GTK_WIDGET (clock));
  GtkAllocation allocation;
  int x, y;

  if (window == NULL)
    return FALSE;
  gdk_window_get_origin (window, &x, &y);
  gtk_widget_get_allocation (GTK_WIDGET (clock), &allocation);
  rect->x = x + allocation.x;
  rect->y = y + allocation.y;
  rect->width = allocation.width;
  rect->height = allocation.height;
  return TRUE;
}

static void
cc_clock_dispose (GObject *object)
{
  CcClock *clock = CC_CLOCK (object);

  if (clock->timer_id != 0)
    {
      g_source_remove (clock->timer_id);
      clock->timer_id = 0;
    }
  if (clock->cancellable != NULL)
    {
      g_cancellable_cancel (clock->cancellable);
      g_clear_object (&clock->cancellable);
    }
  if (clock->system_bus != NULL)
    {
      g_dbus_connection_signal_unsubscribe (clock->system_bus, clock->sleep_id);
      clock->sleep_id = 0;
      g_clear_object (&clock->system_bus);
    }
  if (clock->panel_clock != NULL)
    {
      g_signal_handlers_disconnect_by_data (clock->panel_clock, clock);
      g_clear_object (&clock->panel_clock);
    }
  G_OBJECT_CLASS (cc_clock_parent_class)->dispose (object);
}

static void
cc_clock_finalize (GObject *object)
{
  CcClock *clock = CC_CLOCK (object);

  g_free (clock->language);
  g_free (clock->time_language);
  G_OBJECT_CLASS (cc_clock_parent_class)->finalize (object);
}

static void
cc_clock_class_init (CcClockClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_clock_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_clock_finalize;
}

static void
cc_clock_init (CcClock *clock)
{
  clock->language = g_strdup (g_get_language_names ()[0]);
  clock->time_language = cc_lunar_time_language ();
  gtk_widget_set_name (GTK_WIDGET (clock), "clock-button");
  gtk_button_set_relief (GTK_BUTTON (clock), GTK_RELIEF_NONE);
  clock->label = cc_styled (gtk_label_new (NULL), "caramos-cc-clock-label", NULL);
  gtk_container_add (GTK_CONTAINER (clock), clock->label);
  gtk_widget_show (clock->label);
  gtk_widget_set_no_show_all (GTK_WIDGET (clock), TRUE); /* shown or hidden by show_or_hide only */
  g_signal_connect (clock, "button-press-event", G_CALLBACK (on_button_press), NULL);
  g_signal_connect (clock, "button-release-event", G_CALLBACK (on_button_release), NULL);
}

GtkWidget *
cc_clock_new (CcPanelClock *panel_clock, CcClockClicked on_click, gpointer user_data)
{
  CcClock *clock = g_object_new (CC_TYPE_CLOCK, NULL);

  clock->panel_clock = g_object_ref (panel_clock);
  clock->on_click = on_click;
  clock->user_data = user_data;
  cc_clock_update (clock);
  g_signal_connect_swapped (panel_clock, "changed", G_CALLBACK (show_or_hide), clock);
  show_or_hide (clock);
  clock->cancellable = g_cancellable_new ();
  g_bus_get (G_BUS_TYPE_SYSTEM, clock->cancellable, on_system_bus, clock);
  return GTK_WIDGET (clock);
}
