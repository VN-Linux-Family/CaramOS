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
#include "cc-settings.h"
#include "cc-status.h"
#include "cc-text.h"
#include "cc-widgets.h"

/* The clock settings of CaramOS Looks (cc-status.h), bound to the plugin's xfconf properties (cc-settings.h). */
enum
{
  PROP_0,
  PROP_FORMAT,
  PROP_LUNAR,
  PROP_SECONDS,
  PROP_BOLD,
  PROP_LAST,
  N_PROPS
};
static GParamSpec *props[N_PROPS];

struct _CcClock
{
  GtkButton parent_instance;

  CcPanelClock *panel_clock;
  CcLook *look;
  CcClockTicked on_tick;
  gpointer tick_data;
  CcClockClicked on_click;
  gpointer user_data;
  GtkWidget *label;
  GtkWidget *lunar; /* the lunar date of clock-lunar */
  char *language;      /* the words, such as the lunar line */
  char *time_language; /* the dates */
  guint timer_id;
  GCancellable *cancellable;
  GDBusConnection *system_bus;
  guint sleep_id;
  GValue settings[N_PROPS];
  CcSettings *following;
  gboolean followed;
  gint64 ticked_minute; /* of the last ON_TICK: under clock-seconds the status button still changes once a minute */
  gboolean constructed; /* cc_clock_new has run */
  gboolean open;        /* its calendar is open: no tooltip over it */
  gboolean vertical;    /* on a taskbar down the side of the screen: its lines one under another */
  GtkWidget *box;       /* the label and the lunar date */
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
  char *text = g_strjoin (*lunar != '\0' ? "\n" : "", date, lunar, NULL);
  AtkObject *accessible = gtk_widget_get_accessible (GTK_WIDGET (clock));
  const char *format = g_value_get_string (&clock->settings[PROP_FORMAT]);
  guint lunar_kind = cc_status_word (CC_CLOCK_LUNAR_WORDS, g_value_get_string (&clock->settings[PROP_LUNAR]));
  gboolean seconds = g_value_get_boolean (&clock->settings[PROP_SECONDS]);
  /* CaramOS Looks' clock-format or clock-lunar: they make the button's text, in place of the date pill too. */
  gboolean set = (format != NULL && *format != '\0') || lunar_kind != CC_CLOCK_LUNAR_NONE;
  gboolean pill = !set && clock->look != NULL && cc_look_date_lunar (clock->look);
  gboolean has_lunar = FALSE;
  gint64 minute;
  int delay;

  if (set || (clock->vertical && !pill))
    {
      char *time, *lunar_text;
      char *vertical = clock->vertical ? cc_clock_vertical_format (format) : NULL;
      gboolean mark;

      /* On a taskbar down the side: the time over the date (cc_clock_vertical_format), never one long line. */
      cc_clock_texts (now, vertical != NULL ? vertical : format, lunar_kind, clock->language, clock->time_language,
                      &time, &lunar_text, &mark);
      g_free (vertical);
      cc_label_set_text (clock->label, time);
      has_lunar = lunar_text != NULL;
      if (has_lunar)
        cc_label_set_text (clock->lunar, lunar_text);
      cc_set_class (clock->lunar, "caramos-cc-clock-lunar-mark", mark);
      g_free (time);
      g_free (lunar_text);
    }
  /* The new CaramOS look's clock: the date and the lunar date, the time going to the status pill. */
  else if (pill)
    {
      char *markup = cc_look_date_pill_markup (now, clock->language, clock->vertical);

      cc_label_set_markup (clock->label, markup);
      g_free (markup);
    }
  else
    cc_label_set_text (clock->label, label);
  cc_set_class (GTK_WIDGET (clock), "caramos-cc-clock-date", pill);
  /* cc-date-css: the date pill's own class, which style.css's bold leaves out: its weight is panel.css's (fallback),
   * so the theme and CaramOS Looks' CSS decide it. */
  cc_set_class (clock->label, "caramos-cc-date", pill);
  /* clock-bold (cc-clock-bold): the class that style.css makes bold, above the theme. */
  cc_set_class (GTK_WIDGET (clock), "caramos-cc-clock-bold", g_value_get_boolean (&clock->settings[PROP_BOLD]));
  gtk_widget_set_visible (clock->lunar, has_lunar);
  cc_set_class (GTK_WIDGET (clock), "caramos-cc-clock-has-lunar", has_lunar);
  gtk_widget_set_tooltip_text (GTK_WIDGET (clock), text);
  if (clock->open)
    gtk_widget_set_has_tooltip (GTK_WIDGET (clock), FALSE);
  if (accessible != NULL)
    atk_object_set_name (accessible, text);
  /* The next minute (or second, under clock-seconds), a little after it starts. */
  if (clock->timer_id != 0)
    g_source_remove (clock->timer_id);
  delay = (seconds ? 1 : 60 - g_date_time_get_second (now)) * 1000 - g_date_time_get_microsecond (now) / 1000
          + (seconds ? 20 : 50);
  clock->timer_id = g_timeout_add (MAX (delay, 50), tick, clock);
  g_free (text);
  g_free (lunar);
  g_free (date);
  g_free (label);
  g_date_free (today);
  minute = g_date_time_to_unix (now) / 60;
  g_date_time_unref (now);
  if (clock->on_tick != NULL && (!seconds || minute != clock->ticked_minute))
    {
      clock->ticked_minute = minute;
      clock->on_tick (clock, clock->tick_data);
    }
}

