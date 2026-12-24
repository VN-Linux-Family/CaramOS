/*
 * CaramOS Control Center for the Xfce panel: "Hôm nay", the panel item caramos-today (today-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-today.h. The words and the moon are those of the Cinnamon applet (look/caramos-today/applet.js of
 * caramos-looks), which writes Vietnamese in a Vietnamese session and English in any other.
 */

#include <math.h>

#include "cc-appearance.h"
#include "cc-calendar.h"
#include "cc-i18n.h"
#include "cc-look.h"
#include "cc-lunar.h"
#include "cc-settings.h"
#include "cc-status.h"
#include "cc-text.h"
#include "cc-today.h"
#include "cc-widgets.h"

#define LINES_GAP 9 /* between the moon and the two lines */
#define MOON_SIZE 22 /* without CSS */

const char *const CC_TODAY_WEEKDAY_WORDS[] = { "full", "short", NULL };

static const char *const DAYS_VI[] = { "Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy" };
static const char *const SHORT_DAYS_VI[] = { "CN", "T2", "T3", "T4", "T5", "T6", "T7" };
static const char *const DAYS_EN[] = { "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday" };
static const char *const SHORT_DAYS_EN[] = { "Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat" };
/* English names the month: "10/12" reads as October 12 to an American. */
static const char *const MONTHS_EN[] = { "Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec" };

/* ---- the words and the moon (no display) ---- */

void
cc_today_texts (GDateTime *now, const char *weekday, const char *language, char **day, char **lunar, int *lunar_day)
{
  gboolean vi = cc_lunar_is_vietnamese (language);
  gboolean short_days = cc_status_word (CC_TODAY_WEEKDAY_WORDS, weekday) == CC_TODAY_WEEKDAY_SHORT;
  const char *const *days = vi ? (short_days ? SHORT_DAYS_VI : DAYS_VI) : (short_days ? SHORT_DAYS_EN : DAYS_EN);
  int date = g_date_time_get_day_of_month (now);
  int month = g_date_time_get_month (now);
  CcLunarDate moon = cc_lunar_date (date, month, g_date_time_get_year (now));
  const char *name = days[g_date_time_get_day_of_week (now) % 7]; /* GLib: Monday 1 ... Sunday 7 */
  const char *leap = moon.leap ? (vi ? " nhuận" : " (leap)") : "";
  char *month_name;

  if (vi)
    *day = g_strdup_printf ("%s, %d/%d", name, date, month);
  else
    *day = g_strdup_printf ("%s, %d %s", name, date, MONTHS_EN[month - 1]);

  if (vi && moon.month == 1)
    month_name = g_strdup_printf ("Giêng%s", leap);
  else if (vi && moon.month == 12)
    month_name = g_strdup_printf ("Chạp%s", leap);
  else
    month_name = g_strdup_printf ("%d%s", moon.month, leap);
  if (moon.day == 0)
    *lunar = g_strdup ("");
  else if (moon.day == 1)
    *lunar = vi ? g_strdup_printf ("Mùng 1 tháng %s", month_name)
                : g_strdup_printf ("Lunar month %s begins", month_name);
  else if (moon.day == 15)
    *lunar = vi ? g_strdup_printf ("Rằm tháng %s", month_name)
                : g_strdup_printf ("Full moon, lunar month %s", month_name);
  else
    *lunar = vi ? g_strdup_printf ("%d/%d%s âm lịch", moon.day, moon.month, leap)
                : g_strdup_printf ("Lunar month %s, day %d", month_name, moon.day);
  g_free (month_name);
  if (lunar_day != NULL)
    *lunar_day = moon.day;
}

double
cc_today_moon_phase (int lunar_day)
{
  return (MAX (lunar_day, 1) - 1) / 29.53;
}

static void
moon_colour (cairo_t *cr, gboolean lit)
{
  if (lit)
    cairo_set_source_rgba (cr, 0.98, 0.80, 0.36, 1);
  else
    cairo_set_source_rgba (cr, 0.20, 0.27, 0.42, 0.92);
}

