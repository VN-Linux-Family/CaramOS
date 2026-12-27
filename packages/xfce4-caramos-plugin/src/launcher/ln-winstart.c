/*
 * CaramOS launcher for the Xfce panel: the Windows 11 Start menu (launcher-5, layout = win11).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-winstart.h. The parts and their classes are winstart.js's (caramos-ws-*), so CaramOS Looks writes the same
 * rules for both editions. Built on each opening, as winstart.js is: nothing but the window is kept while it is closed.
 */

#include <gdk/gdkkeysyms.h>
#include <gio/gio.h>
#include <math.h>
#include <string.h>

#include "ln-appcenter.h"
#include "ln-desktop.h"
#include "ln-files.h"
#include "ln-i18n.h"
#include "ln-winstart.h"
#include "../unsaved-work.h"
#include "ln-zoom.h"

#define OPEN_MS 240
#define CLOSE_MS 150
#define OPEN_RISE 48
#define CLOSE_FALL 32
#define RADIUS 8
#define PIN 32 /* a pinned app's icon, and a line's: the account may want them bigger (measure) */
#define ROW 24
#define MENU_EDGE 8 /* an app's menu keeps this far from the Start's sides, as appmenu.js */

/* What Windows 11 pins out of the box, with the CaramOS app that does the same job (winstart.js's PINS), and the Xfce
 * edition's app for each Cinnamon one after a '|'. CaramOS Looks writes its own list (pins), from the same source. */
static const char DEFAULT_PINS[] =
  "firefox.desktop,nemo.desktop|thunar.desktop,caramos-app-center.desktop,"
  "cinnamon-settings.desktop|xfce-settings-manager.desktop,xviewer.desktop|org.xfce.ristretto.desktop,"
  "io.github.celluloid_player.Celluloid.desktop|celluloid.desktop|parole.desktop,"
  "org.x.editor.desktop|org.xfce.mousepad.desktop,org.gnome.Calculator.desktop|galculator.desktop,"
  "org.gnome.Calendar.desktop|org.x.clockenstein.Calendar.desktop,sticky.desktop,"
  "org.gnome.Screenshot.desktop|org.xfce.screenshooter.desktop|xfce4-screenshooter.desktop,"
  "org.gnome.Terminal.desktop|xfce4-terminal.desktop,"
  "caramos-windows-transfer.desktop,caramos-update-center.desktop,org.x.Warpinator.desktop,"
  "simple-scan.desktop,xreader.desktop,caramos-help.desktop";

typedef enum
{
  VIEW_HOME,
  VIEW_ALL,
  VIEW_MORE,
  VIEW_SEARCH,
} View;

static const char *const view_names[] = { "home", "all", "more", "search" };

struct _LnWinStart
{
  GtkWidget *window;
  GtkWidget *overlay; /* the card and the open flyout over it */
  GtkWidget *card;    /* .caramos-ws */
  GtkWidget *entry;
  GtkWidget *hint;
  GtkWidget *body;    /* .caramos-ws-body: a view's parts, built when shown */
  GtkWidget *user;
  GtkWidget *power;
  GtkWidget *fly;     /* the open account, power or app menu, or NULL */
  GtkWidget *fly_anchor; /* the button it belongs to; NULL for an app's */
  GtkGesture *press_first; /* sees a press before the tiles do (on_press_first) */
  GPtrArray *fly_items;
  int fly_chosen;     /* the flyout's entry chosen with Up and Down, -1 for none */
  GPtrArray *rows;    /* borrowed: the items arrow keys move through */
  GPtrArray *recs;    /* borrowed: the recommendations at home */
  GPtrArray *titles;  /* borrowed: a list's group titles */
  GPtrArray *header_buttons; /* borrowed */
  GtkWidget *scroll;  /* a list's scrolled window, or NULL */
  GtkWidget *grid;    /* the pinned apps at home, or NULL */
  GPtrArray *fit;     /* pinned tiles whose names are broken in two lines once styled */

  /* Ctrl and the mouse wheel (ln-zoom.h): the icons of the pinned apps and of a list's lines, and the cells that fit. */
  LnZoom *zoom;
  int pin_icon, row_icon;
  int columns, cell_w, cell_h;

  LnModel *model;
  LnSettings settings;
  gboolean dark, opaque;
  View view;
  int selected;
  gboolean picked; /* the selection moved by the keys since the query was typed: it follows its file (on_files_found) */
  char *preedit;
  char *searched; /* what the search shown looks for */
  guint search_id;
  LnFiles *files;      /* the files of the home folder for the search (ln-files.h) */
  GPtrArray *recent;   /* LnFile: the recent files, read at the first search of an opening, not at each key */

  gboolean open;
  gboolean grabbed;
  guint grab_retry;
  gint64 hidden_at;
  gboolean pressed_out;

  GdkRectangle monitor;
  int bar;
  gboolean at_top;
  int x, y; /* the window's place at rest */
  int full; /* the menu's full height on this monitor */
  guint anim_id;
  gint64 anim_start;
  gboolean anim_closing;
  double shown_alpha;
  int shown_dy;

  void (*launch) (const LnApp *app, gpointer data);
  void (*open_changed) (gboolean open, gpointer data);
  gpointer data;
  gboolean (*command_hook) (const char *const *argv, gpointer data);
  gpointer command_hook_data;
  gboolean (*uri_hook) (const char *uri, gpointer data);
  gpointer uri_hook_data;
};

static void go_home (LnWinStart *ws);
static void close_flyout (LnWinStart *ws);
static gboolean on_app_press (GtkWidget *tile, GdkEventButton *event, gpointer user_data);

/* ---- rules ---- */

char **
ln_winstart_pins (LnModel *model, const char *pins, guint max)
{
  g_auto (GStrv) entries = g_strsplit (pins != NULL && pins[0] != '\0' ? pins : DEFAULT_PINS, ",", -1);
  GPtrArray *out = g_ptr_array_new ();

  for (guint i = 0; entries[i] != NULL && out->len < max; i++)
    {
      g_auto (GStrv) choices = g_strsplit (entries[i], "|", -1);

      for (guint j = 0; choices[j] != NULL; j++)
        {
          const char *id = g_strstrip (choices[j]);
          gboolean twice = FALSE;

          if (id[0] == '\0' || model == NULL || ln_model_lookup (model, id) == NULL)
            continue;
          for (guint k = 0; k < out->len; k++)
            twice |= g_str_equal (out->pdata[k], id);
          if (!twice)
            g_ptr_array_add (out, g_strdup (id));
          break;
        }
    }
  g_ptr_array_add (out, NULL);
  return (char **) g_ptr_array_free (out, FALSE);
}

static gboolean
vietnamese (void)
{
  return g_str_has_prefix (g_get_language_names ()[0], "vi");
}

char *
ln_winstart_ago (gint64 then, gint64 now)
{
  static const char *const months[] = { "Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec" };
  gint64 d = now - then;
  g_autoptr (GDateTime) when = g_date_time_new_from_unix_local (then);
  g_autoptr (GDateTime) today = g_date_time_new_from_unix_local (now);
  g_autoptr (GDateTime) yesterday = NULL;
  gboolean vi = vietnamese ();

  if (when == NULL || today == NULL)
    return g_strdup ("");
  if (d < 60)
    return g_strdup (_("Just now"));
  if (d < 3600)
    return g_strdup_printf (_("%d min ago"), (int) (d / 60));
  if (g_date_time_get_year (when) == g_date_time_get_year (today)
      && g_date_time_get_day_of_year (when) == g_date_time_get_day_of_year (today))
    return g_strdup_printf (_("%d h ago"), (int) (d / 3600));
  yesterday = g_date_time_add_days (today, -1);
  if (g_date_time_get_year (when) == g_date_time_get_year (yesterday)
      && g_date_time_get_day_of_year (when) == g_date_time_get_day_of_year (yesterday))
    {
      g_autofree char *hm = g_strdup_printf ("%d:%02d", g_date_time_get_hour (when), g_date_time_get_minute (when));

      return g_strdup_printf (_("Yesterday at %s"), hm);
    }
  {
    gboolean other = g_date_time_get_year (when) != g_date_time_get_year (today);
    int day = g_date_time_get_day_of_month (when), month = g_date_time_get_month (when);
    g_autofree char *year = other ? g_strdup_printf ("%d", g_date_time_get_year (when)) : g_strdup ("");

    /* English names the month: "3/12" reads as March 12 to an American. */
    if (vi)
      return g_strdup_printf ("%d/%d%s%s", day, month, other ? "/" : "", year);
    return g_strdup_printf ("%d %s%s%s", day, months[month - 1], other ? " " : "", year);
  }
}

int
ln_winstart_height (int monitor_height, int bar, int natural)
{
  int full = MIN (LN_WS_HEIGHT, monitor_height - bar - 2 * LN_WS_GAP);

  if (natural > 0)
    return MAX (MIN (full, natural + 24), 1);
  return MAX (full, 1);
}

/* WORDS[FROM..TO) joined by spaces. */
static char *
join (char **words, guint from, guint to)
{
  GString *out = g_string_new ("");

  for (guint i = from; i < to; i++)
    {
      if (i > from)
        g_string_append_c (out, ' ');
      g_string_append (out, words[i]);
    }
  return g_string_free (out, FALSE);
}

void
ln_winstart_break (const char *name, int max, int (*width) (const char *text, gpointer data), gpointer data,
                   char **first, char **second)
{
  g_auto (GStrv) words = g_strsplit (name != NULL ? name : "", " ", -1);
  guint n = g_strv_length (words), cut = n;

  if (n > 0 && width (name, data) > max)
    {
      int best = G_MAXINT;

      /* Vietnamese words are syllables, so the most even break keeps compounds together ("Cài đặt / Hệ thống",
       * "Máy tính / bỏ túi"); when no break fits both lines, fill the first and ellipsize. */
      cut = 0;
      for (guint i = 1; i < n; i++)
        {
          g_autofree char *a = join (words, 0, i), *b = join (words, i, n);
          int wa = width (a, data), wb = width (b, data);

          if (wa <= max && wb <= max && MAX (wa, wb) < best)
            {
              best = MAX (wa, wb);
              cut = i;
            }
        }
      if (cut == 0)
        for (guint i = 1; i < n; i++)
          {
            g_autofree char *a = join (words, 0, i);

            if (width (a, data) > max)
              break;
            cut = i;
          }
      if (cut == 0)
        cut = 1; /* one long word: it takes the first line, ellipsized */
    }
  *first = join (words, 0, cut);
  *second = join (words, cut, n);
}

/* ---- small helpers ---- */

static GtkWidget *
styled (GtkWidget *widget, const char *css_class)
{
  gtk_style_context_add_class (gtk_widget_get_style_context (widget), css_class);
  return widget;
}

static void
set_class (GtkWidget *widget, const char *css_class, gboolean on)
{
  GtkStyleContext *context = gtk_widget_get_style_context (widget);

  if (on)
    gtk_style_context_add_class (context, css_class);
  else
    gtk_style_context_remove_class (context, css_class);
}