/* clock-last: the clock first or last in the box it shares with the status icons (cc-control-center.c packs it
 * first). Only when the setting changes: a box reordered lays out again, and the clock updates every minute. */
static void
place (CcClock *clock)
{
  GtkWidget *parent = gtk_widget_get_parent (GTK_WIDGET (clock));

  if (GTK_IS_BOX (parent))
    gtk_box_reorder_child (GTK_BOX (parent), GTK_WIDGET (clock),
                           g_value_get_boolean (&clock->settings[PROP_LAST]) ? -1 : 0);
}

static void
reset_setting (GObject *object, guint prop)
{
  CcClock *clock = CC_CLOCK (object);

  g_value_reset (&clock->settings[prop]);
  g_param_value_set_default (props[prop], &clock->settings[prop]);
  if (prop == PROP_LAST)
    place (clock);
  cc_clock_update (clock);
}

static void
cc_clock_set_property (GObject *object, guint prop, const GValue *value, GParamSpec *pspec)
{
  CcClock *clock = CC_CLOCK (object);

  if (prop == PROP_0 || prop >= N_PROPS)
    {
      G_OBJECT_WARN_INVALID_PROPERTY_ID (object, prop, pspec);
      return;
    }
  g_value_copy (value, g_value_reset (&clock->settings[prop]));
  if (prop == PROP_LAST)
    place (clock);
  if (clock->constructed) /* not while g_object_new sets the defaults */
    cc_clock_update (clock);
}

static void
cc_clock_get_property (GObject *object, guint prop, GValue *value, GParamSpec *pspec)
{
  CcClock *clock = CC_CLOCK (object);

  if (prop == PROP_0 || prop >= N_PROPS)
    {
      G_OBJECT_WARN_INVALID_PROPERTY_ID (object, prop, pspec);
      return;
    }
  g_value_copy (&clock->settings[prop], value);
}

void
cc_clock_follow_settings (CcClock *clock, const char *property_base)
{
  if (clock->followed)
    return;
  clock->followed = TRUE;
  clock->following = cc_settings_follow (G_OBJECT (clock), property_base, props, N_PROPS, reset_setting);
}

void
cc_clock_set_tick_handler (CcClock *clock, CcClockTicked on_tick, gpointer user_data)
{
  clock->on_tick = on_tick;
  clock->tick_data = user_data;
}