void
cc_today_draw_moon (cairo_t *cr, int width, int height, int lunar_day)
{
  double r = MIN (width, height) / 2.0 - 1.5, cx = width / 2.0, cy = height / 2.0;
  /* Phase 0 at the new moon (mùng 1), 0.5 at the full moon (rằm); lit from the right while it waxes. */
  double phase = cc_today_moon_phase (lunar_day);
  double k = cos (2 * G_PI * phase);
  double rx = MAX (0.01, fabs (k) * r);

  cairo_save (cr);
  /* The applet draws on a surface of its own, then Cinnamon lays it on the panel: the crescent's SOURCE below
   * replaces the moon's pixels only, never the panel's. */
  cairo_push_group (cr);
  cairo_new_path (cr);
  /* Warm moonlight on a night-blue disc: even the new moon reads as a moon, not an empty circle. */
  cairo_arc (cr, cx, cy, r, 0, 2 * G_PI);
  moon_colour (cr, FALSE);
  cairo_fill (cr);
  /* The lit half... */
  if (phase < 0.5)
    cairo_arc (cr, cx, cy, r, -G_PI / 2, G_PI / 2);
  else
    cairo_arc_negative (cr, cx, cy, r, -G_PI / 2, G_PI / 2);
  cairo_close_path (cr);
  moon_colour (cr, TRUE);
  cairo_fill (cr);
  /* ...then the terminator, an ellipse: dark over the lit half for a crescent, lit over the dark half past the
   * quarter. */
  cairo_save (cr);
  cairo_translate (cr, cx, cy);
  cairo_scale (cr, rx / r, 1);
  cairo_arc (cr, 0, 0, r, 0, 2 * G_PI);
  cairo_restore (cr);
  moon_colour (cr, k <= 0);
  /* A crescent: the ellipse goes back to the dark disc colour, so the dark does not add up. */
  if (k > 0)
    cairo_set_operator (cr, CAIRO_OPERATOR_SOURCE);
  cairo_fill (cr);
  cairo_set_operator (cr, CAIRO_OPERATOR_OVER);
  /* A rim of moonlight round the disc. */
  cairo_arc (cr, cx, cy, r, 0, 2 * G_PI);
  cairo_set_source_rgba (cr, 0.98, 0.80, 0.36, 0.55);
  cairo_set_line_width (cr, 1);
  cairo_stroke (cr);
  cairo_pop_group_to_source (cr);
  cairo_paint (cr);
  cairo_restore (cr);
}

/* ---- the button ---- */

enum
{
  PROP_0,
  PROP_LUNAR,
  PROP_WEEKDAY,
  PROP_MOON,
  N_PROPS
};
static GParamSpec *props[N_PROPS];

struct _CcToday
{
  GtkButton parent_instance;

  GtkWidget *moon;
  GtkWidget *day;
  GtkWidget *lunar;
  CcLook *look;
  CcAppearance *appearance;
  CcCalendar *calendar;
  char *language;
  int lunar_day;
  int shown;     /* the date on show, yyyymmdd; 0: none yet, or the words must be made again */
  guint timer_id;
  GCancellable *cancellable;
  GDBusConnection *system_bus;
  guint sleep_id;
  GValue settings[N_PROPS];
  CcSettings *following;
  gboolean followed;
};

G_DEFINE_FINAL_TYPE (CcToday, cc_today, GTK_TYPE_BUTTON)

static gboolean
tick (gpointer user_data)
{
  CcToday *today = user_data;

  today->timer_id = 0;
  cc_today_update (today);
  return G_SOURCE_REMOVE;
}

void
cc_today_update (CcToday *today)
{
  GDateTime *now = g_date_time_new_now_local ();
  int date = g_date_time_get_year (now) * 10000 + g_date_time_get_month (now) * 100
             + g_date_time_get_day_of_month (now);
  int delay;

  /* The date changes once a day: checked a minute after the minute starts, the words made again only then. */
  if (date != today->shown)
    {
      GDate *gdate = g_date_new_dmy (g_date_time_get_day_of_month (now), g_date_time_get_month (now),
                                     g_date_time_get_year (now));
      char *day, *lunar, *tooltip;
      AtkObject *accessible = gtk_widget_get_accessible (GTK_WIDGET (today));

      cc_today_texts (now, g_value_get_string (&today->settings[PROP_WEEKDAY]), today->language, &day, &lunar,
                      &today->lunar_day);
      gtk_label_set_text (GTK_LABEL (today->day), day);
      gtk_label_set_text (GTK_LABEL (today->lunar), lunar);
      /* The full lunar date, as the clock's tooltip. */
      tooltip = cc_lunar_text (gdate, today->language);
      gtk_widget_set_tooltip_text (GTK_WIDGET (today), tooltip);
      if (today->calendar != NULL && gtk_widget_get_visible (GTK_WIDGET (today->calendar)))
        gtk_widget_set_has_tooltip (GTK_WIDGET (today), FALSE);
      if (accessible != NULL)
        {
          char *name = g_strdup_printf ("%s\n%s", day, tooltip);

          atk_object_set_name (accessible, name);
          g_free (name);
        }
      gtk_widget_queue_draw (today->moon);
      today->shown = date;
      g_free (tooltip);
      g_free (lunar);
      g_free (day);
      g_date_free (gdate);
    }
  gtk_widget_set_visible (today->lunar, g_value_get_boolean (&today->settings[PROP_LUNAR]));
  gtk_widget_set_visible (today->moon, g_value_get_boolean (&today->settings[PROP_MOON]));

  if (today->timer_id != 0)
    g_source_remove (today->timer_id);
  delay = (60 - g_date_time_get_second (now)) * 1000 - g_date_time_get_microsecond (now) / 1000 + 50;
  today->timer_id = g_timeout_add (MAX (delay, 50), tick, today);
  g_date_time_unref (now);
}