static GtkWidget *
icon_new (const char *icon, int size)
{
  g_autoptr (GIcon) gicon = NULL;
  GtkWidget *image;

  if (icon != NULL && icon[0] != '\0')
    gicon = g_icon_new_for_string (icon, NULL);
  if (gicon == NULL)
    gicon = g_themed_icon_new ("application-x-executable");
  image = gtk_image_new_from_gicon (gicon, GTK_ICON_SIZE_DIALOG);
  gtk_image_set_pixel_size (GTK_IMAGE (image), size);
  return image;
}

static GtkWidget *
gicon_new (GIcon *gicon, const char *fallback, int size)
{
  GtkWidget *image = gicon != NULL ? gtk_image_new_from_gicon (gicon, GTK_ICON_SIZE_DIALOG)
                                   : gtk_image_new_from_icon_name (fallback, GTK_ICON_SIZE_DIALOG);

  gtk_image_set_pixel_size (GTK_IMAGE (image), size);
  return image;
}

static GtkWidget *
label_new (const char *text, const char *css_class)
{
  GtkWidget *label = styled (gtk_label_new (text), css_class);

  gtk_label_set_xalign (GTK_LABEL (label), 0);
  gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
  return label;
}

static GtkWidget *
flat_button (const char *css_class)
{
  GtkWidget *button = styled (gtk_button_new (), css_class);

  gtk_widget_set_can_focus (button, FALSE);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  ln_button_first_click (button);
  return button;
}

static gboolean
animates (LnWinStart *ws)
{
  gboolean enabled = TRUE;

  if (ws->opaque)
    return FALSE;
  g_object_get (gtk_widget_get_settings (ws->window), "gtk-enable-animations", &enabled, NULL);
  return enabled;
}

/* The recent files that still exist, the last opened first, at most LIMIT. */
static gint
newer_first (gconstpointer a, gconstpointer b)
{
  time_t ma = gtk_recent_info_get_modified (*(GtkRecentInfo **) a);
  time_t mb = gtk_recent_info_get_modified (*(GtkRecentInfo **) b);

  return ma < mb ? 1 : ma > mb ? -1 : 0;
}

static GList *
recent_files (guint limit)
{
  GList *all = gtk_recent_manager_get_items (gtk_recent_manager_get_default ()), *out = NULL;
  g_autoptr (GPtrArray) sorted = g_ptr_array_new ();
  guint kept = 0;

  for (GList *l = all; l != NULL; l = l->next)
    g_ptr_array_add (sorted, l->data);
  g_ptr_array_sort (sorted, newer_first);
  /* Sorted first, so the disk is read for the files shown and the missing ones before them, not the whole history
   * (each exists() is a stat on the panel's thread, slow on a network folder). */
  for (guint i = 0; i < sorted->len && kept < limit; i++)
    if (gtk_recent_info_exists (sorted->pdata[i]))
      {
        out = g_list_prepend (out, gtk_recent_info_ref (sorted->pdata[i]));
        kept++;
      }
  g_list_free_full (all, (GDestroyNotify) gtk_recent_info_unref);
  return g_list_reverse (out);
}

/* ---- running things ---- */

static void
run (LnWinStart *ws, const char *const *argv)
{
  g_autoptr (GError) error = NULL;

  ln_winstart_hide (ws);
  if (ws->command_hook != NULL && ws->command_hook (argv, ws->command_hook_data))
    return;
  if (!g_spawn_async (NULL, (char **) argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, &error))
    g_warning ("launcher: %s: %s", argv[0], error->message);
}

static void
open_uri (LnWinStart *ws, const char *row_uri)
{
  g_autoptr (GError) error = NULL;
  g_autoptr (GdkAppLaunchContext) context = NULL;
  /* The row's: closing without the slide (no animations, no compositor) destroys the row, and its URI with it. */
  g_autofree char *uri = g_strdup (row_uri);

  ln_winstart_hide (ws);
  if (ws->uri_hook != NULL && ws->uri_hook (uri, ws->uri_hook_data))
    return;
  context = gdk_display_get_app_launch_context (gtk_widget_get_display (ws->window));
  if (!g_app_info_launch_default_for_uri (uri, G_APP_LAUNCH_CONTEXT (context), &error))
    g_warning ("launcher: cannot open %s: %s", uri, error->message);
}

static void
launch (LnWinStart *ws, const LnApp *app)
{
  ln_winstart_hide (ws);
  if (ws->launch != NULL)
    ws->launch (app, ws->data);
}

/* ---- selection ---- */

static void
select_row (LnWinStart *ws, int index)
{
  if (ws->selected >= 0 && ws->selected < (int) ws->rows->len)
    set_class (ws->rows->pdata[ws->selected], "selected", FALSE);
  ws->selected = index >= 0 && index < (int) ws->rows->len ? index : -1;
  if (ws->selected < 0)
    return;
  set_class (ws->rows->pdata[ws->selected], "selected", TRUE);
  if (ws->scroll != NULL)
    {
      GtkAdjustment *adj = gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (ws->scroll));
      GtkWidget *row = ws->rows->pdata[ws->selected];
      /* The row's place in the content (the box in the viewport), as the adjustment counts: in the viewport it is
       * already moved by the scroll, and each scroll after the first fell short by as much. */
      GtkWidget *content = gtk_bin_get_child (GTK_BIN (ws->scroll));
      GtkAllocation a;
      int y = 0;

      if (GTK_IS_VIEWPORT (content) && gtk_bin_get_child (GTK_BIN (content)) != NULL)
        content = gtk_bin_get_child (GTK_BIN (content));
      gtk_widget_get_allocation (row, &a);
      if (gtk_widget_translate_coordinates (row, content, 0, 0, NULL, &y))
        {
          if (y < gtk_adjustment_get_value (adj))
            gtk_adjustment_set_value (adj, y);
          else if (y + a.height > gtk_adjustment_get_value (adj) + gtk_adjustment_get_page_size (adj))
            gtk_adjustment_set_value (adj, y + a.height - gtk_adjustment_get_page_size (adj));
        }
    }
}

static void
activate_row (LnWinStart *ws, GtkWidget *row)
{
  LnApp *app = g_object_get_data (G_OBJECT (row), "ln-app");
  const char *uri = g_object_get_data (G_OBJECT (row), "ln-uri");

  if (app != NULL)
    launch (ws, app);
  else if (uri != NULL)
    open_uri (ws, uri);
}

static void
on_row_clicked (GtkButton *button, gpointer user_data)
{
  activate_row (user_data, GTK_WIDGET (button));
}

/* ---- views ---- */

/* A view moves under an app's menu: the menu goes. */
static void
on_scrolled (GtkAdjustment *adjustment, gpointer user_data)
{
  LnWinStart *ws = user_data;

  if (ws->fly != NULL && ws->fly_anchor == NULL)
    close_flyout (ws);
}

/* A view's scrolled box around CONTENT, taking the rest of the menu. */
static void
scroll_new (LnWinStart *ws, GtkWidget *content)
{
  GtkWidget *scroll = styled (gtk_scrolled_window_new (NULL, NULL), "caramos-ws-scroll");

  gtk_scrolled_window_set_policy (GTK_SCROLLED_WINDOW (scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
  gtk_container_add (GTK_CONTAINER (scroll), content);
  g_signal_connect (gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (scroll)), "value-changed",
                    G_CALLBACK (on_scrolled), ws);
  gtk_box_pack_start (GTK_BOX (ws->body), scroll, TRUE, TRUE, 0);
  ln_zoom_watch (ws->zoom, scroll);
  ws->scroll = scroll;
}

static void
clear_body (LnWinStart *ws)
{
  close_flyout (ws);
  g_ptr_array_set_size (ws->rows, 0);
  g_ptr_array_set_size (ws->recs, 0);
  g_ptr_array_set_size (ws->titles, 0);
  g_ptr_array_set_size (ws->header_buttons, 0);
  g_ptr_array_set_size (ws->fit, 0);
  ws->selected = -1;
  ws->scroll = NULL;
  ws->grid = NULL;
  gtk_container_foreach (GTK_CONTAINER (ws->body), (GtkCallback) (void (*) (void)) gtk_widget_destroy, NULL);
}

static void
on_header_clicked (GtkButton *button, gpointer user_data)
{
  LnWinStart *ws = user_data;
  void (*go) (LnWinStart *) = g_object_get_data (G_OBJECT (button), "ln-go");

  go (ws);
}

/* A title and its button: "All >", "More >", or "< Back". */
static GtkWidget *
header_new (LnWinStart *ws, const char *title, const char *action, void (*go) (LnWinStart *), gboolean back)
{
  GtkWidget *row = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-ws-header");
  GtkWidget *button = flat_button ("caramos-ws-more");
  GtkWidget *box = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 7), "caramos-ws-more-box");
  GtkWidget *icon = styled (gtk_image_new_from_icon_name (back ? "go-previous-symbolic" : "go-next-symbolic",
                                                          GTK_ICON_SIZE_MENU), "caramos-ws-more-icon");
  GtkWidget *label = styled (gtk_label_new (action), "caramos-ws-more-label");
  GtkWidget *name = styled (gtk_label_new (title), "caramos-ws-title");

  gtk_image_set_pixel_size (GTK_IMAGE (icon), 12);
  gtk_label_set_xalign (GTK_LABEL (name), 0);
  gtk_widget_set_valign (name, GTK_ALIGN_CENTER);
  gtk_box_pack_start (GTK_BOX (row), name, TRUE, TRUE, 0);
  if (back)
    gtk_box_pack_start (GTK_BOX (box), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), label, FALSE, FALSE, 0);
  if (!back)
    gtk_box_pack_start (GTK_BOX (box), icon, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  gtk_widget_set_valign (button, GTK_ALIGN_CENTER);
  g_object_set_data (G_OBJECT (button), "ln-go", (gpointer) go);
  g_signal_connect (button, "clicked", G_CALLBACK (on_header_clicked), ws);
  gtk_box_pack_end (GTK_BOX (row), button, FALSE, FALSE, 0);
  g_ptr_array_add (ws->header_buttons, button);
  return row;
}

