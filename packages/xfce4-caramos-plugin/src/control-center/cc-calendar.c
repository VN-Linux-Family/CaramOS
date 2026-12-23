/*
 * CaramOS Control Center for the Xfce panel: the clock's calendar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-calendar.h. The first day of the week comes from the locale (LC_TIME) the first time the calendar opens:
 * gtk_init, in the panel as in the tests, has called setlocale (LC_ALL, ""), which cc_month_locale_week_start needs.
 */

#include <gdk/gdkkeysyms.h>
#include <string.h>

#include "cc-calendar.h"
#include "cc-i18n.h"
#include "cc-lunar.h"
#include "cc-month.h"
#include "cc-util.h"
#include "cc-widgets.h"

#define N_CELLS 42

typedef struct
{
  CcCalendar *calendar;
  GtkWidget *button;
  GtkWidget *number;
  GtkWidget *lunar;
  GDate date;
} DayCell;

struct _CcCalendar
{
  CcCardPopup parent_instance;

  CcAppearance *appearance;
  char *language;      /* the words, such as the lunar line */
  char *time_language; /* the dates */
  int first_day;       /* from the locale, the first time the calendar opens; -1 before */
  GDate today;
  int shown_year, shown_month;
  GtkWidget *weekday, *date, *lunar;
  GtkWidget *month_label, *year_label;
  GtkWidget *headings[7];
  DayCell cells[N_CELLS];
  GtkWidget *footer;
};

G_DEFINE_FINAL_TYPE (CcCalendar, cc_calendar, CC_TYPE_CARD_POPUP)

static GDateTime *
local (const GDate *date)
{
  return g_date_time_new_local (g_date_get_year (date), g_date_get_month (date), g_date_get_day (date), 0, 0, 0);
}

static char *
format_date (const GDate *date, const char *format)
{
  GDateTime *time = local (date);
  char *text = time != NULL ? g_date_time_format (time, format) : NULL;

  if (time != NULL)
    g_date_time_unref (time);
  return text != NULL ? text : g_strdup ("");
}

static GtkWidget *
centered (const char *css_class)
{
  GtkWidget *label = cc_styled (gtk_label_new (NULL), css_class, NULL);

  gtk_label_set_xalign (GTK_LABEL (label), 0.5);
  return label;
}

static void
set_accessible_name (GtkWidget *widget, const char *name)
{
  AtkObject *accessible = gtk_widget_get_accessible (widget);

  if (accessible != NULL)
    atk_object_set_name (accessible, name);
}

static void
turn (CcCalendar *calendar, int months)
{
  int year = calendar->shown_year, month = calendar->shown_month;

  cc_month_shifted (&year, &month, months);
  cc_calendar_show_month (calendar, year, month);
}

static void
back_month (GtkWidget *button, gpointer data)
{
  turn (data, -1);
}

static void
forward_month (GtkWidget *button, gpointer data)
{
  turn (data, 1);
}

static void
back_year (GtkWidget *button, gpointer data)
{
  turn (data, -12);
}

static void
forward_year (GtkWidget *button, gpointer data)
{
  turn (data, 12);
}

static GtkWidget *
arrow (const char *icon_name, const char *name, GCallback on_click, CcCalendar *calendar)
{
  GtkWidget *button = cc_styled (gtk_button_new (), "caramos-cc-cal-arrow", NULL);

  gtk_container_add (GTK_CONTAINER (button), cc_icon_new (CC_ICON (icon_name), 14, "caramos-cc-arrow-icon"));
  gtk_widget_set_can_focus (button, FALSE);
  set_accessible_name (button, name);
  g_signal_connect (button, "clicked", on_click, calendar);
  return button;
}

static void
show_today_month (CcCalendar *calendar)
{
  cc_calendar_show_month (calendar, g_date_get_year (&calendar->today), g_date_get_month (&calendar->today));
}