/* A drawing area has no size of its own in CSS: its min-width and min-height (22 px in panel.css, CaramOS Looks may
 * change them) become its size request. */
static void
on_moon_style_updated (GtkWidget *moon, gpointer user_data)
{
  int width = 0, height = 0;

  gtk_style_context_get (gtk_widget_get_style_context (moon), gtk_widget_get_state_flags (moon), "min-width", &width,
                         "min-height", &height, NULL);
  gtk_widget_set_size_request (moon, width > 0 ? width : MOON_SIZE, height > 0 ? height : MOON_SIZE);
}

static gboolean
on_moon_draw (GtkWidget *moon, cairo_t *cr, gpointer user_data)
{
  CcToday *today = user_data;

  cc_today_draw_moon (cr, gtk_widget_get_allocated_width (moon), gtk_widget_get_allocated_height (moon),
                      today->lunar_day);
  return FALSE;
}

/* A setting changed: the words again (weekday), or the lunar line shown or hidden; the same widgets. */
static void
setting_changed (CcToday *today)
{
  today->shown = 0;
  cc_today_update (today);
}

static void
reset_setting (GObject *object, guint prop)
{
  CcToday *today = CC_TODAY (object);

  g_value_reset (&today->settings[prop]);
  g_param_value_set_default (props[prop], &today->settings[prop]);
  setting_changed (today);
}

static void
cc_today_set_property (GObject *object, guint prop, const GValue *value, GParamSpec *pspec)
{
  CcToday *today = CC_TODAY (object);

  if (prop == PROP_0 || prop >= N_PROPS)
    {
      G_OBJECT_WARN_INVALID_PROPERTY_ID (object, prop, pspec);
      return;
    }
  g_value_copy (value, g_value_reset (&today->settings[prop]));
  if (today->day != NULL) /* not while g_object_new sets the defaults */
    setting_changed (today);
}

static void
cc_today_get_property (GObject *object, guint prop, GValue *value, GParamSpec *pspec)
{
  CcToday *today = CC_TODAY (object);

  if (prop == PROP_0 || prop >= N_PROPS)
    {
      G_OBJECT_WARN_INVALID_PROPERTY_ID (object, prop, pspec);
      return;
    }
  g_value_copy (&today->settings[prop], value);
}

void
cc_today_follow_settings (CcToday *today, const char *property_base)
{
  if (today->followed)
    return;
  today->followed = TRUE;
  today->following = cc_settings_follow (G_OBJECT (today), property_base, props, N_PROPS, reset_setting);
}

/* A timer does not count the time the computer slept: after waking up, the date is checked at once. */
static void
on_sleep (GDBusConnection *connection, const char *sender, const char *path, const char *interface,
          const char *signal, GVariant *parameters, gpointer user_data)
{
  gboolean going_to_sleep = TRUE;

  if (g_variant_is_of_type (parameters, G_VARIANT_TYPE ("(b)")))
    g_variant_get (parameters, "(b)", &going_to_sleep);
  /* Awake: the words again, whatever day it is (the time zone may have changed too). */
  if (!going_to_sleep)
    setting_changed (CC_TODAY (user_data));
}

static void
on_system_bus (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GError *error = NULL;
  GDBusConnection *bus = g_bus_get_finish (result, &error);
  CcToday *today;

  if (bus == NULL)
    {
      /* Cancelled: the button is gone, do not touch it. */
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_debug ("today: no system bus: %s", error->message);
      g_error_free (error);
      return;
    }
  today = user_data;
  today->system_bus = bus;
  today->sleep_id = g_dbus_connection_signal_subscribe (bus, "org.freedesktop.login1", "org.freedesktop.login1.Manager",
                                                        "PrepareForSleep", "/org/freedesktop/login1", NULL,
                                                        G_DBUS_SIGNAL_FLAGS_NONE, on_sleep, today, NULL);
}