/* A pinned app: its icon above its name on one or two lines (fit_labels breaks it once styled). */
static GtkWidget *
tile_new (LnWinStart *ws, LnApp *app)
{
  GtkWidget *button = flat_button ("caramos-ws-tile");
  GtkWidget *box = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ws-tile-box");
  GtkWidget *image = icon_new (app->icon, ws->pin_icon);
  GtkWidget *first = styled (gtk_label_new (app->name), "caramos-ws-tile-label");
  GtkWidget *second = styled (styled (gtk_label_new (""), "caramos-ws-tile-label"), "caramos-ws-tile-label2");

  gtk_widget_set_size_request (button, ws->cell_w, ws->cell_h);
  gtk_widget_set_valign (box, GTK_ALIGN_START);
  gtk_widget_set_halign (image, GTK_ALIGN_CENTER);
  styled (image, "caramos-ws-tile-icon");
  for (GtkWidget **l = (GtkWidget *[]) { first, second, NULL }; *l != NULL; l++)
    {
      gtk_label_set_ellipsize (GTK_LABEL (*l), PANGO_ELLIPSIZE_END);
      gtk_label_set_max_width_chars (GTK_LABEL (*l), 1);
      gtk_label_set_justify (GTK_LABEL (*l), GTK_JUSTIFY_CENTER);
      gtk_widget_set_halign (*l, GTK_ALIGN_CENTER);
      gtk_widget_set_size_request (*l, ws->cell_w - 10, -1);
    }
  gtk_widget_set_no_show_all (second, TRUE);
  gtk_box_pack_start (GTK_BOX (box), image, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), first, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), second, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  atk_object_set_name (gtk_widget_get_accessible (button), app->name);
  g_object_set_data (G_OBJECT (button), "ln-app", app);
  g_object_set_data (G_OBJECT (button), "ln-icon", image);
  g_object_set_data (G_OBJECT (button), "ln-first", first);
  g_object_set_data (G_OBJECT (button), "ln-second", second);
  g_signal_connect (button, "clicked", G_CALLBACK (on_row_clicked), ws);
  g_signal_connect (button, "button-press-event", G_CALLBACK (on_app_press), ws);
  g_ptr_array_add (ws->rows, button);
  g_ptr_array_add (ws->fit, button);
  return button;
}

static int
label_width (const char *text, gpointer data)
{
  g_autoptr (PangoLayout) layout = gtk_widget_create_pango_layout (data, text);
  int w = 0;

  pango_layout_get_pixel_size (layout, &w, NULL);
  return w;
}

/* Windows 11 lets a pinned name take two lines: measured with the label's own font, once it is in the window. */
static void
fit_labels (LnWinStart *ws)
{
  for (guint i = 0; i < ws->fit->len; i++)
    {
      GtkWidget *tile = ws->fit->pdata[i];
      LnApp *app = g_object_get_data (G_OBJECT (tile), "ln-app");
      GtkWidget *first = g_object_get_data (G_OBJECT (tile), "ln-first");
      GtkWidget *second = g_object_get_data (G_OBJECT (tile), "ln-second");
      g_autofree char *a = NULL, *b = NULL;

      ln_winstart_break (app->name, ws->cell_w - 10, label_width, first, &a, &b);
      gtk_label_set_text (GTK_LABEL (first), a);
      gtk_label_set_text (GTK_LABEL (second), b);
      gtk_widget_set_visible (second, b[0] != '\0');
    }
  g_ptr_array_set_size (ws->fit, 0);
}

static GtkWidget *
file_icon (GtkRecentInfo *info, int size)
{
  g_autoptr (GIcon) gicon = gtk_recent_info_get_gicon (info);

  return gicon_new (gicon, "text-x-generic", size);
}

/* A recommendation at home: the file's icon, its name and when it was opened. */
static GtkWidget *
rec_new (LnWinStart *ws, GtkRecentInfo *info, int width)
{
  GtkWidget *button = flat_button ("caramos-ws-rec");
  GtkWidget *box = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 14), "caramos-ws-rec-box");
  GtkWidget *text = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  GtkWidget *image = file_icon (info, 32);
  g_autofree char *ago = ln_winstart_ago (gtk_recent_info_get_modified (info), g_get_real_time () / G_USEC_PER_SEC);

  gtk_widget_set_size_request (button, width, -1);
  gtk_widget_set_valign (image, GTK_ALIGN_CENTER);
  gtk_widget_set_valign (text, GTK_ALIGN_CENTER);
  gtk_box_pack_start (GTK_BOX (text), label_new (gtk_recent_info_get_display_name (info), "caramos-ws-rec-name"),
                      FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (text), label_new (ago, "caramos-ws-rec-time"), FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), image, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), text, TRUE, TRUE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  g_object_set_data_full (G_OBJECT (button), "ln-uri", g_strdup (gtk_recent_info_get_uri (info)), g_free);
  g_signal_connect (button, "clicked", G_CALLBACK (on_row_clicked), ws);
  g_ptr_array_add (ws->recs, button);
  return button;
}

static GtkWidget *
empty_new (const char *text)
{
  GtkWidget *label = label_new (text, "caramos-ws-empty");

  gtk_widget_set_halign (label, GTK_ALIGN_START);
  return label;
}

/* The icons' sizes now, and the columns of pinned apps that fit with them. */
static void
measure (LnWinStart *ws)
{
  int level = ln_zoom_level (ws->zoom), width = LN_WS_COLUMNS * LN_WS_CELL_W;

  ws->pin_icon = ln_zoom_size (PIN, level, &ln_zoom_grid);
  ws->row_icon = ln_zoom_size (ROW, level, &ln_zoom_list);
  ws->columns = ln_zoom_cells (width, LN_WS_COLUMNS, PIN, ws->pin_icon, 44, 88);
  ws->cell_w = width / ws->columns;
  ws->cell_h = LN_WS_CELL_H + ws->pin_icon - PIN;
}

static void go_all (LnWinStart *ws);
static void go_more (LnWinStart *ws);

static void
go_home (LnWinStart *ws)
{
  int rows = ws->settings.pin_rows, recs = ws->settings.recommended;
  g_auto (GStrv) ids = NULL;
  GtkWidget *grid, *home;

  ws->view = VIEW_HOME;
  clear_body (ws);
  measure (ws);
  /* In a scrolled box, the menu's height (place): on a short screen (1024 x 600) 3 rows of pins and 3 of files are
   * taller than the menu, which then went past the screen's edge. */
  home = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  scroll_new (ws, home);
  gtk_box_pack_start (GTK_BOX (home), header_new (ws, _("Pinned"), _("All"), go_all, FALSE), FALSE, FALSE, 0);
  ids = ln_winstart_pins (ws->model, ws->settings.pins, LN_WS_COLUMNS * rows);
  grid = styled (gtk_grid_new (), "caramos-ws-grid");
  for (guint i = 0; ids[i] != NULL; i++)
    gtk_grid_attach (GTK_GRID (grid), tile_new (ws, ln_model_lookup (ws->model, ids[i])), i % ws->columns,
                     i / ws->columns, 1, 1);
  ws->grid = grid;
  gtk_box_pack_start (GTK_BOX (home), grid, FALSE, FALSE, 0);
  if (recs > 0)
    {
      GList *recent = recent_files (recs);

      gtk_box_pack_start (GTK_BOX (home), header_new (ws, _("Recommended"), _("More"), go_more, FALSE), FALSE, FALSE,
                          0);
      if (recent != NULL)
        {
          GtkWidget *box = styled (gtk_grid_new (), "caramos-ws-recs");
          int i = 0;

          for (GList *l = recent; l != NULL; l = l->next, i++)
            gtk_grid_attach (GTK_GRID (box), rec_new (ws, l->data, (LN_WS_WIDTH - 2 * LN_WS_PAD) / 2), i % 2, i / 2, 1,
                             1);
          gtk_box_pack_start (GTK_BOX (home), box, FALSE, FALSE, 0);
        }
      else
        gtk_box_pack_start (GTK_BOX (home), empty_new (_("Files you open will show up here.")), FALSE, FALSE, 0);
      g_list_free_full (recent, (GDestroyNotify) gtk_recent_info_unref);
    }
  gtk_widget_show_all (ws->body);
  fit_labels (ws);
}

static GtkWidget *
list_new (LnWinStart *ws)
{
  GtkWidget *box = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ws-list");

  scroll_new (ws, box);
  return box;
}

static void
group_title (LnWinStart *ws, GtkWidget *list, const char *text)
{
  GtkWidget *title = label_new (text, "caramos-ws-group");

  gtk_widget_set_halign (title, GTK_ALIGN_START);
  gtk_box_pack_start (GTK_BOX (list), title, FALSE, FALSE, 0);
  g_ptr_array_add (ws->titles, title);
}

/* A line of a list: an icon, a name, and maybe when (a file). */
static GtkWidget *
row_new (LnWinStart *ws, GtkWidget *list, GtkWidget *icon, const char *text, const char *sub)
{
  GtkWidget *button = flat_button ("caramos-ws-row");
  GtkWidget *box = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 14), "caramos-ws-row-box");

  gtk_widget_set_valign (icon, GTK_ALIGN_CENTER);
  gtk_box_pack_start (GTK_BOX (box), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), label_new (text, "caramos-ws-row-label"), TRUE, TRUE, 0);
  if (sub != NULL)
    gtk_box_pack_end (GTK_BOX (box), styled (gtk_label_new (sub), "caramos-ws-row-sub"), FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  g_object_set_data (G_OBJECT (button), "ln-icon", icon);
  g_signal_connect (button, "clicked", G_CALLBACK (on_row_clicked), ws);
  gtk_box_pack_start (GTK_BOX (list), button, FALSE, FALSE, 0);
  g_ptr_array_add (ws->rows, button);
  return button;
}

static void
app_row (LnWinStart *ws, GtkWidget *list, LnApp *app)
{
  GtkWidget *row = row_new (ws, list, icon_new (app->icon, ws->row_icon), app->name, NULL);

  g_object_set_data (G_OBJECT (row), "ln-app", app);
  g_signal_connect (row, "button-press-event", G_CALLBACK (on_app_press), ws);
}

static void
file_row (LnWinStart *ws, GtkWidget *list, GtkRecentInfo *info)
{
  g_autofree char *ago = ln_winstart_ago (gtk_recent_info_get_modified (info), g_get_real_time () / G_USEC_PER_SEC);
  GtkWidget *row = row_new (ws, list, file_icon (info, ws->row_icon), gtk_recent_info_get_display_name (info), ago);

  g_object_set_data_full (G_OBJECT (row), "ln-uri", g_strdup (gtk_recent_info_get_uri (info)), g_free);
}

/* A file found, or a recent file that matches, in the search: its type's icon, its name, when it changed. */
static void
found_row (LnWinStart *ws, GtkWidget *list, LnFile *file)
{
  g_autoptr (GIcon) gicon = ln_file_icon (file);
  g_autofree char *ago = ln_winstart_ago (file->modified, g_get_real_time () / G_USEC_PER_SEC);
  GtkWidget *row = row_new (ws, list, gicon_new (gicon, "text-x-generic", ws->row_icon), file->name, ago);

  g_object_set_data_full (G_OBJECT (row), "ln-uri", g_strdup (file->uri), g_free);
}

/* "All": every app in the menu's groups, CaramOS's first, under their names. */
static void
go_all (LnWinStart *ws)
{
  GtkWidget *list;

  ws->view = VIEW_ALL;
  clear_body (ws);
  gtk_box_pack_start (GTK_BOX (ws->body), header_new (ws, _("All"), _("Back"), go_home, TRUE), FALSE, FALSE, 0);
  list = list_new (ws);
  for (guint i = 0; ws->model != NULL && i < ws->model->folders->len; i++)
    {
      LnFolder *folder = ws->model->folders->pdata[i];

      group_title (ws, list, folder->name);
      for (guint j = 0; j < folder->apps->len; j++)
        app_row (ws, list, folder->apps->pdata[j]);
    }
  gtk_widget_show_all (ws->body);
}