/* A day of the month before or after: show its month, as GTK's calendar does. */
static void
on_day (GtkWidget *button, gpointer data)
{
  DayCell *cell = data;
  int year = g_date_get_year (&cell->date), month = g_date_get_month (&cell->date);

  if (year != cell->calendar->shown_year || month != cell->calendar->shown_month)
    cc_calendar_show_month (cell->calendar, year, month);
}

static void
set_day (DayCell *cell, const GDate *date, int shown_month, const GDate *today, const char *language)
{
  CcLunarDate day = cc_lunar_date (g_date_get_day (date), g_date_get_month (date), g_date_get_year (date));
  gboolean other = (int) g_date_get_month (date) != shown_month;
  char *number = g_strdup_printf ("%d", g_date_get_day (date));
  char *lunar = cc_lunar_cell_text (day);
  char *when = format_date (date, "%A %x");
  char *lunar_text = cc_lunar_text ((GDate *) date, language);
  char *name = g_strjoin (*lunar_text != '\0' ? ", " : "", when, lunar_text, NULL);

  cell->date = *date;
  gtk_label_set_text (GTK_LABEL (cell->number), number);
  gtk_label_set_text (GTK_LABEL (cell->lunar), lunar);
  cc_set_class (cell->button, "caramos-cc-cal-other-month", other);
  cc_set_class (cell->button, "caramos-cc-cal-today", g_date_compare (date, today) == 0);
  cc_set_class (cell->number, "caramos-cc-cal-weekend", cc_month_weekend (g_date_get_weekday (date) % 7));
  cc_set_class (cell->lunar, "caramos-cc-cal-mark", cc_lunar_marked (day) && !other);
  set_accessible_name (cell->button, name);
  g_free (name);
  g_free (lunar_text);
  g_free (when);
  g_free (lunar);
  g_free (number);
}

void
cc_calendar_show_month (CcCalendar *calendar, int year, int month)
{
  GDate first, days[N_CELLS];
  char *text;

  calendar->shown_year = year;
  calendar->shown_month = month;
  g_date_clear (&first, 1);
  g_date_set_dmy (&first, 1, month, year);
  text = format_date (&first, "%B");
  gtk_label_set_text (GTK_LABEL (calendar->month_label), text);
  g_free (text);
  text = g_strdup_printf ("%d", year);
  gtk_label_set_text (GTK_LABEL (calendar->year_label), text);
  g_free (text);
  cc_month_days (year, month, calendar->first_day >= 0 ? calendar->first_day : 1, days);
  for (int i = 0; i < N_CELLS; i++)
    set_day (&calendar->cells[i], &days[i], month, &calendar->today, calendar->language);
}

void
cc_calendar_shown (CcCalendar *calendar, int *year, int *month)
{
  *year = calendar->shown_year;
  *month = calendar->shown_month;
}

static void
show_today (CcCalendar *calendar)
{
  GDateTime *now = g_date_time_new_now_local ();
  char *text, *lunar, *name, *joined, **parts;
  int lunar_year;

  g_date_clear (&calendar->today, 1);
  g_date_set_dmy (&calendar->today, g_date_time_get_day_of_month (now), g_date_time_get_month (now),
                  g_date_time_get_year (now));
  text = g_date_time_format (now, "%A");
  gtk_label_set_text (GTK_LABEL (calendar->weekday), text != NULL ? text : "");
  g_free (text);
  if (cc_lunar_is_vietnamese (calendar->time_language))
    text = cc_vietnamese_date (&calendar->today);
  else
    text = g_date_time_format (now, "%-d %B %Y");
  gtk_label_set_text (GTK_LABEL (calendar->date), text != NULL ? text : "");
  g_free (text);
  /* The year's name on one line: "Bính Ngọ" is a name. */
  lunar_year = cc_lunar_date (g_date_get_day (&calendar->today), g_date_get_month (&calendar->today),
                              g_date_get_year (&calendar->today)).year;
  name = cc_lunar_year_name (lunar_year);
  lunar = cc_lunar_text (&calendar->today, calendar->language);
  parts = g_strsplit (name, " ", -1);
  joined = g_strjoinv ("\xc2\xa0", parts);
  g_strfreev (parts);
  parts = g_strsplit (lunar, name, -1);
  text = g_strjoinv (joined, parts);
  gtk_label_set_text (GTK_LABEL (calendar->lunar), text);
  g_free (text);
  g_strfreev (parts);
  g_free (joined);
  g_free (lunar);
  g_free (name);
  g_date_time_unref (now);
}