static void
show_or_hide (CcClock *clock)
{
  gtk_widget_set_visible (GTK_WIDGET (clock), clock->panel_clock == NULL || !cc_panel_clock_shown (clock->panel_clock));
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

static gboolean
on_button_release (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  CcClock *clock = CC_CLOCK (widget);

  if (cc_button_release_is_menu (widget))
    return FALSE; /* the click was for Xfce's plugin menu */
  if (clock->on_click != NULL)
    clock->on_click (clock, event->time, clock->user_data);
  return FALSE;
}

void
cc_clock_set_open (CcClock *clock, gboolean open)
{
  /* The tooltip (today, the lunar date) would cover the calendar, which says the same. */
  clock->open = open;
  gtk_widget_set_has_tooltip (GTK_WIDGET (clock), !open);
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

  g_clear_pointer (&clock->following, cc_settings_free);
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
  if (clock->look != NULL)
    {
      g_signal_handlers_disconnect_by_data (clock->look, clock);
      g_clear_object (&clock->look);
    }
  clock->on_tick = NULL;
  G_OBJECT_CLASS (cc_clock_parent_class)->dispose (object);
}

static void
cc_clock_finalize (GObject *object)
{
  CcClock *clock = CC_CLOCK (object);

  g_free (clock->language);
  g_free (clock->time_language);
  for (guint prop = 1; prop < N_PROPS; prop++)
    g_value_unset (&clock->settings[prop]);
  G_OBJECT_CLASS (cc_clock_parent_class)->finalize (object);
}

static void
cc_clock_class_init (CcClockClass *klass)
{
  GObjectClass *object_class = G_OBJECT_CLASS (klass);
  GParamFlags flags = G_PARAM_READWRITE | G_PARAM_EXPLICIT_NOTIFY | G_PARAM_STATIC_STRINGS;

  object_class->dispose = cc_clock_dispose;
  object_class->finalize = cc_clock_finalize;
  object_class->set_property = cc_clock_set_property;
  object_class->get_property = cc_clock_get_property;
  props[PROP_FORMAT] = g_param_spec_string (CC_CLOCK_FORMAT, NULL, NULL, "", flags);
  props[PROP_LUNAR] = g_param_spec_string (CC_CLOCK_LUNAR, NULL, NULL, CC_CLOCK_LUNAR_WORDS[0], flags);
  props[PROP_SECONDS] = g_param_spec_boolean (CC_CLOCK_SECONDS, NULL, NULL, FALSE, flags);
  props[PROP_BOLD] = g_param_spec_boolean (CC_CLOCK_BOLD, NULL, NULL, TRUE, flags);
  props[PROP_LAST] = g_param_spec_boolean (CC_CLOCK_LAST, NULL, NULL, FALSE, flags);
  g_object_class_install_properties (object_class, N_PROPS, props);
}

static void
cc_clock_init (CcClock *clock)
{
  /* No space between them: CaramOS Looks draws its pill on each label (#clock-button label), and joins the two while
   * the lunar date shows (caramos-cc-clock-has-lunar on the button). */
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);

  clock->box = box;
  clock->language = g_strdup (g_get_language_names ()[0]);
  clock->time_language = cc_lunar_time_language ();
  gtk_widget_set_name (GTK_WIDGET (clock), "clock-button");
  gtk_button_set_relief (GTK_BUTTON (clock), GTK_RELIEF_NONE);
  cc_settings_init_values (clock->settings, props, N_PROPS);
  clock->label = cc_styled (gtk_label_new (NULL), "caramos-cc-clock-label", NULL);
  /* Lighter than the time, as on Cinnamon, by CaramOS Looks' CSS; mùng 1 and rằm add caramos-cc-clock-lunar-mark. */
  clock->lunar = cc_styled (gtk_label_new (NULL), "caramos-cc-clock-lunar", NULL);
  /* The lines of a clock on a taskbar down the side, centred in the bar's width. */
  gtk_label_set_justify (GTK_LABEL (clock->label), GTK_JUSTIFY_CENTER);
  gtk_label_set_justify (GTK_LABEL (clock->lunar), GTK_JUSTIFY_CENTER);
  gtk_box_pack_start (GTK_BOX (box), clock->label, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), clock->lunar, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (clock), box);
  gtk_widget_show (box);
  gtk_widget_show (clock->label);
  gtk_widget_set_no_show_all (GTK_WIDGET (clock), TRUE); /* shown or hidden by show_or_hide only */
  g_signal_connect (clock, "button-press-event", G_CALLBACK (cc_button_press_filter), NULL);
  g_signal_connect (clock, "button-release-event", G_CALLBACK (on_button_release), NULL);
}

void
cc_clock_set_orientation (CcClock *clock, GtkOrientation orientation)
{
  gboolean vertical = orientation == GTK_ORIENTATION_VERTICAL;

  if (vertical == clock->vertical)
    return;
  clock->vertical = vertical;
  /* The lunar date under the time, and a long one ("mùng 8 tháng 11") in lines as narrow as the bar. */
  gtk_orientable_set_orientation (GTK_ORIENTABLE (clock->box), orientation);
  gtk_label_set_line_wrap (GTK_LABEL (clock->lunar), vertical);
  cc_set_class (GTK_WIDGET (clock), "caramos-cc-vertical", vertical);
  cc_clock_update (clock);
}

GtkWidget *
cc_clock_new (CcPanelClock *panel_clock, CcLook *look, CcClockClicked on_click, gpointer user_data)
{
  CcClock *clock = g_object_new (CC_TYPE_CLOCK, NULL);

  clock->constructed = TRUE;
  if (panel_clock != NULL)
    clock->panel_clock = g_object_ref (panel_clock);
  if (look != NULL)
    {
      clock->look = g_object_ref (look);
      g_signal_connect_swapped (look, "changed", G_CALLBACK (cc_clock_update), clock);
    }
  clock->on_click = on_click;
  clock->user_data = user_data;
  cc_clock_update (clock);
  if (panel_clock != NULL)
    g_signal_connect_swapped (panel_clock, "changed", G_CALLBACK (show_or_hide), clock);
  show_or_hide (clock);
  clock->cancellable = g_cancellable_new ();
  g_bus_get (G_BUS_TYPE_SYSTEM, clock->cancellable, on_system_bus, clock);
  return GTK_WIDGET (clock);
}