/* "More": the recent files, more of them. */
static void
go_more (LnWinStart *ws)
{
  GList *recent = recent_files (LN_WS_MORE);
  GtkWidget *list;

  ws->view = VIEW_MORE;
  clear_body (ws);
  gtk_box_pack_start (GTK_BOX (ws->body), header_new (ws, _("Recommended"), _("Back"), go_home, TRUE), FALSE, FALSE, 0);
  list = list_new (ws);
  if (recent == NULL)
    gtk_box_pack_start (GTK_BOX (list), empty_new (_("Files you open will show up here.")), FALSE, FALSE, 0);
  for (GList *l = recent; l != NULL; l = l->next)
    file_row (ws, list, l->data);
  g_list_free_full (recent, (GDestroyNotify) gtk_recent_info_unref);
  gtk_widget_show_all (ws->body);
}

/* The recent files as LnFile, read once an opening (each one's exists() reads the disk). */
static GPtrArray *
recent_items (LnWinStart *ws)
{
  if (ws->recent == NULL)
    {
      GList *recent = recent_files (60);

      ws->recent = g_ptr_array_new_with_free_func ((GDestroyNotify) ln_file_unref);
      for (GList *l = recent; l != NULL; l = l->next)
        g_ptr_array_add (ws->recent,
                         ln_file_new (gtk_recent_info_get_uri (l->data), gtk_recent_info_get_display_name (l->data),
                                      gtk_recent_info_get_mime_type (l->data), gtk_recent_info_get_modified (l->data)));
      g_list_free_full (recent, (GDestroyNotify) gtk_recent_info_unref);
    }
  return ws->recent;
}

static void
app_group (LnWinStart *ws, GtkWidget *list, const char *title, GPtrArray *apps)
{
  if (apps->len > 0)
    group_title (ws, list, title);
  for (guint i = 0; i < apps->len; i++)
    app_row (ws, list, apps->pdata[i]);
}

/* Typing: apps as the launcher finds them, then up to three to get from the App Center, settings, files: the recent
 * ones that match at once, then those of the home folder (ln-files.h) once typing pauses. The settings go above the apps
 * when a name there fits better ("Trợ năng" itself, not an app with these words among its keywords): Enter opens the
 * first row. SELECT: the row chosen. */
static void
go_search (LnWinStart *ws, const char *query, int select)
{
  g_autoptr (GPtrArray) found = ln_model_search (ws->model, query);
  g_autoptr (GPtrArray) suggested = NULL;
  g_auto (GStrv) words = ln_files_words (query);
  g_autoptr (GPtrArray) matching = g_ptr_array_new ();
  g_autoptr (GPtrArray) files = NULL;
  GPtrArray *recent = recent_items (ws);
  gboolean strong = FALSE, settings_first;
  GPtrArray *apps = g_ptr_array_new (), *settings = g_ptr_array_new ();
  GtkWidget *list;

  ws->view = VIEW_SEARCH;
  g_free (ws->searched);
  ws->searched = g_strdup (query);
  clear_body (ws);
  suggested = ln_appcenter_suggest (ws->model, query, &strong);
  if (strong)
    ln_appcenter_drop_weak (found, query);
  for (guint i = 0; i < found->len; i++)
    {
      LnApp *app = found->pdata[i];

      if (app->settings && settings->len < LN_WS_SEARCH_OTHER)
        g_ptr_array_add (settings, app);
      else if (!app->settings && apps->len < LN_WS_SEARCH_APPS)
        g_ptr_array_add (apps, app);
    }
  for (guint i = 0; i < recent->len; i++)
    if (ln_files_matches ((const char *const *) words, ((LnFile *) recent->pdata[i])->folded))
      g_ptr_array_add (matching, recent->pdata[i]);
  ln_files_search (ws->files, query);
  files = ln_files_merge (matching, ln_files_get_found (ws->files), LN_WS_SEARCH_OTHER);

  list = list_new (ws);
  if (apps->len == 0 && suggested->len == 0 && settings->len == 0 && files->len == 0)
    gtk_box_pack_start (GTK_BOX (list), empty_new (_("No results.")), FALSE, FALSE, 0);
  settings_first = settings->len > 0 && found->pdata[0] == settings->pdata[0]
                   && ln_model_name_match (settings->pdata[0], query) > 0;
  if (settings_first)
    app_group (ws, list, _("Settings"), settings);
  app_group (ws, list, _("Apps"), apps);
  app_group (ws, list, _("Get it from the App Center"), suggested);
  if (!settings_first)
    app_group (ws, list, _("Settings"), settings);
  if (files->len > 0)
    group_title (ws, list, _("Files"));
  for (guint i = 0; i < files->len; i++)
    found_row (ws, list, files->pdata[i]);
  g_ptr_array_unref (apps);
  g_ptr_array_unref (settings);
  gtk_widget_show_all (ws->body);
  select_row (ws, MIN (select, (int) ws->rows->len - 1));
}

/* ---- search, with Vietnamese typing ---- */

static void
update_hint (LnWinStart *ws)
{
  gtk_widget_set_visible (ws->hint, gtk_entry_get_text (GTK_ENTRY (ws->entry))[0] == '\0'
                                      && (ws->preedit == NULL || ws->preedit[0] == '\0'));
}

static char *
query_now (LnWinStart *ws)
{
  g_autofree char *text = g_strconcat (gtk_entry_get_text (GTK_ENTRY (ws->entry)),
                                       ws->preedit != NULL ? ws->preedit : "", NULL);

  return g_strstrip (g_strdup (text));
}

void
ln_winstart_flush_search (LnWinStart *ws)
{
  g_autofree char *query = query_now (ws);

  g_clear_handle_id (&ws->search_id, g_source_remove);
  /* Lotus gives the word it held (preedit) to the box: the same search. Drawn again, its list would lose the row the
   * first arrow key chose, and the menu that the Menu key opened. */
  if (ws->open && ws->view == VIEW_SEARCH && g_strcmp0 (query, ws->searched) == 0)
    return;
  ws->picked = FALSE;
  if (!ws->open)
    return;
  close_flyout (ws);
  if (query[0] != '\0')
    go_search (ws, query, 0);
  else
    {
      ln_files_stop (ws->files);
      if (ws->view == VIEW_SEARCH)
        go_home (ws);
    }
}

static gboolean
search_idle (gpointer data)
{
  LnWinStart *ws = data;

  ws->search_id = 0;
  ln_winstart_flush_search (ws);
  return G_SOURCE_REMOVE;
}

static void
queue_search (LnWinStart *ws)
{
  update_hint (ws);
  if (ws->search_id == 0)
    ws->search_id = g_idle_add (search_idle, ws);
}

static void
on_changed (GtkEditable *editable, gpointer user_data)
{
  queue_search (user_data);
}

/* Lotus holds the word being typed as preedit: drawn in the box but not its text until a space or Enter. */
static void
on_preedit (GtkEntry *entry, const char *preedit, gpointer user_data)
{
  LnWinStart *ws = user_data;

  if (g_strcmp0 (preedit, ws->preedit) == 0)
    return;
  g_free (ws->preedit);
  ws->preedit = g_strdup (preedit);
  queue_search (ws);
}

static gboolean
has_query (LnWinStart *ws)
{
  return gtk_entry_get_text (GTK_ENTRY (ws->entry))[0] != '\0' || (ws->preedit != NULL && ws->preedit[0] != '\0');
}

static void
clear_search (LnWinStart *ws)
{
  gtk_entry_reset_im_context (GTK_ENTRY (ws->entry));
  g_clear_pointer (&ws->preedit, g_free);
  g_signal_handlers_block_by_func (ws->entry, on_changed, ws);
  gtk_entry_set_text (GTK_ENTRY (ws->entry), "");
  g_signal_handlers_unblock_by_func (ws->entry, on_changed, ws);
  update_hint (ws);
  g_clear_handle_id (&ws->search_id, g_source_remove);
  ln_files_stop (ws->files);
  if (ws->view == VIEW_SEARCH)
    go_home (ws);
}

/* Files found for the search shown: its "Tệp" group drawn again, the chosen row kept (files come last). A file chosen
 * with the keys stays chosen where the newer list puts it (the files are sorted again as the walk goes), else the same
 * place: the first row chosen by the search itself stays the first, the best match. */
static void
on_files_found (GPtrArray *items, gboolean done, gpointer data)
{
  LnWinStart *ws = data;
  g_autofree char *query = NULL;
  g_autofree char *chosen = NULL;

  if (!ws->open || ws->view != VIEW_SEARCH)
    return;
  query = query_now (ws);
  if (!ln_files_is_for (ws->files, query))
    return;
  if (ws->picked && ws->selected >= 0 && ws->selected < (int) ws->rows->len)
    chosen = g_strdup (g_object_get_data (G_OBJECT (ws->rows->pdata[ws->selected]), "ln-uri"));
  go_search (ws, query, MAX (ws->selected, 0));
  for (guint i = 0; chosen != NULL && i < ws->rows->len; i++)
    if (g_strcmp0 (g_object_get_data (G_OBJECT (ws->rows->pdata[i]), "ln-uri"), chosen) == 0)
      {
        select_row (ws, (int) i);
        break;
      }
}

/* ---- the account, power and app menus ---- */

typedef struct
{
  const char *icon; /* a theme icon, an absolute path, or NULL */
  const char *text;
  const char *const *argv;
} FlyItem;

static void
close_flyout (LnWinStart *ws)
{
  if (ws->fly != NULL)
    {
      gtk_widget_destroy (ws->fly);
      gtk_widget_queue_draw (ws->card); /* GTK draws only the menu's own place again: its shadow stayed on the card */
    }
  ws->fly = NULL;
  ws->fly_anchor = NULL;
  ws->fly_chosen = -1;
  g_ptr_array_set_size (ws->fly_items, 0);
  ln_files_hold (ws->files, FALSE);
}

static void
on_fly_clicked (GtkButton *button, gpointer user_data)
{
  LnWinStart *ws = user_data;
  const char *const *argv = g_object_get_data (G_OBJECT (button), "ln-argv");

  run (ws, argv);
}

static GtkWidget *
fly_new (void)
{
  return styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ws-flyout");
}