static void
time_settings (GtkWidget *button, gpointer data)
{
  cc_card_popup_hide (CC_CARD_POPUP (data));
  cc_spawn ((const char *const[]){ CC_CALENDAR_TIME_SETTINGS, NULL });
}

static void
home_clicked (GtkWidget *button, gpointer data)
{
  show_today_month (data);
}

/* Above the clock, centred on it, as Cinnamon opens its calendar; inside the screen. */
static int
calendar_left (CcCardPopup *popup, const GdkRectangle *area, int width)
{
  GdkRectangle anchor;
  int middle;
  int edge = cc_card_popup_edge (popup);

  if (cc_card_popup_get_anchor (popup, &anchor))
    middle = anchor.x + anchor.width / 2;
  else
    middle = area->x + area->width - edge - width / 2;
  return MAX (area->x + edge, MIN (middle - width / 2, area->x + area->width - edge - width));
}

static void
calendar_show_popup (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time)
{
  CcCalendar *calendar = CC_CALENDAR (popup);

  if (calendar->first_day < 0)
    {
      calendar->first_day = cc_month_locale_week_start (cc_lunar_is_vietnamese (calendar->time_language));
      for (int column = 0; column < 7; column++)
        {
          int day = (calendar->first_day + column) % 7;
          GDate date;
          char *text;

          /* 1 January 2023 was a Sunday. */
          g_date_clear (&date, 1);
          g_date_set_dmy (&date, 1 + day, 1, 2023);
          text = format_date (&date, "%a");
          gtk_label_set_text (GTK_LABEL (calendar->headings[column]), text);
          g_free (text);
          cc_set_class (calendar->headings[column], "caramos-cc-cal-weekend", cc_month_weekend (day));
        }
    }
  cc_card_popup_set_dark (popup, cc_appearance_is_dark (calendar->appearance));
  show_today (calendar);
  show_today_month (calendar);
  CC_CARD_POPUP_CLASS (cc_calendar_parent_class)->show_popup (popup, anchor, time);
  gtk_widget_set_visible (calendar->footer, cc_command_exists (CC_CALENDAR_TIME_SETTINGS));
  cc_card_popup_place (popup);
}

static gboolean
calendar_key_press (CcCardPopup *popup, GdkEventKey *event)
{
  CcCalendar *calendar = CC_CALENDAR (popup);

  switch (event->keyval)
    {
    case GDK_KEY_Page_Up:
    case GDK_KEY_Left:
      turn (calendar, -1);
      return TRUE;
    case GDK_KEY_Page_Down:
    case GDK_KEY_Right:
      turn (calendar, 1);
      return TRUE;
    case GDK_KEY_Home:
      show_today_month (calendar);
      return TRUE;
    default:
      return CC_CARD_POPUP_CLASS (cc_calendar_parent_class)->key_press (popup, event);
    }
}

/* Notches only, as the Control Center's button. */
static gboolean
on_scroll (GtkWidget *widget, GdkEventScroll *event, gpointer user_data)
{
  switch (event->direction)
    {
    case GDK_SCROLL_UP:
    case GDK_SCROLL_LEFT:
      turn (CC_CALENDAR (widget), -1);
      break;
    case GDK_SCROLL_DOWN:
    case GDK_SCROLL_RIGHT:
      turn (CC_CALENDAR (widget), 1);
      break;
    default:
      break;
    }
  return TRUE;
}