/* The calendar's style sheet is the Control Center's: loaded once per panel, again when the accent changes. */
static void
load_style (CcToday *today)
{
  char *accent = cc_appearance_accent_color (today->appearance);
  char *theme = cc_appearance_gtk_theme (today->appearance);
  const char *trough = cc_trough_for_theme (theme);

  if (!cc_style_loaded_with (accent, trough))
    cc_style_load (accent, trough);
  g_free (theme);
  g_free (accent);
}

/* While the calendar is open the button stays :checked (for CaramOS Looks' CSS) and has no tooltip, which would
 * cover the calendar. */
static void
on_calendar_shown (GtkWidget *calendar, gpointer user_data)
{
  GtkWidget *today = user_data;

  gtk_widget_set_has_tooltip (today, FALSE);
  gtk_widget_set_state_flags (today, GTK_STATE_FLAG_CHECKED, FALSE);
}

static void
on_calendar_hidden (GtkWidget *calendar, gpointer user_data)
{
  GtkWidget *today = user_data;

  gtk_widget_set_has_tooltip (today, TRUE);
  gtk_widget_unset_state_flags (today, GTK_STATE_FLAG_CHECKED);
}

/* As the clock (cc-clockitem.c): the calendar with lunar dates, anchored to this button. */
static gboolean
on_button_release (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  CcToday *today = CC_TODAY (widget);
  GdkWindow *window = gtk_widget_get_window (widget);
  GdkRectangle anchor;
  GtkAllocation allocation;

  if (cc_button_release_is_menu (widget))
    return FALSE; /* the click was for Xfce's plugin menu */
  if (today->calendar == NULL)
    {
      today->calendar = cc_calendar_new (today->appearance);
      g_signal_connect (today->calendar, "show", G_CALLBACK (on_calendar_shown), today);
      g_signal_connect (today->calendar, "hide", G_CALLBACK (on_calendar_hidden), today);
    }
  cc_set_class (GTK_WIDGET (today->calendar), "caramos-cc-look-lunar", cc_look_date_lunar (today->look));
  cc_card_popup_set_margins (CC_CARD_POPUP (today->calendar), cc_look_popup_edge (today->look),
                             cc_look_popup_gap (today->look));
  if (window != NULL)
    {
      gdk_window_get_origin (window, &anchor.x, &anchor.y);
      gtk_widget_get_allocation (widget, &allocation);
      anchor.x += allocation.x;
      anchor.y += allocation.y;
      anchor.width = allocation.width;
      anchor.height = allocation.height;
    }
  cc_card_popup_toggle (CC_CARD_POPUP (today->calendar), window != NULL ? &anchor : NULL, event->time);
  return FALSE;
}

static void
cc_today_dispose (GObject *object)
{
  CcToday *today = CC_TODAY (object);

  g_clear_pointer (&today->following, cc_settings_free);
  if (today->timer_id != 0)
    {
      g_source_remove (today->timer_id);
      today->timer_id = 0;
    }
  if (today->cancellable != NULL)
    {
      g_cancellable_cancel (today->cancellable);
      g_clear_object (&today->cancellable);
    }
  if (today->system_bus != NULL)
    {
      g_dbus_connection_signal_unsubscribe (today->system_bus, today->sleep_id);
      today->sleep_id = 0;
      g_clear_object (&today->system_bus);
    }
  if (today->calendar != NULL)
    {
      g_signal_handlers_disconnect_by_data (today->calendar, today);
      gtk_widget_destroy (GTK_WIDGET (today->calendar));
      today->calendar = NULL;
    }
  if (today->appearance != NULL)
    {
      g_signal_handlers_disconnect_by_data (today->appearance, today);
      g_clear_object (&today->appearance);
    }
  g_clear_object (&today->look);
  G_OBJECT_CLASS (cc_today_parent_class)->dispose (object);
}

static void
cc_today_finalize (GObject *object)
{
  CcToday *today = CC_TODAY (object);

  g_free (today->language);
  for (guint prop = 1; prop < N_PROPS; prop++)
    g_value_unset (&today->settings[prop]);
  G_OBJECT_CLASS (cc_today_parent_class)->finalize (object);
}