/* An entry at the end of FLY: ICON (a theme icon, an absolute path, or NULL) and TEXT. */
static GtkWidget *
fly_add (LnWinStart *ws, GtkWidget *fly, const char *icon, const char *text, GCallback clicked)
{
  GtkWidget *button = flat_button ("caramos-ws-flyout-item");
  GtkWidget *row = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 12), "caramos-ws-flyout-row");

  if (icon != NULL)
    {
      GtkWidget *image;

      if (g_path_is_absolute (icon))
        {
          g_autoptr (GFile) file = g_file_new_for_path (icon);
          g_autoptr (GIcon) gicon = g_file_icon_new (file);

          image = gicon_new (gicon, NULL, 16);
        }
      else
        image = gtk_image_new_from_icon_name (icon, GTK_ICON_SIZE_MENU);
      gtk_image_set_pixel_size (GTK_IMAGE (image), 16);
      gtk_box_pack_start (GTK_BOX (row), image, FALSE, FALSE, 0);
    }
  gtk_box_pack_start (GTK_BOX (row), gtk_label_new (text), FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), row);
  g_signal_connect (button, "clicked", clicked, ws);
  gtk_box_pack_start (GTK_BOX (fly), button, FALSE, FALSE, 0);
  g_ptr_array_add (ws->fly_items, button);
  return button;
}

/* Opens ITEMS above ANCHOR, from its left edge or to its right one (ALIGN_RIGHT), 6 px over it, as winstart.js. Both
 * menus end the session at one click: a line over the entries says so when a program has something unsaved. */
static void
flyout (LnWinStart *ws, GtkWidget *anchor, const FlyItem *items, gboolean align_right)
{
  GtkWidget *fly = fly_new ();
  GtkWidget *unsaved = styled (gtk_label_new (_("An app is busy or has unsaved work. What is not saved will be lost.")),
                               "caramos-ws-flyout-note");
  GtkAllocation card, a;
  int x = 0, y = 0;

  close_flyout (ws);
  gtk_label_set_xalign (GTK_LABEL (unsaved), 0);
  gtk_label_set_line_wrap (GTK_LABEL (unsaved), TRUE);
  gtk_label_set_max_width_chars (GTK_LABEL (unsaved), 28);
  caramos_unsaved_work_watch (unsaved);
  gtk_box_pack_start (GTK_BOX (fly), unsaved, FALSE, FALSE, 0);
  for (const FlyItem *it = items; it->text != NULL; it++)
    g_object_set_data (G_OBJECT (fly_add (ws, fly, it->icon, it->text, G_CALLBACK (on_fly_clicked))), "ln-argv",
                       (gpointer) it->argv);
  gtk_widget_get_allocation (ws->card, &card);
  gtk_widget_get_allocation (anchor, &a);
  gtk_widget_translate_coordinates (anchor, ws->card, 0, 0, &x, &y);
  gtk_widget_set_valign (fly, GTK_ALIGN_END);
  gtk_widget_set_margin_bottom (fly, MAX (card.height - y + 6, 0));
  if (align_right)
    {
      gtk_widget_set_halign (fly, GTK_ALIGN_END);
      gtk_widget_set_margin_end (fly, MAX (card.width - (x + a.width), 0));
    }
  else
    {
      gtk_widget_set_halign (fly, GTK_ALIGN_START);
      gtk_widget_set_margin_start (fly, MAX (x, 0));
    }
  gtk_overlay_add_overlay (GTK_OVERLAY (ws->overlay), fly);
  gtk_widget_show_all (fly);
  ws->fly = fly;
  ws->fly_anchor = anchor;
}

/* The Start stays open, for the next app; it closes to tell that the icon could not be written (as appmenu.js). */
static void
on_fly_desktop (GtkButton *button, gpointer user_data)
{
  g_autofree char *path = g_strdup (g_object_get_data (G_OBJECT (button), "ln-path"));
  g_autoptr (GError) error = NULL;

  close_flyout (user_data);
  if (!ln_desktop_add (path, &error))
    {
      const char *argv[] = { LN_DESKTOP_FAILED, ln_desktop_failed_reason (error), NULL };

      g_message ("launcher: %s", error->message);
      run (user_data, argv);
    }
}

static void
on_fly_remove (GtkButton *button, gpointer user_data)
{
  g_autofree char *path = g_strdup (g_object_get_data (G_OBJECT (button), "ln-path"));
  const char *argv[] = { LN_REMOVE_APPLICATION, path, NULL };

  run (user_data, argv);
}

/* A right click on TILE's app at X, Y of it: "Add to the desktop" unless its icon is there, and "Uninstall" (as
 * appmenu.js); nothing for an app still in the App Center. The menu's corner is at the click, moved in to stay whole:
 * without a compositor nothing is drawn beside the Start. */
static void
open_app_menu (LnWinStart *ws, GtkWidget *tile, int x, int y)
{
  LnApp *app = g_object_get_data (G_OBJECT (tile), "ln-app");
  g_autofree char *icon = NULL, *remove = g_find_program_in_path (LN_REMOVE_APPLICATION);
  GtkWidget *fly, *item;
  int width, height, right, bottom;

  close_flyout (ws);
  if (app == NULL || app->path == NULL || ln_model_lookup (ws->model, app->id) == NULL)
    return;
  icon = ln_desktop_icon (app->path);
  if (icon == NULL && remove == NULL)
    return;
  ln_entry_take_word (GTK_ENTRY (ws->entry), &ws->preedit);
  fly = fly_new ();
  if (icon != NULL)
    {
      item = fly_add (ws, fly, NULL, _("Add to the desktop"), G_CALLBACK (on_fly_desktop));
      g_object_set_data_full (G_OBJECT (item), "ln-path", g_strdup (app->path), g_free);
    }
  if (remove != NULL)
    {
      item = fly_add (ws, fly, NULL, _("Uninstall"), G_CALLBACK (on_fly_remove));
      g_object_set_data_full (G_OBJECT (item), "ln-path", g_strdup (app->path), g_free);
    }
  gtk_widget_set_halign (fly, GTK_ALIGN_START);
  gtk_widget_set_valign (fly, GTK_ALIGN_START);
  gtk_overlay_add_overlay (GTK_OVERLAY (ws->overlay), fly);
  gtk_widget_show_all (fly);
  gtk_widget_get_preferred_width (fly, NULL, &width);
  gtk_widget_get_preferred_height (fly, NULL, &height);
  gtk_widget_translate_coordinates (tile, ws->card, x, y, &x, &y);
  right = gtk_widget_get_allocated_width (ws->card) - MENU_EDGE - width;
  bottom = gtk_widget_get_allocated_height (ws->card) - MENU_EDGE - height;
  gtk_widget_set_margin_start (fly, MAX (MENU_EDGE, MIN (x, right)));
  gtk_widget_set_margin_top (fly, MAX (MENU_EDGE, MIN (y, bottom)));
  ws->fly = fly;
  ln_files_hold (ws->files, TRUE);
}

static gboolean
on_app_press (GtkWidget *tile, GdkEventButton *event, gpointer user_data)
{
  if (event->type != GDK_BUTTON_PRESS || event->button != GDK_BUTTON_SECONDARY)
    return FALSE;
  open_app_menu (user_data, tile, (int) event->x, (int) event->y);
  return TRUE;
}

/* An app's menu is open: a press anywhere else only closes it, before the tile or the button under it gets the press
 * (as winstart.js). */
static void
on_press_first (GtkGestureMultiPress *gesture, int n_press, double x, double y, gpointer user_data)
{
  LnWinStart *ws = user_data;
  g_autoptr (GdkEvent) event = gtk_get_current_event ();
  GtkWidget *on = event != NULL ? gtk_get_event_widget (event) : NULL;

  if (ws->fly == NULL || ws->fly_anchor != NULL
      || (on != NULL && (on == ws->fly || gtk_widget_is_ancestor (on, ws->fly))))
    return;
  gtk_gesture_set_state (GTK_GESTURE (gesture), GTK_EVENT_SEQUENCE_CLAIMED);
  close_flyout (ws);
}

const char *
ln_sleep_icon (void)
{
  static char *path;

  /* The theme has no moon for "Ngủ": CaramOS Looks ships one with its other files, as for Cinnamon. */
  if (path == NULL)
    path = g_build_filename (g_get_home_dir (), ".local", "share", "caramos", "look", "ws-sleep-symbolic.svg", NULL);
  return g_file_test (path, G_FILE_TEST_EXISTS) ? path : "weather-clear-night-symbolic";
}

static void
on_user_clicked (GtkButton *button, gpointer user_data)
{
  static const char *const account[] = { "mugshot", NULL };
  static const char *const lock[] = { "xflock4", NULL };
  static const char *const sign_out[] = { "xfce4-session-logout", "--logout", NULL };
  LnWinStart *ws = user_data;
  FlyItem items[] = {
    { NULL, _("Change account settings"), account },
    { NULL, _("Lock the screen"), lock },
    { NULL, _("Sign out"), sign_out },
    { NULL, NULL, NULL },
  };

  if (ws->fly_anchor == GTK_WIDGET (button))
    close_flyout (ws);
  else
    flyout (ws, GTK_WIDGET (button), items, FALSE);
}

/* Windows 11's power menu: restart and shut down act at once, as there (and as on Cinnamon). */
static void
on_power_clicked (GtkButton *button, gpointer user_data)
{
  static const char *const suspend[] = { "xfce4-session-logout", "--suspend", NULL };
  static const char *const halt[] = { "xfce4-session-logout", "--halt", NULL };
  static const char *const reboot[] = { "xfce4-session-logout", "--reboot", NULL };
  LnWinStart *ws = user_data;
  FlyItem items[] = {
    { ln_sleep_icon (), _("Sleep"), suspend },
    { "system-shutdown-symbolic", _("Shut down"), halt },
    { "system-reboot-symbolic", _("Restart"), reboot },
    { NULL, NULL, NULL },
  };

  if (ws->fly_anchor == GTK_WIDGET (button))
    close_flyout (ws);
  else
    flyout (ws, GTK_WIDGET (button), items, TRUE);
}

/* A round avatar as on Windows 11: the user's picture, or a person on a soft grey disc (the colour of the avatar's
 * text and its background in the style sheet). */
static gboolean
on_avatar_draw (GtkWidget *widget, cairo_t *cr, gpointer user_data)
{
  GtkStyleContext *context = gtk_widget_get_style_context (widget);
  int w = gtk_widget_get_allocated_width (widget), h = gtk_widget_get_allocated_height (widget);
  double r = MIN (w, h) / 2.0;
  g_autofree char *face = g_build_filename (g_get_home_dir (), ".face", NULL);
  g_autoptr (GdkPixbuf) photo = NULL;
  GdkRGBA person, *disc = NULL;

  if (g_file_test (face, G_FILE_TEST_EXISTS))
    photo = gdk_pixbuf_new_from_file_at_scale (face, w, h, FALSE, NULL);
  cairo_arc (cr, w / 2.0, h / 2.0, r, 0, 2 * G_PI);
  cairo_clip (cr);
  if (photo != NULL)
    {
      gdk_cairo_set_source_pixbuf (cr, photo, 0, 0);
      cairo_paint (cr);
      return TRUE;
    }
  gtk_style_context_get_color (context, gtk_style_context_get_state (context), &person);
  gtk_style_context_get (context, gtk_style_context_get_state (context), "background-color", &disc, NULL);
  if (disc != NULL)
    {
      gdk_cairo_set_source_rgba (cr, disc);
      cairo_paint (cr);
      gdk_rgba_free (disc);
    }
  gdk_cairo_set_source_rgba (cr, &person);
  cairo_arc (cr, w / 2.0, h * 0.39, r * 0.36, 0, 2 * G_PI);
  cairo_fill (cr);
  cairo_save (cr);
  cairo_translate (cr, w / 2.0, h * 1.02);
  cairo_scale (cr, r * 0.70, r * 0.52);
  cairo_arc (cr, 0, 0, 1, 0, 2 * G_PI);
  cairo_restore (cr);
  cairo_fill (cr);
  return TRUE;
}