static void
cc_calendar_dispose (GObject *object)
{
  CcCalendar *calendar = CC_CALENDAR (object);

  g_clear_object (&calendar->appearance);
  G_OBJECT_CLASS (cc_calendar_parent_class)->dispose (object);
}

static void
cc_calendar_finalize (GObject *object)
{
  CcCalendar *calendar = CC_CALENDAR (object);

  g_free (calendar->language);
  g_free (calendar->time_language);
  G_OBJECT_CLASS (cc_calendar_parent_class)->finalize (object);
}

static void
cc_calendar_class_init (CcCalendarClass *klass)
{
  CcCardPopupClass *popup_class = CC_CARD_POPUP_CLASS (klass);

  G_OBJECT_CLASS (klass)->dispose = cc_calendar_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_calendar_finalize;
  popup_class->left = calendar_left;
  popup_class->show_popup = calendar_show_popup;
  popup_class->key_press = calendar_key_press;
}

static void
build (CcCalendar *calendar)
{
  GtkWidget *card = cc_card_popup_card (CC_CARD_POPUP (calendar));
  GtkWidget *home, *header, *navigation, *grid, *settings;
  const struct
  {
    GtkWidget **label;
    const char *back, *forward;
    GCallback on_back, on_forward;
  } parts[] = {
    { &calendar->month_label, _("Previous month"), _("Next month"), G_CALLBACK (back_month),
      G_CALLBACK (forward_month) },
    { &calendar->year_label, _("Previous year"), _("Next year"), G_CALLBACK (back_year), G_CALLBACK (forward_year) },
  };

  /* Its width is style.css's (CC_CALENDAR_CARD_WIDTH): CaramOS Looks lays the month out as Cinnamon's calendar of the
   * look, narrower. */
  cc_styled (card, "caramos-cc-calendar", NULL);

  /* Today: the day of the week, the date and the lunar date. A click shows this month again. */
  home = cc_styled (gtk_button_new (), "caramos-cc-cal-home", NULL);
  gtk_widget_set_can_focus (home, FALSE);
  header = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  calendar->weekday = centered ("caramos-cc-cal-weekday");
  calendar->date = centered ("caramos-cc-cal-date");
  calendar->lunar = centered ("caramos-cc-cal-lunar");
  /* The English lunar date is longer than the month is wide: it takes two lines rather than widen the card. */
  gtk_label_set_line_wrap (GTK_LABEL (calendar->lunar), TRUE);
  gtk_label_set_justify (GTK_LABEL (calendar->lunar), GTK_JUSTIFY_CENTER);
  gtk_label_set_max_width_chars (GTK_LABEL (calendar->lunar), 1);
  gtk_box_pack_start (GTK_BOX (header), calendar->weekday, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (header), calendar->date, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (header), calendar->lunar, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (home), header);
  g_signal_connect (home, "clicked", G_CALLBACK (home_clicked), calendar);
  gtk_box_pack_start (GTK_BOX (card), home, FALSE, FALSE, 0);

  /* The month and the year, each between its arrows. */
  navigation = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
  gtk_box_set_homogeneous (GTK_BOX (navigation), TRUE);
  for (guint i = 0; i < G_N_ELEMENTS (parts); i++)
    {
      GtkWidget *part = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);

      *parts[i].label = centered ("caramos-cc-cal-nav-label");
      gtk_box_pack_start (GTK_BOX (part), arrow ("pan-start-symbolic", parts[i].back, parts[i].on_back, calendar),
                          FALSE, FALSE, 0);
      gtk_box_pack_start (GTK_BOX (part), *parts[i].label, TRUE, TRUE, 0);
      gtk_box_pack_start (GTK_BOX (part),
                          arrow ("pan-end-symbolic", parts[i].forward, parts[i].on_forward, calendar), FALSE, FALSE,
                          0);
      gtk_box_pack_start (GTK_BOX (navigation), part, TRUE, TRUE, 0);
    }
  gtk_box_pack_start (GTK_BOX (card), navigation, FALSE, FALSE, 0);

  /* The days of the week, then six weeks. */
  grid = gtk_grid_new ();
  gtk_grid_set_column_homogeneous (GTK_GRID (grid), TRUE);
  for (int column = 0; column < 7; column++)
    {
      calendar->headings[column] = centered ("caramos-cc-cal-heading");
      gtk_grid_attach (GTK_GRID (grid), calendar->headings[column], column, 0, 1, 1);
    }
  for (int i = 0; i < N_CELLS; i++)
    {
      DayCell *cell = &calendar->cells[i];
      GtkWidget *box = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);

      cell->calendar = calendar;
      g_date_clear (&cell->date, 1);
      cell->button = cc_styled (gtk_button_new (), "caramos-cc-cal-day", NULL);
      gtk_widget_set_can_focus (cell->button, FALSE);
      gtk_widget_set_valign (box, GTK_ALIGN_CENTER);
      cell->number = centered ("caramos-cc-cal-day-number");
      cell->lunar = centered ("caramos-cc-cal-day-lunar");
      gtk_box_pack_start (GTK_BOX (box), cell->number, FALSE, FALSE, 0);
      gtk_box_pack_start (GTK_BOX (box), cell->lunar, FALSE, FALSE, 0);
      gtk_container_add (GTK_CONTAINER (cell->button), box);
      g_signal_connect (cell->button, "clicked", G_CALLBACK (on_day), cell);
      gtk_grid_attach (GTK_GRID (grid), cell->button, i % 7, 1 + i / 7, 1, 1);
    }
  gtk_box_pack_start (GTK_BOX (card), grid, FALSE, FALSE, 0);

  /* Date and time settings, where the system has them. */
  calendar->footer = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  gtk_box_pack_start (GTK_BOX (calendar->footer),
                      cc_styled (gtk_separator_new (GTK_ORIENTATION_HORIZONTAL), "caramos-cc-expand-separator", NULL),
                      FALSE, FALSE, 0);
  settings = cc_styled (gtk_button_new (), "caramos-cc-cal-footer", NULL);
  gtk_widget_set_can_focus (settings, FALSE);
  gtk_container_add (GTK_CONTAINER (settings),
                     cc_label_new (_("Date and Time Settings"), "caramos-cc-cal-footer-label", FALSE));
  g_signal_connect (settings, "clicked", G_CALLBACK (time_settings), calendar);
  gtk_box_pack_start (GTK_BOX (calendar->footer), settings, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (card), calendar->footer, FALSE, FALSE, 0);
  gtk_widget_show_all (calendar->footer);
  gtk_widget_set_no_show_all (calendar->footer, TRUE); /* shown when it opens only when the settings are there */

  gtk_widget_add_events (GTK_WIDGET (calendar), GDK_SCROLL_MASK); /* notches only */
  g_signal_connect (calendar, "scroll-event", G_CALLBACK (on_scroll), NULL);
}

static void
cc_calendar_init (CcCalendar *calendar)
{
  GDateTime *now = g_date_time_new_now_local ();

  calendar->language = g_strdup (g_get_language_names ()[0]);
  calendar->time_language = cc_lunar_time_language ();
  calendar->first_day = -1;
  g_date_clear (&calendar->today, 1);
  g_date_set_dmy (&calendar->today, g_date_time_get_day_of_month (now), g_date_time_get_month (now),
                  g_date_time_get_year (now));
  calendar->shown_year = g_date_get_year (&calendar->today);
  calendar->shown_month = g_date_get_month (&calendar->today);
  g_date_time_unref (now);
  build (calendar);
}

CcCalendar *
cc_calendar_new (CcAppearance *appearance)
{
  CcCalendar *calendar = g_object_new (CC_TYPE_CALENDAR, "type", GTK_WINDOW_POPUP, NULL);

  gtk_window_set_title (GTK_WINDOW (calendar), _("Calendar"));
  calendar->appearance = g_object_ref (appearance);
  return calendar;
}