static void
cc_today_class_init (CcTodayClass *klass)
{
  GObjectClass *object_class = G_OBJECT_CLASS (klass);
  GParamFlags flags = G_PARAM_READWRITE | G_PARAM_EXPLICIT_NOTIFY | G_PARAM_STATIC_STRINGS;

  object_class->dispose = cc_today_dispose;
  object_class->finalize = cc_today_finalize;
  object_class->set_property = cc_today_set_property;
  object_class->get_property = cc_today_get_property;
  props[PROP_LUNAR] = g_param_spec_boolean (CC_TODAY_LUNAR, NULL, NULL, TRUE, flags);
  props[PROP_WEEKDAY] = g_param_spec_string (CC_TODAY_WEEKDAY, NULL, NULL, CC_TODAY_WEEKDAY_WORDS[0], flags);
  props[PROP_MOON] = g_param_spec_boolean (CC_TODAY_MOON, NULL, NULL, TRUE, flags);
  g_object_class_install_properties (object_class, N_PROPS, props);
  /* Not a button node: the theme's rules for panel buttons would beat panel.css, which is below the theme so that
   * CaramOS Looks can restyle it (see panel.css). */
  gtk_widget_class_set_css_name (GTK_WIDGET_CLASS (klass), "caramos-today-button");
}

static void
cc_today_init (CcToday *today)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, LINES_GAP);
  GtkWidget *lines = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);

  today->language = g_strdup (g_get_language_names ()[0]);
  cc_settings_init_values (today->settings, props, N_PROPS);
  gtk_widget_set_name (GTK_WIDGET (today), "caramos-today");
  cc_set_class (GTK_WIDGET (today), "caramos-cc-today", TRUE);
  gtk_button_set_relief (GTK_BUTTON (today), GTK_RELIEF_NONE);

  today->moon = cc_styled (gtk_drawing_area_new (), "caramos-cc-today-moon", NULL);
  gtk_widget_set_name (today->moon, "caramos-today-moon");
  gtk_widget_set_valign (today->moon, GTK_ALIGN_CENTER);
  g_signal_connect (today->moon, "draw", G_CALLBACK (on_moon_draw), today);
  g_signal_connect (today->moon, "style-updated", G_CALLBACK (on_moon_style_updated), NULL);
  on_moon_style_updated (today->moon, NULL);

  today->day = cc_styled (gtk_label_new (NULL), "caramos-cc-today-day", NULL);
  gtk_widget_set_name (today->day, "caramos-today-day");
  today->lunar = cc_styled (gtk_label_new (NULL), "caramos-cc-today-lunar", NULL);
  gtk_widget_set_name (today->lunar, "caramos-today-lunar");
  gtk_label_set_xalign (GTK_LABEL (today->day), 0);
  gtk_label_set_xalign (GTK_LABEL (today->lunar), 0);
  gtk_widget_set_no_show_all (today->lunar, TRUE); /* shown by the "lunar" setting only */
  gtk_widget_set_no_show_all (today->moon, TRUE);  /* and the moon by "moon" (today-2) */
  gtk_box_pack_start (GTK_BOX (lines), today->day, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (lines), today->lunar, FALSE, FALSE, 0);
  gtk_widget_set_valign (lines, GTK_ALIGN_CENTER);

  gtk_box_pack_start (GTK_BOX (box), today->moon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), lines, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (today), box);
  gtk_widget_show_all (box);
  gtk_widget_show (GTK_WIDGET (today));
  g_signal_connect (today, "button-press-event", G_CALLBACK (cc_button_press_filter), NULL);
  g_signal_connect (today, "button-release-event", G_CALLBACK (on_button_release), NULL);
}

GtkWidget *
cc_today_new (void)
{
  CcToday *today = g_object_new (CC_TYPE_TODAY, NULL);

  cc_i18n_init ();
  today->look = cc_look_new ();
  today->appearance = cc_appearance_new ();
  cc_appearance_set_look (today->appearance, today->look);
  g_signal_connect_swapped (today->appearance, "changed", G_CALLBACK (load_style), today);
  load_style (today);
  cc_today_update (today);
  today->cancellable = g_cancellable_new ();
  g_bus_get (G_BUS_TYPE_SYSTEM, today->cancellable, on_system_bus, today);
  return GTK_WIDGET (today);
}

GtkWidget *
cc_today_moon (CcToday *today)
{
  return today->moon;
}

GtkWidget *
cc_today_day_label (CcToday *today)
{
  return today->day;
}

GtkWidget *
cc_today_lunar_label (CcToday *today)
{
  return today->lunar;
}

GtkWidget *
cc_today_calendar (CcToday *today)
{
  return today->calendar != NULL ? GTK_WIDGET (today->calendar) : NULL;
}