static GtkWidget *
footer_new (LnWinStart *ws)
{
  GtkWidget *foot = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-ws-foot");
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 12); /* a drawing area has no CSS margin */
  GtkWidget *avatar = styled (gtk_drawing_area_new (), "caramos-ws-avatar");
  const char *real = g_get_real_name ();
  GtkWidget *name = label_new (real != NULL && real[0] != '\0' && g_strcmp0 (real, "Unknown") != 0 ? real
                                                                                                  : g_get_user_name (),
                               "caramos-ws-name");
  GtkWidget *icon = gtk_image_new_from_icon_name ("system-shutdown-symbolic", GTK_ICON_SIZE_MENU);

  gtk_widget_set_size_request (avatar, 28, 28);
  gtk_widget_set_valign (avatar, GTK_ALIGN_CENTER);
  gtk_widget_set_valign (name, GTK_ALIGN_CENTER);
  g_signal_connect (avatar, "draw", G_CALLBACK (on_avatar_draw), ws);
  gtk_box_pack_start (GTK_BOX (box), avatar, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), name, FALSE, FALSE, 0);
  ws->user = flat_button ("caramos-ws-user");
  gtk_container_add (GTK_CONTAINER (ws->user), box);
  gtk_widget_set_valign (ws->user, GTK_ALIGN_CENTER);
  g_signal_connect (ws->user, "clicked", G_CALLBACK (on_user_clicked), ws);
  gtk_box_pack_start (GTK_BOX (foot), ws->user, FALSE, FALSE, 0);

  gtk_image_set_pixel_size (GTK_IMAGE (icon), 16);
  ws->power = flat_button ("caramos-ws-power");
  gtk_container_add (GTK_CONTAINER (ws->power), icon);
  gtk_widget_set_valign (ws->power, GTK_ALIGN_CENTER);
  atk_object_set_name (gtk_widget_get_accessible (ws->power), _("Power"));
  g_signal_connect (ws->power, "clicked", G_CALLBACK (on_power_clicked), ws);
  gtk_box_pack_end (GTK_BOX (foot), ws->power, FALSE, FALSE, 0);
  return foot;
}

/* ---- keys ---- */

gboolean
ln_winstart_key (LnWinStart *ws, guint keyval, GdkModifierType state)
{
  guint mods = state & gtk_accelerator_get_default_mod_mask ();
  int n, move = 0;

  /* An open menu takes the keys (as the launcher's small menu): Up, Down and Enter choose in it, another key closes it. */
  if (ws->fly != NULL)
    switch (ln_menu_key (ws->fly_items, &ws->fly_chosen, keyval))
      {
      case LN_MENU_KEY_DONE:
        return TRUE;
      case LN_MENU_KEY_CLOSE:
        close_flyout (ws);
        return TRUE;
      case LN_MENU_KEY_NONE:
        if (keyval != GDK_KEY_Escape)
          return FALSE;
        break;
      }
  if (ws->search_id != 0 && ln_files_key_chooses (keyval))
    ln_winstart_flush_search (ws);
  n = (int) ws->rows->len;
  switch (keyval)
    {
    case GDK_KEY_Menu:
      if (ws->selected >= 0 && ws->selected < n)
        {
          GtkWidget *row = ws->rows->pdata[ws->selected];

          open_app_menu (ws, row, gtk_widget_get_allocated_width (row) / 2, gtk_widget_get_allocated_height (row) / 2);
        }
      return TRUE;
    case GDK_KEY_Escape:
      if (ws->fly != NULL)
        close_flyout (ws);
      else if (has_query (ws))
        clear_search (ws);
      else if (ws->view != VIEW_HOME)
        go_home (ws);
      else
        ln_winstart_hide (ws);
      return TRUE;
    case GDK_KEY_F1:
      /* Super alone sends Alt+F1 (caramos-super-key): the session does not see it while the keyboard is held. */
      if (mods == GDK_MOD1_MASK)
        {
          ln_winstart_hide (ws);
          return TRUE;
        }
      return FALSE;
    case GDK_KEY_Super_L:
    case GDK_KEY_Super_R:
      return TRUE;
    case GDK_KEY_Right:
    case GDK_KEY_KP_Right:
      if (ws->view != VIEW_HOME)
        return FALSE;
      move = 1;
      break;
    case GDK_KEY_Left:
    case GDK_KEY_KP_Left:
      if (ws->view != VIEW_HOME)
        return FALSE;
      move = -1;
      break;
    case GDK_KEY_Down:
    case GDK_KEY_KP_Down:
      move = ws->view == VIEW_HOME ? ws->columns : 1;
      break;
    case GDK_KEY_Up:
    case GDK_KEY_KP_Up:
      move = ws->view == VIEW_HOME ? -ws->columns : -1;
      break;
    case GDK_KEY_Return:
    case GDK_KEY_KP_Enter:
    case GDK_KEY_ISO_Enter:
      {
        /* Enter opens the selection, or the first result while searching (on Windows, Enter on the empty Start
         * does nothing). */
        int pick = ws->selected >= 0 ? ws->selected : ws->view == VIEW_SEARCH ? 0 : -1;

        if (n > 0 && pick >= 0)
          activate_row (ws, ws->rows->pdata[pick]);
        return TRUE;
      }
    default:
      return FALSE;
    }
  if (n > 0)
    {
      /* Nothing chosen yet: the first item going forward, the last going back (a whole row from nothing was the 6th
       * tile, or none with fewer than 6 pins). */
      int to = ws->selected < 0 ? (move > 0 ? 0 : n - 1) : ws->selected + move;

      if (to >= 0 && to < n)
        {
          select_row (ws, to);
          ws->picked = TRUE;
        }
    }
  return TRUE;
}

static gboolean
on_key_press (GtkWidget *widget, GdkEventKey *event, gpointer user_data)
{
  LnWinStart *ws = user_data;

  /* The search box takes Left, Right, Home and End while it has text; the rest is the menu's. */
  if (ln_zoom_key (ws->zoom, event) || ln_winstart_key (ws, event->keyval, event->state))
    return TRUE;
  return FALSE;
}

/* ---- opening and closing ---- */

static void grab (LnWinStart *ws);

static gboolean
retry_grab (gpointer data)
{
  LnWinStart *ws = data;

  ws->grab_retry = 0;
  if (ws->open && !ws->grabbed)
    grab (ws);
  return G_SOURCE_REMOVE;
}

/* The pointer and the keyboard, as a menu takes them: a click outside or Esc closes it. */
static void
grab (LnWinStart *ws)
{
  GdkWindow *window = gtk_widget_get_window (ws->window);
  GdkSeat *seat = gdk_display_get_default_seat (gtk_widget_get_display (ws->window));

  if (!ws->open || window == NULL || seat == NULL || !gdk_window_is_visible (window))
    return;
  ws->grabbed = gdk_seat_grab (seat, window, GDK_SEAT_CAPABILITY_ALL, TRUE, NULL, NULL, NULL, NULL)
                == GDK_GRAB_SUCCESS;
  if (!ws->grabbed && ws->grab_retry == 0)
    ws->grab_retry = g_timeout_add (50, retry_grab, ws);
}

static void
ungrab (LnWinStart *ws)
{
  g_clear_handle_id (&ws->grab_retry, g_source_remove);
  if (ws->grabbed)
    {
      GdkSeat *seat = gdk_display_get_default_seat (gtk_widget_get_display (ws->window));

      if (seat != NULL)
        gdk_seat_ungrab (seat);
      ws->grabbed = FALSE;
    }
}

/* As ln-window.c: a popup gets the focus given to it, so the search box draws its caret and Lotus serves it. */
static void
send_focus (LnWinStart *ws, gboolean in)
{
  GdkWindow *window = gtk_widget_get_window (ws->window);
  GdkEvent *event;

  if (window == NULL)
    return;
  event = gdk_event_new (GDK_FOCUS_CHANGE);
  event->focus_change.type = GDK_FOCUS_CHANGE;
  event->focus_change.window = g_object_ref (window);
  event->focus_change.in = in;
  gdk_event_set_device (event, gdk_seat_get_keyboard (gdk_display_get_default_seat (gdk_window_get_display (window))));
  gtk_widget_send_focus_change (ws->window, event);
  gdk_event_free (event);
}

static gboolean
on_map (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  LnWinStart *ws = user_data;

  grab (ws);
  gtk_window_set_focus (GTK_WINDOW (ws->window), ws->entry);
  send_focus (ws, TRUE);
  return FALSE;
}

/* Inside the menu itself (not its shadow), in root coordinates. */
static gboolean
in_card (LnWinStart *ws, double x_root, double y_root)
{
  GdkWindow *window = gtk_widget_get_window (ws->window);
  GtkAllocation a;
  int x, y, cx = 0, cy = 0;

  if (window == NULL)
    return FALSE;
  gdk_window_get_origin (window, &x, &y);
  gtk_widget_get_allocation (ws->card, &a);
  gtk_widget_translate_coordinates (ws->card, ws->window, 0, 0, &cx, &cy);
  return x_root >= x + cx && x_root < x + cx + a.width && y_root >= y + cy && y_root < y + cy + a.height;
}

static gboolean
in_widget (GtkWidget *widget, GtkWidget *window, double x_root, double y_root)
{
  GdkWindow *gdk = gtk_widget_get_window (window);
  GtkAllocation a;
  int x, y, wx = 0, wy = 0;

  if (widget == NULL || gdk == NULL || !gtk_widget_get_visible (widget))
    return FALSE;
  gdk_window_get_origin (gdk, &x, &y);
  gtk_widget_get_allocation (widget, &a);
  if (!gtk_widget_translate_coordinates (widget, window, 0, 0, &wx, &wy))
    return FALSE;
  return x_root >= x + wx && x_root < x + wx + a.width && y_root >= y + wy && y_root < y + wy + a.height;
}

/* A flyout closes on any click outside it; a click on its own button closes it only (the button's handler). Only a
 * full click outside the menu closes the menu: the release of the click that opened it lands here too. */
static gboolean
on_button_press (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  LnWinStart *ws = user_data;

  if (ws->fly != NULL && !in_widget (ws->fly, ws->window, event->x_root, event->y_root)
      && !in_widget (ws->fly_anchor, ws->window, event->x_root, event->y_root))
    close_flyout (ws);
  ws->pressed_out = event->type == GDK_BUTTON_PRESS && !in_card (ws, event->x_root, event->y_root);
  return ws->pressed_out;
}

static gboolean
on_button_release (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  LnWinStart *ws = user_data;
  gboolean out = ws->pressed_out && !in_card (ws, event->x_root, event->y_root);

  ws->pressed_out = FALSE;
  if (out)
    {
      ln_winstart_hide (ws);
      return TRUE;
    }
  return FALSE;
}

static gboolean
on_grab_broken (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  LnWinStart *ws = user_data;

  if (((GdkEventGrabBroken *) event)->grab_window != NULL
      && gdk_window_get_toplevel (((GdkEventGrabBroken *) event)->grab_window) == gtk_widget_get_window (ws->window))
    return FALSE;
  ws->grabbed = FALSE;
  ln_winstart_hide (ws);
  return FALSE;
}

/* Without a compositor the window cannot be see-through: no room for a shadow, its shape cut to the round corners. */
static void
update_shape (LnWinStart *ws)
{
  int width = gtk_widget_get_allocated_width (ws->window), height = gtk_widget_get_allocated_height (ws->window);
  cairo_surface_t *surface;
  cairo_region_t *region;
  cairo_t *cr;
  double r = RADIUS;

  if (!ws->opaque || width <= 1 || height <= 1)
    {
      gtk_widget_shape_combine_region (ws->window, NULL);
      return;
    }
  surface = cairo_image_surface_create (CAIRO_FORMAT_A1, width, height);
  cr = cairo_create (surface);
  cairo_new_sub_path (cr);
  cairo_arc (cr, width - r, r, r, -G_PI / 2, 0);
  cairo_arc (cr, width - r, height - r, r, 0, G_PI / 2);
  cairo_arc (cr, r, height - r, r, G_PI / 2, G_PI);
  cairo_arc (cr, r, r, r, G_PI, 3 * G_PI / 2);
  cairo_close_path (cr);
  cairo_fill (cr);
  cairo_destroy (cr);
  region = gdk_cairo_region_create_from_surface (surface);
  gtk_widget_shape_combine_region (ws->window, region);
  cairo_region_destroy (region);
  cairo_surface_destroy (surface);
}

static void
on_size_allocate (GtkWidget *widget, GdkRectangle *allocation, gpointer user_data)
{
  update_shape (user_data);
}

static void
stop_anim (LnWinStart *ws)
{
  if (ws->anim_id != 0)
    gtk_widget_remove_tick_callback (ws->window, ws->anim_id);
  ws->anim_id = 0;
}

static void
anim_apply (LnWinStart *ws, double alpha, int dy)
{
  GdkWindow *window = gtk_widget_get_window (ws->window);

  if (window == NULL)
    return;
  if (alpha != ws->shown_alpha)
    {
      gdk_window_set_opacity (window, alpha);
      ws->shown_alpha = alpha;
    }
  if (dy != ws->shown_dy)
    {
      gdk_window_move (window, ws->x, ws->y + dy);
      ws->shown_dy = dy;
    }
}

/* What it shows when it opens again: home, an empty box. Done once it is off the screen. */
static void
gone (LnWinStart *ws)
{
  gtk_widget_hide (ws->window);
  anim_apply (ws, 1.0, 0);
  close_flyout (ws);
  if (has_query (ws))
    {
      gtk_entry_reset_im_context (GTK_ENTRY (ws->entry));
      g_clear_pointer (&ws->preedit, g_free);
      g_signal_handlers_block_by_func (ws->entry, on_changed, ws);
      gtk_entry_set_text (GTK_ENTRY (ws->entry), "");
      g_signal_handlers_unblock_by_func (ws->entry, on_changed, ws);
      update_hint (ws);
    }
  /* Nothing kept while it is closed, as winstart.js. */
  ws->view = VIEW_HOME;
  ws->picked = FALSE;
  clear_body (ws);
}

/* winstart.js's slide: opening, from nothing and 48 px lower (higher under a top bar) to all seen in place in 240 ms
 * (ease-out cubic); closing, to nothing and 32 px lower in 150 ms (ease-in quad). */
static gboolean
anim_tick (GtkWidget *widget, GdkFrameClock *clock, gpointer data)
{
  LnWinStart *ws = data;
  gint64 now = gdk_frame_clock_get_frame_time (clock);
  int sign = ws->at_top ? -1 : 1;
  double t, e;

  if (ws->anim_start == 0)
    ws->anim_start = now;
  t = (now - ws->anim_start) / (1000.0 * (ws->anim_closing ? CLOSE_MS : OPEN_MS));
  t = CLAMP (t, 0.0, 1.0);
  if (ws->anim_closing)
    {
      e = t * t;
      anim_apply (ws, 1.0 - e, (int) lround (sign * CLOSE_FALL * e));
    }
  else
    {
      e = 1.0 - (1.0 - t) * (1.0 - t) * (1.0 - t);
      anim_apply (ws, t >= 1.0 ? 1.0 : e, (int) lround (sign * OPEN_RISE * (1.0 - e)));
    }
  if (t < 1.0)
    return G_SOURCE_CONTINUE;
  ws->anim_id = 0;
  if (ws->anim_closing)
    gone (ws);
  return G_SOURCE_REMOVE;
}

static void
start_anim (LnWinStart *ws, gboolean closing)
{
  stop_anim (ws);
  ws->anim_closing = closing;
  ws->anim_start = 0;
  ws->anim_id = gtk_widget_add_tick_callback (ws->window, anim_tick, ws, NULL);
}

/* The menu's place and height: in the middle, LN_WS_GAP above the bar (under it at the top); fewer pinned rows or
 * recent files than 3 + 3, as tall as its first view (winstart.js _fitHeight), LEAST px at least: an open one does not
 * get lower under the pointer. */
static void
place (LnWinStart *ws, int least)
{
  int natural = 0, height, mx = ws->opaque ? 0 : LN_WS_SHADOW_X, mt = ws->opaque ? 0 : LN_WS_SHADOW_TOP;
  int mb = ws->opaque ? 0 : LN_WS_SHADOW_BOTTOM;
  int card_y;

  ws->full = ln_winstart_height (ws->monitor.height, ws->bar, 0);
  if (ws->settings.pin_rows != 3 || ws->settings.recommended != 6)
    {
      /* The home's scrolled box as tall as what it shows, for this measure only: the window takes its natural
       * height (it is not resizable), so after it the box asks for no more than the menu gives it. */
      if (ws->scroll != NULL)
        gtk_scrolled_window_set_propagate_natural_height (GTK_SCROLLED_WINDOW (ws->scroll), TRUE);
      gtk_widget_set_size_request (ws->card, LN_WS_WIDTH, -1);
      gtk_widget_get_preferred_height_for_width (ws->card, LN_WS_WIDTH, NULL, &natural);
      if (ws->scroll != NULL)
        gtk_scrolled_window_set_propagate_natural_height (GTK_SCROLLED_WINDOW (ws->scroll), FALSE);
    }
  height = MIN (MAX (ln_winstart_height (ws->monitor.height, ws->bar, natural), least), ws->full);
  gtk_widget_set_size_request (ws->card, LN_WS_WIDTH, height);
  gtk_widget_set_margin_start (ws->overlay, mx);
  gtk_widget_set_margin_end (ws->overlay, mx);
  gtk_widget_set_margin_top (ws->overlay, mt);
  gtk_widget_set_margin_bottom (ws->overlay, mb);
  card_y = ws->at_top ? ws->monitor.y + ws->bar + LN_WS_GAP
                      : ws->monitor.y + ws->monitor.height - ws->bar - LN_WS_GAP - height;
  ws->x = ws->monitor.x + (ws->monitor.width - LN_WS_WIDTH) / 2 - mx;
  ws->y = card_y - mt;
  gtk_window_resize (GTK_WINDOW (ws->window), LN_WS_WIDTH + 2 * mx, height + mt + mb);
  gtk_window_move (GTK_WINDOW (ws->window), ws->x, ws->y);
}

/* ---- bigger and smaller icons (ln-zoom.h) ---- */

static int
icons_shown (const LnZoomRange **range, gpointer data)
{
  LnWinStart *ws = data;

  *range = ws->view == VIEW_HOME ? &ln_zoom_grid : &ln_zoom_list;
  return ws->view == VIEW_HOME ? PIN : ROW;
}

/* What the view shows at the size chosen now, as it is: nothing is built again. */
static void
on_zoom (gpointer data)
{
  LnWinStart *ws = data;
  gboolean home = ws->view == VIEW_HOME;
  int cell = ws->cell_w, height = 0;
  GtkAdjustment *adj;
  double room, part;

  if (!ws->open || ws->scroll == NULL)
    return;
  close_flyout (ws);
  measure (ws);
  adj = gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (ws->scroll));
  room = gtk_adjustment_get_upper (adj) - gtk_adjustment_get_page_size (adj);
  part = room > 0 ? gtk_adjustment_get_value (adj) / room : 0;
  for (guint i = 0; i < ws->rows->len; i++)
    {
      GtkWidget *row = ws->rows->pdata[i];

      gtk_image_set_pixel_size (GTK_IMAGE (g_object_get_data (G_OBJECT (row), "ln-icon")),
                                home ? ws->pin_icon : ws->row_icon);
      if (!home)
        continue;
      gtk_widget_set_size_request (row, ws->cell_w, ws->cell_h);
      if (ws->cell_w == cell)
        continue;
      gtk_widget_set_size_request (g_object_get_data (G_OBJECT (row), "ln-first"), ws->cell_w - 10, -1);
      gtk_widget_set_size_request (g_object_get_data (G_OBJECT (row), "ln-second"), ws->cell_w - 10, -1);
      gtk_container_child_set (GTK_CONTAINER (ws->grid), row, "left-attach", (int) i % ws->columns, "top-attach",
                               (int) i / ws->columns, NULL);
      g_ptr_array_add (ws->fit, row);
    }
  fit_labels (ws);
  if (home)
    {
      gtk_widget_get_size_request (ws->card, NULL, &height);
      place (ws, height);
    }
  /* What was a third of the way down is there again, before anything is drawn. */
  gtk_container_check_resize (GTK_CONTAINER (ws->window));
  room = gtk_adjustment_get_upper (adj) - gtk_adjustment_get_page_size (adj);
  if (part > 0)
    gtk_adjustment_set_value (adj, round (part * MAX (room, 0)));
  if (ws->picked && ws->selected >= 0)
    select_row (ws, ws->selected);
}

void
ln_winstart_show (LnWinStart *ws, const GdkRectangle *monitor, const GdkRectangle *shelf, gboolean at_top,
                  guint32 time)
{
  if (ws->open || monitor == NULL)
    return;
  ws->open = TRUE;
  if (ws->anim_id != 0)
    {
      stop_anim (ws);
      gone (ws);
    }
  ws->monitor = *monitor;
  /* SHELF is what the menu sits on: the panel, or for a panel at a side what ln_window_show_at gives instead (the
   * panel itself is as tall as the screen: the menu was 1 px high, above the screen). */
  ws->bar = shelf != NULL ? shelf->height : 48;
  ws->at_top = at_top;
  ln_zoom_read (ws->zoom);
  go_home (ws);
  place (ws, 0);
  ws->shown_dy = 0;
  if (gtk_widget_get_mapped (ws->window))
    on_map (ws->window, NULL, ws);
  else
    gtk_widget_show (ws->window);
  if (animates (ws))
    {
      anim_apply (ws, 0.0, ws->at_top ? -OPEN_RISE : OPEN_RISE);
      start_anim (ws, FALSE);
    }
  else
    anim_apply (ws, 1.0, 0);
  if (ws->open_changed != NULL)
    ws->open_changed (TRUE, ws->data);
}

void
ln_winstart_hide (LnWinStart *ws)
{
  ln_files_stop (ws->files);
  g_clear_pointer (&ws->recent, g_ptr_array_unref);
  if (!ws->open)
    return;
  ln_zoom_rest (ws->zoom);
  ws->open = FALSE;
  ungrab (ws);
  send_focus (ws, FALSE);
  ws->hidden_at = g_get_monotonic_time ();
  g_clear_handle_id (&ws->search_id, g_source_remove);
  stop_anim (ws);
  if (animates (ws) && gtk_widget_get_mapped (ws->window))
    start_anim (ws, TRUE);
  else
    gone (ws);
  if (ws->open_changed != NULL)
    ws->open_changed (FALSE, ws->data);
}

static void
close_now (LnWinStart *ws)
{
  ln_winstart_hide (ws);
  if (ws->anim_id != 0)
    {
      stop_anim (ws);
      gone (ws);
    }
}

gboolean
ln_winstart_is_open (LnWinStart *ws)
{
  return ws->open;
}

gboolean
ln_winstart_closed_just_now (LnWinStart *ws)
{
  return ws->hidden_at != 0 && g_get_monotonic_time () - ws->hidden_at < 300 * 1000;
}

/* ---- the window ---- */

LnWinStart *
ln_winstart_new (void (*launch) (const LnApp *app, gpointer data), void (*open_changed) (gboolean open, gpointer data),
                 gpointer data)
{
  LnWinStart *ws = g_new0 (LnWinStart, 1);
  GtkWidget *top, *field, *icon, *overlay;
  GdkVisual *visual;

  ws->launch = launch;
  ws->open_changed = open_changed;
  ws->data = data;
  ws->selected = -1;
  ws->shown_alpha = 1.0;
  ws->rows = g_ptr_array_new ();
  ws->recs = g_ptr_array_new ();
  ws->titles = g_ptr_array_new ();
  ws->header_buttons = g_ptr_array_new ();
  ws->fly_items = g_ptr_array_new ();
  ws->fit = g_ptr_array_new ();
  ws->files = ln_files_new (on_files_found, ws);
  ln_settings_init (&ws->settings);
  ws->zoom = ln_zoom_new (icons_shown, on_zoom, ws);
  measure (ws);

  ws->window = gtk_window_new (GTK_WINDOW_POPUP);
  gtk_window_set_title (GTK_WINDOW (ws->window), "CaramOS Start");
  styled (ws->window, "caramos-ws-window");
  visual = gdk_screen_get_rgba_visual (gtk_widget_get_screen (ws->window));
  if (visual != NULL)
    gtk_widget_set_visual (ws->window, visual);
  gtk_widget_set_app_paintable (ws->window, TRUE);
  gtk_window_set_type_hint (GTK_WINDOW (ws->window), GDK_WINDOW_TYPE_HINT_POPUP_MENU);
  gtk_window_set_resizable (GTK_WINDOW (ws->window), FALSE);
  gtk_widget_add_events (ws->window, GDK_BUTTON_PRESS_MASK | GDK_BUTTON_RELEASE_MASK | GDK_KEY_PRESS_MASK);
  g_signal_connect (ws->window, "map-event", G_CALLBACK (on_map), ws);
  g_signal_connect (ws->window, "button-press-event", G_CALLBACK (on_button_press), ws);
  g_signal_connect (ws->window, "button-release-event", G_CALLBACK (on_button_release), ws);
  g_signal_connect (ws->window, "key-press-event", G_CALLBACK (on_key_press), ws);
  g_signal_connect (ws->window, "grab-broken-event", G_CALLBACK (on_grab_broken), ws);
  g_signal_connect (ws->window, "size-allocate", G_CALLBACK (on_size_allocate), ws);
  ws->press_first = gtk_gesture_multi_press_new (ws->window);
  gtk_gesture_single_set_button (GTK_GESTURE_SINGLE (ws->press_first), 0);
  gtk_event_controller_set_propagation_phase (GTK_EVENT_CONTROLLER (ws->press_first), GTK_PHASE_CAPTURE);
  g_signal_connect (ws->press_first, "pressed", G_CALLBACK (on_press_first), ws);

  ln_zoom_watch (ws->zoom, ws->window);

  ws->overlay = gtk_overlay_new ();
  gtk_container_add (GTK_CONTAINER (ws->window), ws->overlay);
  ws->card = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ws");
  gtk_container_add (GTK_CONTAINER (ws->overlay), ws->card);

  /* The search box: a pill with the icon first, as St's entry draws it. */
  top = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-ws-top");
  field = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-ws-search");
  icon = styled (gtk_image_new_from_icon_name ("edit-find-symbolic", GTK_ICON_SIZE_MENU), "caramos-ws-search-icon");
  gtk_image_set_pixel_size (GTK_IMAGE (icon), 16);
  ws->entry = styled (gtk_entry_new (), "caramos-ws-entry");
  gtk_entry_set_has_frame (GTK_ENTRY (ws->entry), FALSE);
  gtk_entry_set_width_chars (GTK_ENTRY (ws->entry), 1);
  ws->hint = styled (gtk_label_new (_("Search for apps, settings and files")), "caramos-ws-hint");
  gtk_label_set_xalign (GTK_LABEL (ws->hint), 0);
  gtk_label_set_ellipsize (GTK_LABEL (ws->hint), PANGO_ELLIPSIZE_END);
  overlay = gtk_overlay_new ();
  gtk_container_add (GTK_CONTAINER (overlay), ws->entry);
  gtk_overlay_add_overlay (GTK_OVERLAY (overlay), ws->hint);
  gtk_overlay_set_overlay_pass_through (GTK_OVERLAY (overlay), ws->hint, TRUE);
  gtk_widget_set_valign (icon, GTK_ALIGN_CENTER);
  gtk_box_pack_start (GTK_BOX (field), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (field), overlay, TRUE, TRUE, 0);
  gtk_box_pack_start (GTK_BOX (top), field, TRUE, TRUE, 0);
  gtk_box_pack_start (GTK_BOX (ws->card), top, FALSE, FALSE, 0);
  g_signal_connect (ws->entry, "changed", G_CALLBACK (on_changed), ws);
  ln_entry_replaces_selection (GTK_ENTRY (ws->entry));
  g_signal_connect (ws->entry, "preedit-changed", G_CALLBACK (on_preedit), ws);

  ws->body = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ws-body");
  gtk_box_pack_start (GTK_BOX (ws->card), ws->body, TRUE, TRUE, 0);
  gtk_box_pack_end (GTK_BOX (ws->card), footer_new (ws), FALSE, FALSE, 0);
  gtk_widget_show_all (ws->overlay);
  return ws;
}

void
ln_winstart_free (LnWinStart *ws)
{
  if (ws == NULL)
    return;
  close_now (ws);
  stop_anim (ws);
  g_clear_handle_id (&ws->search_id, g_source_remove);
  g_clear_handle_id (&ws->grab_retry, g_source_remove);
  g_clear_object (&ws->press_first);
  gtk_widget_destroy (ws->window);
  g_ptr_array_unref (ws->rows);
  g_ptr_array_unref (ws->recs);
  g_ptr_array_unref (ws->titles);
  g_ptr_array_unref (ws->header_buttons);
  g_ptr_array_unref (ws->fly_items);
  g_ptr_array_unref (ws->fit);
  ln_model_unref (ws->model);
  ln_files_free (ws->files);
  ln_zoom_free (ws->zoom);
  g_clear_pointer (&ws->recent, g_ptr_array_unref);
  g_free (ws->preedit);
  g_free (ws->searched);
  g_free (ws);
}

void
ln_winstart_set_model (LnWinStart *ws, LnModel *model)
{
  close_now (ws);
  ln_model_unref (ws->model);
  ws->model = model != NULL ? ln_model_ref (model) : NULL;
}

void
ln_winstart_set_settings (LnWinStart *ws, const LnSettings *settings)
{
  if (settings->pin_rows != ws->settings.pin_rows || settings->recommended != ws->settings.recommended
      || strcmp (settings->pins, ws->settings.pins) != 0 || settings->mode != ws->settings.mode)
    close_now (ws);
  ws->settings = *settings;
}

void
ln_winstart_set_look (LnWinStart *ws, gboolean dark, gboolean opaque)
{
  ws->dark = dark;
  ws->opaque = opaque;
  set_class (ws->window, "dark", dark);
  set_class (ws->window, "opaque", opaque);
  update_shape (ws);
}

void
ln_winstart_set_command_hook (LnWinStart *ws, gboolean (*hook) (const char *const *argv, gpointer data),
                              gpointer data)
{
  ws->command_hook = hook;
  ws->command_hook_data = data;
}

void
ln_winstart_set_uri_hook (LnWinStart *ws, gboolean (*hook) (const char *uri, gpointer data), gpointer data)
{
  ws->uri_hook = hook;
  ws->uri_hook_data = data;
}

/* ---- for the tests ---- */

GtkWidget *
ln_winstart_get_widget (LnWinStart *ws)
{
  return ws->window;
}

GtkWidget *
ln_winstart_get_card (LnWinStart *ws)
{
  return ws->card;
}

GtkWidget *
ln_winstart_get_entry (LnWinStart *ws)
{
  return ws->entry;
}

const char *
ln_winstart_get_view (LnWinStart *ws)
{
  return view_names[ws->view];
}

GPtrArray *
ln_winstart_get_rows (LnWinStart *ws)
{
  return ws->rows;
}

int
ln_winstart_get_selected (LnWinStart *ws)
{
  return ws->selected;
}

GPtrArray *
ln_winstart_get_recs (LnWinStart *ws)
{
  return ws->recs;
}

GPtrArray *
ln_winstart_get_titles (LnWinStart *ws)
{
  return ws->titles;
}

GtkWidget *
ln_winstart_get_header_button (LnWinStart *ws, int index)
{
  return index >= 0 && index < (int) ws->header_buttons->len ? ws->header_buttons->pdata[index] : NULL;
}

GtkWidget *
ln_winstart_get_user (LnWinStart *ws)
{
  return ws->user;
}

GtkWidget *
ln_winstart_get_power (LnWinStart *ws)
{
  return ws->power;
}

GPtrArray *
ln_winstart_get_flyout (LnWinStart *ws)
{
  return ws->fly != NULL ? ws->fly_items : NULL;
}
