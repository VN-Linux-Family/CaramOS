/*
 * CaramOS launcher for the Xfce panel: the launcher itself.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-window.h. Speed: the home view is built as soon as the apps are read, while the launcher is closed, and the
 * window is kept, so opening only places and shows it. Icons load when they are first drawn (GtkImage), app tiles
 * are made the first time a folder or a search shows them and kept for the next time.
 */

#include <gdk/gdkkeysyms.h>
#include <gio/gdesktopappinfo.h>
#include <glib/gstdio.h>
#include <math.h>
#include <string.h>

#include "ln-appcenter.h"
#include "ln-desktop.h"
#include "ln-files.h"
#include "ln-i18n.h"
#include "ln-pad.h"
#include "ln-winstart.h"
#include "ln-window.h"
#include "../unsaved-work.h"
#include "ln-zoom.h"

#define DEFAULT_DATADIR "/usr/share/xfce4-caramos-plugin"
#define RADIUS 24

#define RECENT_KEEP 20

/* The sidebar's buttons that are no group of the menu (groups = sidebar). */
#define GROUP_RECENT -1 /* "Mở gần đây" */
#define GROUP_ALL -2    /* "Tất cả ứng dụng" (start-group = all, launcher-3) */
#define GROUP_PINNED -3 /* "Đã ghim" (pins, launcher-6) */
#define PINNED_MAX 24
#define PINNED_ROWS 2   /* of them over the folders */
#define GROUP_ICON 20   /* group-icons: the groups' icons */
#define GROUP_NONE -100 /* groups_box shows no group (groups_shown) */

/* What the bottom row's buttons (power-buttons, launcher-3) and the power button's menu run, as Whisker runs them. */
typedef enum
{
  POWER_SHUT_DOWN,
  POWER_LOG_OUT,
  POWER_LOCK,
  POWER_RESTART,
  POWER_SLEEP,
} Power;

/* "Uninstall" of a right click: Mint's program, which CaramOS guards (caramos-ota: the input method stays). */
#define MENU_EDGE 8   /* the small menu keeps this far from the bubble's sides (as launcher.js, _openMenu) */
#define MENU_ARROW 12 /* the height GTK 3 keeps for a popover's arrow (gtkpopover.c, TAIL_HEIGHT) */

struct _LnWindow
{
  GtkWidget *window;
  GtkWidget *card;
  GtkWidget *entry;
  GtkWidget *hint; /* the search box's placeholder: GTK 3 hides its own while the entry has the focus */
  GtkWidget *scroll;
  GtkWidget *body;

  GtkWidget *home;
  GtkWidget *menu;         /* the small menu, while it is open: a right click on an app, or the power button's */
  GtkGesture *press_first; /* sees a press before the tiles do (on_press_first) */
  GtkWidget *menu_of;      /* what it is the menu of: a tile or the power button (only compared: a tile may be gone) */
  int menu_chosen;         /* its entry chosen with Up and Down, -1 for none */
  gint64 asked_at;         /* when the menu asked "Restart now?" (on_menu_yes) */
  GtkWidget *power_button; /* at the search box's right end (as launcher.js); hidden with the bottom row or the square frame */
  GtkWidget *pinned_box; /* "Đã ghim" over the folders: title, grid, line (launcher-6) */
  GtkWidget *pinned_grid;
  GtkWidget *recent_box; /* title, grid, line: hidden while there is no app to show */
  GtkWidget *recent_grid;
  GtkWidget *folder_grid;

  GtkWidget *folder;
  GtkWidget *folder_title;
  GtkWidget *folder_apps;

  GtkWidget *search;
  GtkWidget *search_grid;
  GtkWidget *empty;
  GtkWidget *suggest_title; /* "Cài thêm từ App Center" and the apps to get from it (ln-appcenter.h) */
  GtkWidget *suggest_grid;
  GtkWidget *files_title; /* "Tệp": the files of the home folder that match (ln-files.h), once typing pauses */
  GtkWidget *files_grid;
  GPtrArray *file_tiles;  /* their tiles, a reference each */
  LnFiles *files;

  /* CaramOS Looks' settings (ln-settings.h) and the cells they give. */
  LnSettings settings;
  LnLayout layout;       /* with the account's own size of the icons (zoom) */
  LnZoom *zoom;          /* Ctrl and the mouse wheel (ln-zoom.h) */
  LnLayout tall;         /* the bubble as tall as it may be where it opened last, for icons that grow (grow) */
  gboolean at_top;
  GtkCssProvider *alpha; /* the bubble's background, its glass and colour (update_glass), on the card alone */
  char *glass_key;       /* what that background was made of */
  GdkRectangle monitor;  /* the monitor the bubble last opened on */
  GtkCssProvider *plate; /* icon-size other than 48: the folders' plates, on each plate */
  GtkCssProvider *looks; /* launcher-2 (select, border, select-color, font): for the screen, above launcher.css */
  GtkWidget *sidebar_scroll; /* groups = sidebar: the groups' column, left of the list */
  GtkWidget *sidebar;
  GtkWidget *middle; /* the column and the list: what the bubble's height follows */
  GtkWidget *groups_box; /* the groups of a list, of flat and of the sidebar's chosen one: a title and a grid each */
  GPtrArray *groups;     /* ln_groups_arrange: what the home view shows */
  GPtrArray *group_tiles; /* tiles of a list's groups and of flat, a reference each: an app can be in two groups */
  GPtrArray *group_grids; /* the grids of groups_box, in order (borrowed) */
  GPtrArray *sidebar_buttons; /* "Tất cả ứng dụng" and "Mở gần đây" (when shown) and the groups, in order (borrowed) */
  int chosen;                 /* the sidebar's chosen button */
  int groups_shown;           /* the group groups_box holds, all its tiles in it; GROUP_NONE when not sure */
  GPtrArray *all;             /* start-group = all: one group of every app (ln_groups_arrange flat), or NULL */
  GPtrArray *pinned; /* "Đã ghim": one group (ln_groups_pinned), none when no pin is on the computer */

  /* power-buttons (launcher-3): the row under the apps, and the question before shutting down or logging out. */
  GtkWidget *power;
  GtkWidget *power_stack;
  GtkWidget *power_question;
  GtkWidget *power_yes;
  Power power_asked;
  gboolean (*command_hook) (const char *const *argv, gpointer data);
  gpointer command_hook_data;

  LnModel *model;
  LnView view;
  gboolean home_built;
  GHashTable *app_tiles;    /* LnApp -> tile, a reference each: shared by the folders and the search */
  GHashTable *pinned_tiles; /* the same for "Đã ghim" */
  GHashTable *recent_tiles; /* the same for "Mở gần đây", which stays in the home view while a folder is open */
  GPtrArray *folder_tiles;  /* one per folder of the model */
  char *recent_key;         /* the ids shown in "Mở gần đây" */
  GPtrArray *recent;        /* LnUse: the apps the launcher opened, the last first; NULL: none yet */
  GPtrArray *seed;          /* LnUse: Whisker's recent apps, while the launcher has none of its own */

  GPtrArray *rows; /* the tiles of the view, in keyboard order (borrowed) */
  int selected;
  gboolean picked; /* the selection moved by the keys since the query was typed: it follows its file (on_files_found) */
  char *preedit;
  char *searched; /* what the search shown looks for */
  guint search_id;
  guint warm_id;
  GPtrArray *warm; /* GtkIconInfo: the home view's icons, read before the first opening (warm_up) */
  char **defaults; /* ln_default_apps: what fills "Mở gần đây" while fewer apps were opened than it shows */

  gboolean open;
  gboolean grabbed;
  guint grab_retry;
  gint64 hidden_at;
  gint64 show_time; /* when ln_window_show_at began, for open_ms */
  int open_ms;      /* from it to the first frame drawn; -1 before that (CARAMOS_LN_TIMING prints it) */
  gboolean side_bar; /* ln_window_set_side_bar */
  gboolean dark;
  gboolean opaque;

  /* The rise and the fall (see "opening and closing"): a tick callback of the window while one runs. */
  guint anim_id;
  gint64 anim_start; /* frame time of its first frame; 0 before it */
  gboolean anim_closing;
  int anim_dy;       /* +16 below the shelf at the bottom, -16 under a top bar */
  int x, y;          /* where the bubble rests */
  double shown_alpha; /* what the window shows now: opacity and offset, set on the GdkWindow only when they change */
  int shown_dy;

  void (*open_changed) (gboolean open, gpointer data);
  gpointer open_changed_data;
  gboolean (*launch_hook) (const LnApp *app, gpointer data);
  gpointer launch_hook_data;

  LnPad *pad; /* layout = launchpad (launchpad-1): opened instead of the bubble */
  LnWinStart *ws; /* layout = win11 (launcher-5): opened instead of the bubble */
};

static void set_view_home (LnWindow *w);

/* The first frame after a show: how long the bubble took to appear, as Launchpad's (ln-pad.c). */
static gboolean
on_drawn (GtkWidget *widget, cairo_t *cr, gpointer user_data)
{
  LnWindow *w = user_data;

  if (w->open && w->open_ms < 0 && w->show_time != 0)
    {
      w->open_ms = (int) ((g_get_monotonic_time () - w->show_time) / 1000);
      if (g_getenv ("CARAMOS_LN_TIMING") != NULL)
        g_printerr ("launcher: first frame %d ms after the click\n", w->open_ms);
    }
  return FALSE;
}
static void on_power_button (GtkButton *button, gpointer user_data);
static void power_ask (LnWindow *w, int power);
static gboolean power_asking (LnWindow *w);
static GtkWidget *line_new (const char *extra);
static GtkWidget *grid_new (void);
static void reset_content (LnWindow *w);
static void gone (LnWindow *w);
static void update_glass (LnWindow *w);
static int icons_shown (const LnZoomRange **range, gpointer data);
static void on_zoom (gpointer data);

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

/* Whether GTK finds an icon of this name. gtk_icon_theme_has_icon() is quick and leaves out the icons that lie in
 * /usr/share/pixmaps alone; only for a name it does not know the slower question is asked. */
static gboolean
has_icon (const char *name)
{
  GtkIconTheme *theme = gtk_icon_theme_get_default ();
  g_autoptr (GtkIconInfo) found = NULL;

  if (gtk_icon_theme_has_icon (theme, name))
    return TRUE;
  found = gtk_icon_theme_lookup_icon (theme, name, LN_ICON, 0);
  return found != NULL;
}

/* An app's icon: a theme name, a name with a picture's extension, or a file; the generic one when the theme has
 * none. Loaded when it is drawn. Not a GThemedIcon with a fallback name: GTK looks for every name in the icon theme
 * before its parents, so Tela's generic icon would win over an app's own icon in hicolor. */
static GtkWidget *
icon_new (const char *icon, int size)
{
  GtkWidget *image;

  if (icon != NULL && g_path_is_absolute (icon))
    {
      g_autoptr (GFile) file = g_file_new_for_path (icon);
      g_autoptr (GIcon) gicon = g_file_icon_new (file);

      image = gtk_image_new_from_gicon (gicon, GTK_ICON_SIZE_DIALOG);
    }
  else
    {
      g_autofree char *name = g_strdup (icon != NULL ? icon : "");
      char *dot = strrchr (name, '.');

      if (dot != NULL && (g_str_equal (dot, ".png") || g_str_equal (dot, ".svg") || g_str_equal (dot, ".xpm")))
        *dot = '\0';
      if (name[0] == '\0' || !has_icon (name))
        {
          g_free (name);
          name = g_strdup ("application-x-executable");
        }
      image = gtk_image_new_from_icon_name (name, GTK_ICON_SIZE_DIALOG);
    }
  gtk_image_set_pixel_size (GTK_IMAGE (image), size);
  return image;
}

static void
clear_container (GtkWidget *container)
{
  GList *children = gtk_container_get_children (GTK_CONTAINER (container));

  for (GList *l = children; l != NULL; l = l->next)
    gtk_container_remove (GTK_CONTAINER (container), l->data);
  g_list_free (children);
}

/* ---- tiles ---- */

/* The cells of the settings (they do not follow the screen): a big screen stands in for it. */
static void
update_cells (LnWindow *w)
{
  GdkRectangle screen = { 0, 0, 8192, 8192 };

  ln_layout_compute (&w->settings, &screen, NULL, FALSE, -1, &w->layout);
  ln_layout_zoom (&w->settings, ln_zoom_level (w->zoom), &w->layout);
}

static void on_tile_clicked (GtkButton *button, gpointer user_data);

/* A tile: in a grid, a button of the cell's size (117 x 112) with the icon above a name of two lines at most,
 * ellipsized on the second; in a list (view = list), the icon (TOP, may be NULL) before a name of one line. */
static GtkWidget *
tile_new (LnWindow *w, GtkWidget *top, const char *name)
{
  gboolean list = w->settings.style == LN_STYLE_LIST;
  GtkWidget *button = styled (gtk_button_new (), "caramos-ln-tile");
  GtkWidget *box = styled (gtk_box_new (list ? GTK_ORIENTATION_HORIZONTAL : GTK_ORIENTATION_VERTICAL, list ? 10 : 0),
                           list ? "caramos-ln-line-box" : "caramos-ln-tile-box");
  GtkWidget *label = styled (gtk_label_new (name), "caramos-ln-label");

  gtk_widget_set_can_focus (button, FALSE);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  gtk_widget_set_size_request (button, w->layout.cell_width, w->layout.cell_height);
  if (list)
    {
      if (top != NULL)
        {
          gtk_widget_set_valign (top, GTK_ALIGN_CENTER);
          gtk_box_pack_start (GTK_BOX (box), top, FALSE, FALSE, 0);
        }
      gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
      gtk_label_set_xalign (GTK_LABEL (label), 0);
      gtk_label_set_max_width_chars (GTK_LABEL (label), 1);
      gtk_box_pack_start (GTK_BOX (box), label, TRUE, TRUE, 0);
      gtk_widget_set_valign (box, GTK_ALIGN_CENTER);
    }
  else
    {
      gtk_widget_set_halign (top, GTK_ALIGN_CENTER);
      gtk_box_pack_start (GTK_BOX (box), top, FALSE, FALSE, 0);
      gtk_label_set_line_wrap (GTK_LABEL (label), TRUE);
      gtk_label_set_line_wrap_mode (GTK_LABEL (label), PANGO_WRAP_WORD_CHAR);
      gtk_label_set_lines (GTK_LABEL (label), 2);
      gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
      gtk_label_set_justify (GTK_LABEL (label), GTK_JUSTIFY_CENTER);
      gtk_label_set_max_width_chars (GTK_LABEL (label), 1);
      gtk_widget_set_size_request (label, MAX (w->layout.cell_width - 12, 1), -1);
      gtk_widget_set_halign (label, GTK_ALIGN_CENTER);
      gtk_box_pack_start (GTK_BOX (box), label, FALSE, FALSE, 0);
      gtk_widget_set_valign (box, GTK_ALIGN_START);
    }
  gtk_container_add (GTK_CONTAINER (button), box);
  gtk_widget_set_tooltip_text (button, NULL);
  g_object_set_data (G_OBJECT (button), "ln-top", top); /* for another size (resize_tile) */
  g_object_set_data (G_OBJECT (button), "ln-label", label);
  gtk_widget_show_all (button);
  g_signal_connect (button, "clicked", G_CALLBACK (on_tile_clicked), w);
  ln_button_first_click (button);
  return g_object_ref_sink (button);
}

static gboolean on_tile_press (GtkWidget *tile, GdkEventButton *event, gpointer user_data);
static void close_menu (LnWindow *w);

static GtkWidget *
app_tile_new (LnWindow *w, LnApp *app)
{
  GtkWidget *icon = w->layout.icon > 0 ? styled (icon_new (app->icon, w->layout.icon), "caramos-ln-icon") : NULL;
  GtkWidget *tile = tile_new (w, icon, app->name);

  g_object_set_data (G_OBJECT (tile), "ln-app", app);
  g_signal_connect (tile, "button-press-event", G_CALLBACK (on_tile_press), w);
  return tile;
}

/* launcher.css keeps the plate 48 px (42 and 3 around); another icon size has a plate of its own size. */
static void
update_plate (LnWindow *w)
{
  int size = MAX (w->layout.icon, 16);
  g_autofree char *css = size == LN_ICON ? g_strdup ("")
                                         : g_strdup_printf (".caramos-ln-folder { min-width: %dpx; min-height: %dpx; }",
                                                            MAX (size - 6, 0), MAX (size - 6, 0));

  gtk_css_provider_load_from_data (w->plate, css, -1, NULL);
}

/* A folder: the first four icons of its apps on a round plate as big as an app's icon (48 px), two by two, and its
 * name. */
static GtkWidget *
folder_tile_new (LnWindow *w, LnFolder *folder)
{
  GtkWidget *plate = styled (gtk_grid_new (), "caramos-ln-folder");
  GtkWidget *tile;
  int size = MAX (w->layout.icon, 16);

  gtk_grid_set_row_spacing (GTK_GRID (plate), 2);
  gtk_grid_set_column_spacing (GTK_GRID (plate), 2);
  gtk_widget_set_size_request (plate, size, size);
  if (w->plate == NULL)
    {
      w->plate = gtk_css_provider_new ();
      update_plate (w);
    }
  gtk_style_context_add_provider (gtk_widget_get_style_context (plate), GTK_STYLE_PROVIDER (w->plate),
                                  GTK_STYLE_PROVIDER_PRIORITY_USER + 2);
  for (guint i = 0; i < folder->apps->len && i < 4; i++)
    {
      LnApp *app = folder->apps->pdata[i];

      gtk_grid_attach (GTK_GRID (plate), icon_new (app->icon, w->layout.folder_icon), i % 2, i / 2, 1, 1);
    }
  tile = tile_new (w, plate, folder->name);
  set_class (tile, "caramos-ln-folder-tile", TRUE);
  g_object_set_data (G_OBJECT (tile), "ln-folder", folder);
  return tile;
}

static GtkWidget *
cached_tile (LnWindow *w, GHashTable *cache, LnApp *app)
{
  GtkWidget *tile = g_hash_table_lookup (cache, app);

  if (tile == NULL)
    {
      tile = app_tile_new (w, app);
      g_hash_table_insert (cache, app, tile);
    }
  return tile;
}

/* Puts TILES (GtkWidget) in GRID, as many to a row as the columns setting (5), taking each from the grid it was in. */
static void
fill_grid (LnWindow *w, GtkWidget *grid, GPtrArray *tiles)
{
  int columns = w->layout.columns;

  clear_container (grid);
  for (guint i = 0; i < tiles->len; i++)
    {
      GtkWidget *tile = tiles->pdata[i];
      GtkWidget *parent = gtk_widget_get_parent (tile);

      if (parent != NULL)
        gtk_container_remove (GTK_CONTAINER (parent), tile);
      gtk_grid_attach (GTK_GRID (grid), tile, i % columns, i / columns, 1, 1);
    }
}

/* ---- keyboard choice ---- */

static void
scroll_to (LnWindow *w, GtkWidget *tile)
{
  GtkAdjustment *adj = gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (w->scroll));
  GtkAllocation a;
  int y;
  double value = gtk_adjustment_get_value (adj), page = gtk_adjustment_get_page_size (adj);

  gtk_widget_get_allocation (tile, &a);
  if (!gtk_widget_translate_coordinates (tile, w->body, 0, 0, NULL, &y))
    return;
  if (y < value)
    gtk_adjustment_set_value (adj, y);
  else if (y + a.height > value + page)
    gtk_adjustment_set_value (adj, y + a.height - page);
}

static void
select_tile (LnWindow *w, int index)
{
  if (w->selected >= 0 && (guint) w->selected < w->rows->len)
    set_class (w->rows->pdata[w->selected], "selected", FALSE);
  w->selected = index;
  if (index < 0 || (guint) index >= w->rows->len)
    {
      w->selected = -1;
      return;
    }
  set_class (w->rows->pdata[index], "selected", TRUE);
  scroll_to (w, w->rows->pdata[index]);
}

static void
scroll_top (LnWindow *w)
{
  gtk_adjustment_set_value (gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (w->scroll)), 0);
}

/* ---- views ---- */

static void
show_only (LnWindow *w, GtkWidget *view)
{
  close_menu (w);
  gtk_widget_set_visible (w->home, view == w->home);
  gtk_widget_set_visible (w->folder, view == w->folder);
  gtk_widget_set_visible (w->search, view == w->search);
}

/* Where a tile is, for the arrow keys: which grid of the view (GRID), its row and column. */
#define POS(grid, row, col) GINT_TO_POINTER (((grid) << 20) | ((row) << 8) | (col))
#define POS_GRID(p) (GPOINTER_TO_INT (p) >> 20)
#define POS_ROW(p) ((GPOINTER_TO_INT (p) >> 8) & 0xfff)
#define POS_COL(p) (GPOINTER_TO_INT (p) & 0xff)

/* Adds GRID's tiles to the view's keyboard order, row by row. */
static void
rows_from (LnWindow *w, GtkWidget *grid, int index)
{
  GList *children = gtk_container_get_children (GTK_CONTAINER (grid));
  guint n = g_list_length (children);

  g_list_free (children);
  /* In the grid's order, which gtk_container_get_children does not keep. */
  for (guint i = 0; i < n; i++)
    {
      int columns = w->layout.columns;
      GtkWidget *tile = gtk_grid_get_child_at (GTK_GRID (grid), i % columns, i / columns);

      if (tile == NULL)
        continue;
      g_object_set_data (G_OBJECT (tile), "ln-pos", POS (index, i / columns, i % columns));
      g_ptr_array_add (w->rows, tile);
    }
}

/* The tile one row down (DOWN) or up from the chosen one, in the same column or the last of a shorter row; across
 * grids too ("Mở gần đây" to the folders). -1 when there is none. */
static int
row_step (LnWindow *w, gboolean down)
{
  gpointer here = g_object_get_data (G_OBJECT (w->rows->pdata[w->selected]), "ln-pos");
  int grid = POS_GRID (here), row = POS_ROW (here), col = POS_COL (here);
  int best = -1, best_grid = -1, best_row = -1;

  /* The nearest row after (or before) this one, counting grids first. */
  for (guint i = 0; i < w->rows->len; i++)
    {
      gpointer p = g_object_get_data (G_OBJECT (w->rows->pdata[i]), "ln-pos");
      int g = POS_GRID (p), r = POS_ROW (p);
      gboolean beyond = down ? (g > grid || (g == grid && r > row)) : (g < grid || (g == grid && r < row));
      gboolean nearer;

      if (!beyond)
        continue;
      if (best_grid < 0)
        nearer = TRUE;
      else if (down)
        nearer = g < best_grid || (g == best_grid && r < best_row);
      else
        nearer = g > best_grid || (g == best_grid && r > best_row);
      if (nearer)
        {
          best_grid = g;
          best_row = r;
        }
    }
  if (best_grid < 0)
    return -1;
  for (guint i = 0; i < w->rows->len; i++)
    {
      gpointer p = g_object_get_data (G_OBJECT (w->rows->pdata[i]), "ln-pos");

      if (POS_GRID (p) == best_grid && POS_ROW (p) == best_row && POS_COL (p) <= col)
        best = i;
    }
  return best;
}

/* "Mở gần đây" is never empty: the file manager, App Center, the web browser and the settings fill what the apps
 * opened leave (as the Cinnamon launcher). */
static void
update_defaults (LnWindow *w)
{
  g_autoptr (GAppInfo) files = NULL;
  g_autoptr (GAppInfo) browser = NULL;

  g_clear_pointer (&w->defaults, g_strfreev);
  if (w->model == NULL)
    return;
  files = g_app_info_get_default_for_type ("inode/directory", FALSE);
  browser = g_app_info_get_default_for_uri_scheme ("http");
  w->defaults = ln_default_apps (w->model, files != NULL ? g_app_info_get_id (files) : NULL,
                                 browser != NULL ? g_app_info_get_id (browser) : NULL);
}

static gboolean
recent_changed (LnWindow *w, GPtrArray *apps)
{
  GString *key = g_string_new (NULL);
  gboolean changed;

  for (guint i = 0; i < apps->len; i++)
    g_string_append_printf (key, "%s\n", ((LnApp *) apps->pdata[i])->id);
  changed = g_strcmp0 (key->str, w->recent_key) != 0;
  g_free (w->recent_key);
  w->recent_key = g_string_free (key, FALSE);
  return changed;
}

/* The home view's folders are tiles that open (view = grid, groups = folders: the launcher of 2.1.0). Otherwise
 * groups_box shows the groups: a list's titles with their apps, flat's every app, or the sidebar's chosen group. */
static gboolean
folder_tiles_mode (LnWindow *w)
{
  return w->settings.style == LN_STYLE_GRID && w->settings.groups == LN_GROUPS_FOLDERS;
}

static gboolean
sidebar_mode (LnWindow *w)
{
  return w->settings.groups == LN_GROUPS_SIDEBAR;
}

/* Whether "Đã ghim" heads the sidebar: pins given, and one of them on the computer. */
static gboolean
has_pinned (LnWindow *w)
{
  return w->pinned != NULL && w->pinned->len > 0;
}

/* The sidebar's chosen group: GROUP_RECENT for "Mở gần đây", GROUP_ALL for "Tất cả ứng dụng", GROUP_PINNED for "Đã
 * ghim". */
static int
chosen_group (LnWindow *w)
{
  if (w->chosen < 0 || (guint) w->chosen >= w->sidebar_buttons->len)
    return w->settings.start_group == LN_START_ALL ? GROUP_ALL : w->settings.show_recent ? GROUP_RECENT : 0;
  return GPOINTER_TO_INT (g_object_get_data (G_OBJECT (w->sidebar_buttons->pdata[w->chosen]), "ln-group")) - 1;
}

/* "Mở gần đây" shows when it is on (show-recent), has apps, and, with the sidebar, is the chosen group. */
static void
update_recent_visible (LnWindow *w)
{
  gboolean shown = w->settings.show_recent && w->recent_key != NULL && w->recent_key[0] != '\0'
                   && (!sidebar_mode (w) || chosen_group (w) == GROUP_RECENT);

  gtk_widget_set_visible (w->recent_box, shown);
}

/* "Mở gần đây" as it is now: rebuilt only when it changed. */
static void
fill_recent (LnWindow *w)
{
  g_auto (GStrv) ranked = NULL;
  g_autoptr (GPtrArray) apps = NULL;
  g_autoptr (GPtrArray) tiles = g_ptr_array_new ();

  if (w->model == NULL || !w->settings.show_recent)
    return;
  ranked = ln_recent_ranked (w->recent != NULL ? w->recent : w->seed);
  apps = ln_recent_apps (w->model, (const char *const *) ranked, (const char *const *) w->defaults, LN_RECENT);
  if (!recent_changed (w, apps))
    return;
  for (guint i = 0; i < apps->len; i++)
    g_ptr_array_add (tiles, cached_tile (w, w->recent_tiles, apps->pdata[i]));
  fill_grid (w, w->recent_grid, tiles);
  update_recent_visible (w);
}

/* The pinned apps the menu has: the account's own list once it pinned or unpinned one (ln_pins_read), else CaramOS
 * Looks' (pins), PINNED_ROWS rows of it over the folders. Read once for a menu and its settings. */
static void
read_pinned (LnWindow *w)
{
  g_auto (GStrv) ids = NULL;

  if (w->pinned != NULL || w->settings.pins[0] == '\0')
    return;
  ids = ln_pins_read ();
  if (ids == NULL)
    ids = ln_winstart_pins (w->model, w->settings.pins,
                            sidebar_mode (w) ? PINNED_MAX : PINNED_ROWS * ln_settings_columns (&w->settings));
  w->pinned = ln_groups_pinned (w->model, (const char *const *) ids);
}

/* "Đã ghim" over the folders (or the lists). The groups' column has them as its first group instead. */
static void
fill_pinned (LnWindow *w)
{
  g_autoptr (GPtrArray) tiles = g_ptr_array_new ();

  read_pinned (w);
  if (has_pinned (w) && !sidebar_mode (w))
    {
      GPtrArray *apps = ((LnFolder *) w->pinned->pdata[0])->apps;

      for (guint i = 0; i < apps->len; i++)
        g_ptr_array_add (tiles, cached_tile (w, w->pinned_tiles, apps->pdata[i]));
    }
  fill_grid (w, w->pinned_grid, tiles);
  gtk_widget_set_visible (w->pinned_box, tiles->len > 0);
}

/* Empties groups_box. Its grids lend the cached tiles (app_tiles): they are taken out of them first, as a grid that
 * goes destroys what is still in it, which left the tiles empty buttons the next time they were shown (the sidebar's
 * group chosen again, or its first group with show-recent = false). */
static void
clear_groups (LnWindow *w)
{
  for (guint i = 0; i < w->group_grids->len; i++)
    clear_container (w->group_grids->pdata[i]);
  g_ptr_array_set_size (w->group_grids, 0);
  clear_container (w->groups_box);
  w->groups_shown = GROUP_NONE;
}

/* groups_box: a title (none for flat's one group) and a grid for each of GROUPS. OWN: tiles of their own (kept in
 * group_tiles: an app can be in two groups shown at once); otherwise the tiles the search uses too. */
static void
fill_groups (LnWindow *w, GPtrArray *groups, gboolean own)
{
  clear_groups (w);
  for (guint i = 0; i < groups->len; i++)
    {
      LnFolder *group = groups->pdata[i];
      g_autoptr (GPtrArray) tiles = g_ptr_array_new ();
      GtkWidget *grid = grid_new ();

      for (guint j = 0; j < group->apps->len; j++)
        {
          GtkWidget *tile;

          if (own)
            {
              tile = app_tile_new (w, group->apps->pdata[j]);
              g_ptr_array_add (w->group_tiles, tile);
            }
          else
            tile = cached_tile (w, w->app_tiles, group->apps->pdata[j]);
          g_ptr_array_add (tiles, tile);
        }
      if (group->name != NULL && group->name[0] != '\0')
        {
          GtkWidget *title = styled (gtk_label_new (group->name), "caramos-ln-title");

          gtk_label_set_xalign (GTK_LABEL (title), 0);
          gtk_label_set_ellipsize (GTK_LABEL (title), PANGO_ELLIPSIZE_END);
          gtk_box_pack_start (GTK_BOX (w->groups_box), title, FALSE, FALSE, 0);
        }
      fill_grid (w, grid, tiles);
      gtk_box_pack_start (GTK_BOX (w->groups_box), grid, FALSE, FALSE, 0);
      g_ptr_array_add (w->group_grids, grid);
    }
  gtk_widget_show_all (w->groups_box);
}

/* The home view's tiles in keyboard order: "Đã ghim", "Mở gần đây", then the folders or the groups' grids. */
static void
home_rows (LnWindow *w)
{
  g_ptr_array_set_size (w->rows, 0);
  w->selected = -1;
  if (gtk_widget_get_visible (w->pinned_box))
    rows_from (w, w->pinned_grid, 0);
  if (gtk_widget_get_visible (w->recent_box))
    rows_from (w, w->recent_grid, 1);
  if (folder_tiles_mode (w))
    rows_from (w, w->folder_grid, 2);
  else
    for (guint i = 0; i < w->group_grids->len; i++)
      rows_from (w, w->group_grids->pdata[i], 2 + (int) i);
  for (guint i = 0; i < w->rows->len; i++)
    set_class (w->rows->pdata[i], "selected", FALSE);
}

/* The sidebar's group at INDEX of its buttons: "Mở gần đây", every app by name, or a group's title and apps. */
static void
choose (LnWindow *w, int index)
{
  int group;

  w->chosen = index;
  group = chosen_group (w);
  for (guint i = 0; i < w->sidebar_buttons->len; i++)
    set_class (w->sidebar_buttons->pdata[i], "selected", (int) i == w->chosen);
  /* The same group again with its tiles where they were (each opening comes here): nothing to build. Laying out every
   * app's tile again took 100-200 ms an opening on a machine without a GPU (start-group = all). */
  if (group == w->groups_shown && group != GROUP_NONE)
    {
      update_recent_visible (w);
      return;
    }
  if (group >= 0 && w->groups != NULL && (guint) group < w->groups->len)
    {
      g_autoptr (GPtrArray) one = g_ptr_array_new ();

      g_ptr_array_add (one, w->groups->pdata[group]);
      fill_groups (w, one, FALSE);
    }
  else if (group == GROUP_ALL && w->all != NULL)
    fill_groups (w, w->all, FALSE);
  else if (group == GROUP_PINNED && has_pinned (w))
    fill_groups (w, w->pinned, FALSE);
  else
    clear_groups (w);
  if (group >= 0 || (group == GROUP_ALL && w->all != NULL) || group == GROUP_PINNED)
    w->groups_shown = group;
  update_recent_visible (w);
}

static void clear_search (LnWindow *w);

static void
on_group_clicked (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;

  /* A group chosen while searching: the search is over. */
  if (w->view == LN_VIEW_SEARCH)
    clear_search (w);
  for (guint i = 0; i < w->sidebar_buttons->len; i++)
    if (w->sidebar_buttons->pdata[i] == (gpointer) button)
      {
        choose (w, (int) i);
        home_rows (w);
        scroll_top (w);
        return;
      }
}

/* A group's icon: ICON when the theme has it (or a file), else a folder. */
static GtkWidget *
group_icon_new (const char *icon)
{
  if (icon == NULL || (!g_path_is_absolute (icon) && !gtk_icon_theme_has_icon (gtk_icon_theme_get_default (), icon)))
    icon = "folder";
  return styled (icon_new (icon, GROUP_ICON), "caramos-ln-group-icon");
}

/* A button of the sidebar: NAME, after ICON with group-icons (launcher-3). */
static void
sidebar_add (LnWindow *w, const char *name, const char *icon, int group)
{
  GtkWidget *button, *label;

  if (w->settings.group_icons)
    {
      GtkWidget *box = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 10), "caramos-ln-group-box");

      button = styled (gtk_button_new (), "caramos-ln-group");
      ln_button_first_click (button);
      label = gtk_label_new (name);
      gtk_box_pack_start (GTK_BOX (box), group_icon_new (icon), FALSE, FALSE, 0);
      gtk_box_pack_start (GTK_BOX (box), label, TRUE, TRUE, 0);
      gtk_container_add (GTK_CONTAINER (button), box);
    }
  else
    {
      button = styled (gtk_button_new_with_label (name), "caramos-ln-group");
      ln_button_first_click (button);
      label = gtk_bin_get_child (GTK_BIN (button));
    }
  gtk_widget_set_can_focus (button, FALSE);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  if (GTK_IS_LABEL (label))
    {
      gtk_label_set_xalign (GTK_LABEL (label), 0);
      gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
    }
  g_object_set_data (G_OBJECT (button), "ln-group", GINT_TO_POINTER (group + 1));
  g_signal_connect (button, "clicked", G_CALLBACK (on_group_clicked), w);
  gtk_box_pack_start (GTK_BOX (w->sidebar), button, FALSE, FALSE, 0);
  g_ptr_array_add (w->sidebar_buttons, button);
}

static void
build_home (LnWindow *w)
{
  if (w->model == NULL)
    return;
  if (w->groups == NULL)
    w->groups = ln_groups_arrange (w->model, w->settings.groups);
  if (folder_tiles_mode (w))
    {
      g_autoptr (GPtrArray) tiles = g_ptr_array_new ();

      if (w->folder_tiles == NULL)
        {
          w->folder_tiles = g_ptr_array_new_with_free_func (g_object_unref);
          for (guint i = 0; i < w->model->folders->len; i++)
            g_ptr_array_add (w->folder_tiles, folder_tile_new (w, w->model->folders->pdata[i]));
        }
      g_ptr_array_extend (tiles, w->folder_tiles, NULL, NULL);
      fill_grid (w, w->folder_grid, tiles);
    }
  else if (sidebar_mode (w))
    {
      clear_container (w->sidebar);
      g_ptr_array_set_size (w->sidebar_buttons, 0);
      /* "Đã ghim" (launcher-6): the pinned apps head the column, as launcher.js. */
      read_pinned (w);
      if (has_pinned (w))
        sidebar_add (w, _("Pinned"), "view-pin-symbolic", GROUP_PINNED);
      /* start-group = all: every app heads the column, as Cinnamon's menu opens on it (launcher-3). */
      if (w->settings.start_group == LN_START_ALL)
        {
          if (w->all == NULL)
            w->all = ln_groups_arrange (w->model, LN_GROUPS_FLAT);
          sidebar_add (w, _("All applications"), "applications-other", GROUP_ALL);
        }
      if (w->settings.show_recent)
        sidebar_add (w, _("Recently opened"), "document-open-recent", GROUP_RECENT);
      for (guint i = 0; i < w->groups->len; i++)
        {
          LnFolder *group = w->groups->pdata[i];

          sidebar_add (w, group->name, group->icon, (int) i);
        }
      gtk_widget_show_all (w->sidebar);
    }
  else
    fill_groups (w, w->groups, TRUE);
  fill_pinned (w);
  g_clear_pointer (&w->recent_key, g_free);
  fill_recent (w);
  update_recent_visible (w);
  w->home_built = TRUE;
}

static void
set_view_home (LnWindow *w)
{
  if (!w->home_built)
    build_home (w);
  else
    fill_recent (w);
  w->view = LN_VIEW_HOME;
  if (sidebar_mode (w))
    {
      /* The chosen group again: the search took its tiles. */
      choose (w, w->chosen);
      gtk_widget_show (w->sidebar_scroll);
    }
  home_rows (w);
  show_only (w, w->home);
  scroll_top (w);
}

static void
set_view_folder (LnWindow *w, LnFolder *folder)
{
  g_autoptr (GPtrArray) tiles = g_ptr_array_new ();

  for (guint i = 0; i < folder->apps->len; i++)
    g_ptr_array_add (tiles, cached_tile (w, w->app_tiles, folder->apps->pdata[i]));
  fill_grid (w, w->folder_apps, tiles);
  w->groups_shown = GROUP_NONE; /* it may have taken some of their tiles */
  gtk_label_set_text (GTK_LABEL (w->folder_title), folder->name);
  w->view = LN_VIEW_FOLDER;
  g_ptr_array_set_size (w->rows, 0);
  w->selected = -1;
  rows_from (w, w->folder_apps, 0);
  for (guint i = 0; i < w->rows->len; i++)
    set_class (w->rows->pdata[i], "selected", FALSE);
  show_only (w, w->folder);
  scroll_top (w);
}

/* The files found (ln-files.h) under "Tệp", after the apps: as many to a row as the apps. */
static void
fill_files (LnWindow *w)
{
  GPtrArray *found = ln_files_get_found (w->files);
  g_autoptr (GPtrArray) tiles = g_ptr_array_new ();

  clear_container (w->files_grid);
  g_ptr_array_set_size (w->file_tiles, 0);
  for (guint i = 0; i < found->len; i++)
    {
      LnFile *file = found->pdata[i];
      GtkWidget *icon = NULL, *tile;

      if (w->layout.icon > 0)
        {
          g_autoptr (GIcon) gicon = ln_file_icon (file);

          icon = styled (gtk_image_new_from_gicon (gicon, GTK_ICON_SIZE_DIALOG), "caramos-ln-icon");
          gtk_image_set_pixel_size (GTK_IMAGE (icon), w->layout.icon);
        }
      tile = tile_new (w, icon, file->name);
      set_class (tile, "caramos-ln-file", TRUE);
      gtk_widget_set_tooltip_text (tile, file->name);
      g_object_set_data_full (G_OBJECT (tile), "ln-uri", g_strdup (file->uri), g_free);
      g_ptr_array_add (w->file_tiles, tile);
      g_ptr_array_add (tiles, tile);
    }
  fill_grid (w, w->files_grid, tiles);
  gtk_widget_set_visible (w->files_title, found->len > 0);
  gtk_widget_set_visible (w->files_grid, found->len > 0);
}

/* The search view's tiles in keyboard order: the apps, the App Center's, the files. */
static void
search_rows (LnWindow *w)
{
  g_ptr_array_set_size (w->rows, 0);
  rows_from (w, w->search_grid, 0);
  rows_from (w, w->suggest_grid, 1);
  rows_from (w, w->files_grid, 2);
  for (guint i = 0; i < w->rows->len; i++)
    set_class (w->rows->pdata[i], "selected", FALSE);
}

static void
set_view_search (LnWindow *w, const char *query)
{
  gboolean strong = FALSE;
  g_autoptr (GPtrArray) found = ln_model_search (w->model, query);
  g_autoptr (GPtrArray) suggested = ln_appcenter_suggest (w->model, query, &strong);
  g_autoptr (GPtrArray) tiles = g_ptr_array_new ();
  g_autoptr (GPtrArray) suggest_tiles = g_ptr_array_new ();

  g_free (w->searched);
  w->searched = g_strdup (query);
  if (strong)
    ln_appcenter_drop_weak (found, query);
  for (guint i = 0; i < found->len; i++)
    g_ptr_array_add (tiles, cached_tile (w, w->app_tiles, found->pdata[i]));
  fill_grid (w, w->search_grid, tiles);
  /* The suggestions last for the process: their tiles are cached as the apps' are. */
  for (guint i = 0; i < suggested->len; i++)
    g_ptr_array_add (suggest_tiles, cached_tile (w, w->app_tiles, suggested->pdata[i]));
  fill_grid (w, w->suggest_grid, suggest_tiles);
  /* The files of the home folder: those found for this query already, else none until typing pauses. */
  ln_files_search (w->files, query);
  fill_files (w);
  w->groups_shown = GROUP_NONE; /* it may have taken some of their tiles */
  gtk_widget_set_visible (w->empty, found->len == 0 && w->file_tiles->len == 0);
  gtk_widget_set_visible (w->search_grid, found->len > 0);
  gtk_widget_set_visible (w->suggest_title, suggested->len > 0);
  gtk_widget_set_visible (w->suggest_grid, suggested->len > 0);
  w->view = LN_VIEW_SEARCH;
  /* A search is one list of every app that matches, whatever the groups: no group of the sidebar is chosen. */
  for (guint i = 0; i < w->sidebar_buttons->len; i++)
    set_class (w->sidebar_buttons->pdata[i], "selected", FALSE);
  w->selected = -1;
  search_rows (w);
  show_only (w, w->search);
  scroll_top (w);
  select_tile (w, 0);
}

/* Files found for the search shown: the "Tệp" section added or refreshed, the apps and the choice as they are. Not
 * for another query (the walk of an old one never reports: ln-files.h). */
static char *query_now (LnWindow *w);

static void
on_files_found (GPtrArray *items, gboolean done, gpointer data)
{
  LnWindow *w = data;
  g_autofree char *query = NULL;
  g_autofree char *chosen_uri = NULL;
  int chosen = w->selected;
  gboolean had_rows = w->rows->len > 0;

  if (w->view != LN_VIEW_SEARCH)
    return;
  query = query_now (w);
  if (!ln_files_is_for (w->files, query))
    return;
  /* A file chosen with the keys: the files are sorted again as the walk goes, so it is found again by its URI. The
   * first tile chosen by the search itself stays the first, the best match. */
  if (w->picked && chosen >= 0 && chosen < (int) w->rows->len)
    chosen_uri = g_strdup (g_object_get_data (G_OBJECT (w->rows->pdata[chosen]), "ln-uri"));
  fill_files (w);
  gtk_widget_set_visible (w->empty, !gtk_widget_get_visible (w->search_grid) && w->file_tiles->len == 0);
  search_rows (w);
  /* The apps keep their places (the files come after them), so the choice stays where it was; the first tile when
   * there was none to choose. */
  w->selected = -1;
  for (guint i = 0; chosen_uri != NULL && i < w->rows->len; i++)
    if (g_strcmp0 (g_object_get_data (G_OBJECT (w->rows->pdata[i]), "ln-uri"), chosen_uri) == 0)
      {
        select_tile (w, (int) i);
        return;
      }
  if (chosen >= 0 && w->rows->len > 0)
    select_tile (w, MIN (chosen, (int) w->rows->len - 1));
  else if (!had_rows)
    select_tile (w, 0);
}

/* ---- search, with Vietnamese typing ---- */

/* Lotus holds the word being typed as preedit: drawn in the box but not its text until a space or Enter. The search
 * reads both, so it finds as the word is typed. */
static char *
query_now (LnWindow *w)
{
  char *query = g_strconcat (gtk_entry_get_text (GTK_ENTRY (w->entry)), w->preedit != NULL ? w->preedit : "", NULL);

  return g_strstrip (query);
}

void
ln_window_flush_search (LnWindow *w)
{
  g_autofree char *query = NULL;

  g_clear_handle_id (&w->search_id, g_source_remove);
  query = query_now (w);
  /* Lotus gives the word it held (preedit) to the box: the same search. Drawn again, its list would lose the app the
   * first arrow key chose, and the menu that the Menu key opened. */
  if (w->view == LN_VIEW_SEARCH && g_strcmp0 (query, w->searched) == 0)
    return;
  w->picked = FALSE;
  if (w->model == NULL)
    return;
  if (query[0] != '\0')
    set_view_search (w, query);
  else
    {
      ln_files_stop (w->files);
      if (w->view == LN_VIEW_SEARCH)
        set_view_home (w);
    }
}

static gboolean
search_idle (gpointer data)
{
  LnWindow *w = data;

  w->search_id = 0;
  ln_window_flush_search (w);
  return G_SOURCE_REMOVE;
}

static void
queue_search (LnWindow *w)
{
  if (w->search_id == 0)
    w->search_id = g_idle_add (search_idle, w);
}

static void
update_hint (LnWindow *w)
{
  gtk_widget_set_visible (w->hint, gtk_entry_get_text (GTK_ENTRY (w->entry))[0] == '\0'
                                       && (w->preedit == NULL || w->preedit[0] == '\0'));
}

static void
on_changed (GtkEditable *editable, gpointer user_data)
{
  update_hint (user_data);
  queue_search (user_data);
}

static void
on_preedit (GtkEntry *entry, const char *preedit, gpointer user_data)
{
  LnWindow *w = user_data;

  if (g_strcmp0 (preedit, w->preedit) == 0)
    return;
  g_free (w->preedit);
  w->preedit = g_strdup (preedit);
  update_hint (w);
  queue_search (w);
}

static void
clear_search (LnWindow *w)
{
  gtk_entry_reset_im_context (GTK_ENTRY (w->entry));
  g_clear_pointer (&w->preedit, g_free);
  gtk_entry_set_text (GTK_ENTRY (w->entry), "");
  update_hint (w);
  ln_window_flush_search (w);
}

/* ---- opening apps ---- */

static void
remember (LnWindow *w, const LnApp *app)
{
  GPtrArray *next;

  if (ln_app_is_suggestion (app))
    return; /* not on this computer yet */
  next = ln_recent_push (w->recent != NULL ? w->recent : w->seed, app->id, RECENT_KEEP);

  g_clear_pointer (&w->recent, g_ptr_array_unref);
  w->recent = next;
  ln_recent_write_async (w->recent);
}

static void
on_app_ended (GPid pid, gint status, gpointer data)
{
  g_spawn_close_pid (pid);
}

static void
on_app_started (GDesktopAppInfo *info, GPid pid, gpointer data)
{
  g_child_watch_add (pid, on_app_ended, NULL);
}

static void
start (LnWindow *w, const LnApp *app)
{
  g_autoptr (GError) error = NULL;

  remember (w, app);
  if (w->launch_hook != NULL)
    {
      w->launch_hook (app, w->launch_hook_data);
      return;
    }
  if (ln_app_is_suggestion (app))
    {
      ln_appcenter_open (app);
      return;
    }
  {
    g_autoptr (GDesktopAppInfo) info = g_desktop_app_info_new_from_filename (app->path);
    g_autoptr (GdkAppLaunchContext) context = NULL;

    if (info == NULL)
      {
        g_warning ("launcher: %s cannot be started", app->path);
        return;
      }
    context = gdk_display_get_app_launch_context (gtk_widget_get_display (w->window));
    gdk_app_launch_context_set_timestamp (context, gtk_get_current_event_time ());
    /* As Xfce's own menu does, the app stays a child of the panel. g_app_info_launch starts it through a process that
     * ends at once, and pkexec refuses to work for a program that has lost its parent: Software Sources and the other
     * tools whose entry says "Exec=pkexec ..." did not open, and nobody was told. */
    if (!g_desktop_app_info_launch_uris_as_manager (info, NULL, G_APP_LAUNCH_CONTEXT (context),
                                                    G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD, NULL, NULL,
                                                    on_app_started, NULL, &error))
      g_warning ("launcher: %s: %s", app->id, error->message);
  }
}

static void
launch (LnWindow *w, const LnApp *app)
{
  ln_window_hide (w);
  start (w, app);
}

/* Launchpad started an app (it closed itself already): remembered for "Mở gần đây" as the bubble's are. */
static void
pad_launch (const LnApp *app, gpointer data)
{
  start (data, app);
}

static void
pad_open_changed (gboolean open, gpointer data)
{
  LnWindow *w = data;

  if (w->open_changed != NULL)
    w->open_changed (open, w->open_changed_data);
}

static void
activate (LnWindow *w, GtkWidget *tile)
{
  LnApp *app = g_object_get_data (G_OBJECT (tile), "ln-app");
  LnFolder *folder = g_object_get_data (G_OBJECT (tile), "ln-folder");
  const char *uri = g_object_get_data (G_OBJECT (tile), "ln-uri");

  if (folder != NULL)
    set_view_folder (w, folder);
  else if (app != NULL)
    launch (w, app);
  else if (uri != NULL)
    {
      g_autofree char *keep = g_strdup (uri);

      ln_window_hide (w);
      ln_files_open (w->window, keep);
    }
}

gboolean
ln_window_is_pinned (LnWindow *w, const char *id)
{
  LnFolder *group;

  read_pinned (w);
  if (!has_pinned (w))
    return FALSE;
  group = w->pinned->pdata[0];
  for (guint i = 0; i < group->apps->len; i++)
    if (g_str_equal (((LnApp *) group->apps->pdata[i])->id, id))
      return TRUE;
  return FALSE;
}

void
ln_window_toggle_pin (LnWindow *w, const char *id)
{
  g_autofree char *app = g_strdup (id); /* the tile it comes from goes */
  g_auto (GStrv) before = NULL, after = NULL;
  g_autoptr (GError) error = NULL;

  read_pinned (w);
  before = ln_pins_read ();
  if (before == NULL)
    {
      /* The first change: the list as it shows. */
      GPtrArray *apps = has_pinned (w) ? ((LnFolder *) w->pinned->pdata[0])->apps : NULL;
      GPtrArray *ids = g_ptr_array_new ();

      for (guint i = 0; apps != NULL && i < apps->len; i++)
        g_ptr_array_add (ids, g_strdup (((LnApp *) apps->pdata[i])->id));
      g_ptr_array_add (ids, NULL);
      before = (char **) g_ptr_array_free (ids, FALSE);
    }
  after = ln_pins_toggle ((const char *const *) before, app);
  if (!ln_pins_write ((const char *const *) after, &error))
    {
      g_warning ("launcher: %s", error->message);
      return;
    }
  g_clear_pointer (&w->pinned, g_ptr_array_unref);
  if (w->groups_shown == GROUP_PINNED)
    w->groups_shown = GROUP_NONE;
  w->home_built = FALSE; /* the next home view has the new list, the groups' column maybe one group more */
  if (w->view == LN_VIEW_HOME)
    set_view_home (w);
}

static void
on_pin_clicked (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;
  g_autofree char *id = g_strdup (g_object_get_data (G_OBJECT (button), "ln-id"));

  close_menu (w);
  ln_window_toggle_pin (w, id);
}

/* The small menu goes, with the click on it still under way (its button is kept until that is over). */
static void
close_menu (LnWindow *w)
{
  GtkWidget *menu = w->menu;

  if (menu == NULL)
    return;
  w->menu = NULL;
  gtk_style_context_remove_class (gtk_widget_get_style_context (w->window), "menu-open");
  gtk_widget_hide (menu);
  gtk_popover_set_relative_to (GTK_POPOVER (menu), NULL);
  g_object_unref (menu);
}

/* An empty menu of the tile or button OF, over the bubble (as launcher.js, _openMenu); show_menu puts it in its place.
 * A press anywhere else closes it. It belongs to the bubble: GTK hides a popover of a tile in the scrolled list whose
 * middle lies outside the list, so an app in the last column had none (VM 24/12). */
static GtkWidget *
open_menu (LnWindow *w, GtkWidget *of)
{
  /* The box is what one sees: the popover around it, with its arrow, has no colour (launcher.css). */
  GtkWidget *box = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ln-menu-box");

  close_menu (w);
  w->menu_chosen = -1;
  w->menu = g_object_ref_sink (styled (gtk_popover_new (w->card), "caramos-ln-menu"));
  w->menu_of = of;
  gtk_popover_set_position (GTK_POPOVER (w->menu), GTK_POS_BOTTOM);
  gtk_popover_set_modal (GTK_POPOVER (w->menu), FALSE); /* the search box keeps the keyboard */
  gtk_container_add (GTK_CONTAINER (w->menu), box);
  /* No tile lights up under the pointer while a menu is open: when the power question takes the place of the taller
   * power menu, the pointer is over a tile beside it, and its light looked like an empty box stuck to the question. */
  gtk_style_context_add_class (gtk_widget_get_style_context (w->window), "menu-open");
  return box;
}

/* An entry at the end of MENU: ICON (a theme's name, a file, or NULL) and LABEL. */
static GtkWidget *
menu_item (LnWindow *w, GtkWidget *menu, const char *icon, const char *label, GCallback clicked)
{
  GtkWidget *button = styled (gtk_button_new (), "caramos-ln-menu-item");
  GtkWidget *row = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 10);

  if (icon != NULL)
    {
      GtkWidget *image;

      if (g_path_is_absolute (icon))
        {
          g_autoptr (GFile) file = g_file_new_for_path (icon);
          g_autoptr (GIcon) gicon = g_file_icon_new (file);

          image = gtk_image_new_from_gicon (gicon, GTK_ICON_SIZE_MENU);
        }
      else
        image = gtk_image_new_from_icon_name (icon, GTK_ICON_SIZE_MENU);
      gtk_image_set_pixel_size (GTK_IMAGE (image), 16);
      gtk_box_pack_start (GTK_BOX (row), image, FALSE, FALSE, 0);
    }
  gtk_box_pack_start (GTK_BOX (row), gtk_label_new (label), FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), row);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  gtk_widget_set_can_focus (button, FALSE);
  g_signal_connect (button, "clicked", clicked, w);
  gtk_box_pack_start (GTK_BOX (menu), button, FALSE, FALSE, 0);
  return button;
}

/* Shows the menu with its top left corner at X, Y of its tile or button OF (RIGHT: the top right one), kept MENU_EDGE
 * inside the bubble. GTK centres a popover under the spot it points to, an arrow's height below it. */
static void
show_menu (LnWindow *w, GtkWidget *of, int x, int y, gboolean right)
{
  GtkWidget *box = gtk_bin_get_child (GTK_BIN (w->menu));
  GdkRectangle at = { 0, 0, 1, 1 };
  int width, height;

  gtk_widget_show_all (box);
  gtk_widget_get_preferred_width (box, NULL, &width); /* the popover, still hidden, has none */
  gtk_widget_get_preferred_height (box, NULL, &height);
  gtk_widget_translate_coordinates (of, w->card, x, y, &x, &y);
  if (right)
    x -= width;
  x = MAX (MENU_EDGE, MIN (x, gtk_widget_get_allocated_width (w->card) - MENU_EDGE - width));
  y = MAX (MENU_EDGE, MIN (y, gtk_widget_get_allocated_height (w->card) - MENU_EDGE - height));
  at.x = x + width / 2;
  at.y = y - MENU_ARROW;
  gtk_popover_set_pointing_to (GTK_POPOVER (w->menu), &at);
  gtk_widget_show (w->menu);
}

static void run_command (LnWindow *w, const char *const *argv);

/* The launcher closes, so that the new icon on the desktop can be seen; one that could not be written (a full disk, a
 * folder that cannot be written) is told in a notification. */
static void
on_desktop_clicked (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;
  g_autofree char *path = g_strdup (g_object_get_data (G_OBJECT (button), "ln-path"));
  g_autoptr (GError) error = NULL;

  close_menu (w);
  if (ln_desktop_add (path, &error))
    {
      ln_window_hide (w);
      return;
    }
  g_message ("launcher: %s", error->message);
  {
    const char *argv[] = { LN_DESKTOP_FAILED, ln_desktop_failed_reason (error), NULL };

    run_command (w, argv);
  }
}

/* The launcher closes, then ARGV runs. */
static void
run_command (LnWindow *w, const char *const *argv)
{
  g_autoptr (GError) error = NULL;

  ln_window_hide (w);
  if (w->command_hook != NULL && w->command_hook (argv, w->command_hook_data))
    return;
  if (!g_spawn_async (NULL, (char **) argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, &error))
    g_warning ("launcher: %s: %s", argv[0], error->message);
}

static void
on_remove_clicked (GtkButton *button, gpointer user_data)
{
  g_autofree char *path = g_strdup (g_object_get_data (G_OBJECT (button), "ln-path"));
  const char *argv[] = { LN_REMOVE_APPLICATION, path, NULL };

  run_command (user_data, argv);
}

/* A right click on TILE's app: "Unpin" or "Pin to the top" where CaramOS Looks gives pins, "Add to the desktop" unless
 * its icon is there, and "Uninstall" (as launcher.js, _appItems). */
static void
open_app_menu (LnWindow *w, GtkWidget *tile, int x, int y)
{
  LnApp *app = g_object_get_data (G_OBJECT (tile), "ln-app");
  g_autofree char *icon = NULL, *remove = g_find_program_in_path (LN_REMOVE_APPLICATION);
  gboolean pins = w->settings.pins[0] != '\0';
  GtkWidget *menu, *item;

  close_menu (w);
  if (app == NULL || ln_model_lookup (w->model, app->id) == NULL)
    return;
  icon = ln_desktop_icon (app->path);
  if (!pins && icon == NULL && (remove == NULL || app->path == NULL))
    return;
  ln_entry_take_word (GTK_ENTRY (w->entry), &w->preedit);
  menu = open_menu (w, tile);
  if (pins)
    {
      item = menu_item (w, menu, NULL, ln_window_is_pinned (w, app->id) ? _("Unpin") : _("Pin to the top"),
                        G_CALLBACK (on_pin_clicked));
      g_object_set_data_full (G_OBJECT (item), "ln-id", g_strdup (app->id), g_free);
    }
  if (icon != NULL)
    {
      item = menu_item (w, menu, NULL, _("Add to the desktop"), G_CALLBACK (on_desktop_clicked));
      g_object_set_data_full (G_OBJECT (item), "ln-path", g_strdup (app->path), g_free);
    }
  if (remove != NULL && app->path != NULL)
    {
      item = menu_item (w, menu, NULL, _("Uninstall"), G_CALLBACK (on_remove_clicked));
      g_object_set_data_full (G_OBJECT (item), "ln-path", g_strdup (app->path), g_free);
    }
  show_menu (w, tile, x, y, FALSE);
}

static gboolean
on_tile_press (GtkWidget *tile, GdkEventButton *event, gpointer user_data)
{
  if (event->type == GDK_BUTTON_PRESS && event->button == GDK_BUTTON_SECONDARY)
    {
      open_app_menu (user_data, tile, (int) event->x, (int) event->y);
      return TRUE;
    }
  return FALSE;
}

static void
on_tile_clicked (GtkButton *button, gpointer user_data)
{
  activate (user_data, GTK_WIDGET (button));
}

static void
on_back (GtkButton *button, gpointer user_data)
{
  set_view_home (user_data);
}

/* ---- keyboard ---- */

/* The keys while the small menu is open (Minor 1 of start-menu-review): Up and Down choose one of its entries, Enter runs
 * it; Esc is the window's. Any other key closes it first, so that the keys never act on the tiles behind it. */
static gboolean
menu_key (LnWindow *w, guint keyval)
{
  g_autoptr (GList) children = gtk_container_get_children (GTK_CONTAINER (gtk_bin_get_child (GTK_BIN (w->menu))));
  g_autoptr (GPtrArray) items = g_ptr_array_new ();
  int step = 0;

  for (GList *l = children; l != NULL; l = l->next)
    if (GTK_IS_BUTTON (l->data) && gtk_widget_is_sensitive (l->data))
      g_ptr_array_add (items, l->data);
  if ((keyval >= GDK_KEY_Shift_L && keyval <= GDK_KEY_Hyper_R) || keyval == GDK_KEY_ISO_Level3_Shift
      || keyval == GDK_KEY_ISO_Next_Group || keyval == GDK_KEY_ISO_Prev_Group)
    return TRUE; /* a modifier alone (Ctrl+Shift switches the input method) leaves the menu as it is */
  switch (keyval)
    {
    case GDK_KEY_Escape:
      return FALSE;
    case GDK_KEY_Down:
    case GDK_KEY_KP_Down:
      step = 1;
      break;
    case GDK_KEY_Up:
    case GDK_KEY_KP_Up:
      step = -1;
      break;
    case GDK_KEY_Return:
    case GDK_KEY_KP_Enter:
    case GDK_KEY_ISO_Enter:
      if (w->menu_chosen >= 0 && w->menu_chosen < (int) items->len)
        gtk_button_clicked (items->pdata[w->menu_chosen]);
      else
        close_menu (w);
      return TRUE;
    default:
      close_menu (w);
      return TRUE;
    }
  if (items->len == 0)
    return TRUE;
  if (w->menu_chosen >= 0 && w->menu_chosen < (int) items->len)
    gtk_widget_unset_state_flags (items->pdata[w->menu_chosen], GTK_STATE_FLAG_PRELIGHT);
  w->menu_chosen = w->menu_chosen < 0 ? (step > 0 ? 0 : (int) items->len - 1)
                                      : (w->menu_chosen + step + (int) items->len) % (int) items->len;
  gtk_widget_set_state_flags (items->pdata[w->menu_chosen], GTK_STATE_FLAG_PRELIGHT, FALSE);
  return TRUE;
}

static gboolean
on_key_press (GtkWidget *widget, GdkEventKey *event, gpointer user_data)
{
  LnWindow *w = user_data;
  guint mods = event->state & gtk_accelerator_get_default_mod_mask ();
  int n, move = 0;
  gboolean typing;

  if ((w->menu != NULL && menu_key (w, event->keyval)) || ln_zoom_key (w->zoom, event))
    return TRUE;
  if (w->search_id != 0 && ln_files_key_chooses (event->keyval))
    ln_window_flush_search (w);
  n = w->rows->len;
  switch (event->keyval)
    {
    case GDK_KEY_Menu:
      if (w->selected >= 0 && w->selected < n)
        {
          GtkWidget *tile = w->rows->pdata[w->selected];

          open_app_menu (w, tile, gtk_widget_get_allocated_width (tile) / 2, gtk_widget_get_allocated_height (tile) / 2);
        }
      return TRUE;
    case GDK_KEY_Escape:
      if (w->menu != NULL && g_object_get_data (G_OBJECT (w->menu), "ln-question") != NULL)
        {
          /* Back from "Shut down now?" to the entries it came from; a second Esc closes those. */
          close_menu (w);
          on_power_button (GTK_BUTTON (w->power_button), w);
        }
      else if (w->menu != NULL)
        close_menu (w);
      else if (power_asking (w))
        power_ask (w, -1);
      else if (gtk_entry_get_text (GTK_ENTRY (w->entry))[0] != '\0' || (w->preedit != NULL && w->preedit[0] != '\0'))
        clear_search (w);
      else if (w->view == LN_VIEW_FOLDER)
        set_view_home (w);
      else
        ln_window_hide (w);
      return TRUE;
    case GDK_KEY_F1:
      /* The Start menu's shortcut (Super alone sends Alt+F1, caramos-super-key): while the launcher holds the
       * keyboard the session does not see it, so the launcher closes itself. */
      if (mods == GDK_MOD1_MASK)
        {
          ln_window_hide (w);
          return TRUE;
        }
      return FALSE;
    case GDK_KEY_Super_L:
    case GDK_KEY_Super_R:
      return TRUE;
    case GDK_KEY_Tab:
    case GDK_KEY_ISO_Left_Tab:
    case GDK_KEY_KP_Tab:
      /* Between the search box and the grid: the first tile, or back to typing. */
      select_tile (w, w->selected < 0 ? 0 : -1);
      w->picked = w->selected >= 0;
      return TRUE;
    case GDK_KEY_Right:
    case GDK_KEY_KP_Right:
      move = 1;
      break;
    case GDK_KEY_Left:
    case GDK_KEY_KP_Left:
      move = -1;
      break;
    case GDK_KEY_Down:
    case GDK_KEY_KP_Down:
      move = LN_COLS;
      break;
    case GDK_KEY_Up:
    case GDK_KEY_KP_Up:
      move = -LN_COLS;
      break;
    case GDK_KEY_Return:
    case GDK_KEY_KP_Enter:
    case GDK_KEY_ISO_Enter:
      {
        int pick = w->selected >= 0 ? w->selected : w->view == LN_VIEW_SEARCH ? 0 : -1;

        if (pick >= 0 && pick < n)
          {
            activate (w, w->rows->pdata[pick]);
            return TRUE;
          }
        return FALSE;
      }
    case GDK_KEY_BackSpace:
      /* Back out of a folder when there is nothing to delete. */
      if (w->view == LN_VIEW_FOLDER && gtk_entry_get_text (GTK_ENTRY (w->entry))[0] == '\0'
          && (w->preedit == NULL || w->preedit[0] == '\0'))
        {
          set_view_home (w);
          return TRUE;
        }
      return FALSE;
    default:
      return FALSE;
    }
  /* Left and right move the caret while there is text to search; the grid takes them once a tile is chosen. */
  typing = (move == 1 || move == -1) && w->selected < 0 && gtk_entry_get_text (GTK_ENTRY (w->entry))[0] != '\0';
  if (n == 0 || typing)
    return FALSE;
  /* The first key only chooses the first tile; then the keys move through the grids. */
  w->picked = TRUE;
  if (w->selected < 0)
    select_tile (w, 0);
  else if (move == 1 || move == -1)
    select_tile (w, CLAMP (w->selected + move, 0, n - 1));
  else
    {
      int next = row_step (w, move > 0);

      if (next >= 0)
        select_tile (w, next);
    }
  return TRUE;
}

/* ---- power-buttons (launcher-3) ---- */

/* What POWER runs: Whisker's commands for them. Shutting down, restarting and logging out ask first, as Cinnamon's
 * menu does with its own dialog (xfce4-session-logout asks nothing when it is told what to do); the rest does not. */
static const char *const *
power_argv (Power power)
{
  static const char *const shut_down[] = { "xfce4-session-logout", "--halt", NULL };
  static const char *const log_out[] = { "xfce4-session-logout", "--logout", NULL };
  static const char *const lock[] = { "xflock4", NULL };
  static const char *const restart[] = { "xfce4-session-logout", "--reboot", NULL };
  static const char *const sleep[] = { "xfce4-session-logout", "--suspend", NULL };

  switch (power)
    {
    case POWER_SHUT_DOWN:
      return shut_down;
    case POWER_LOG_OUT:
      return log_out;
    case POWER_RESTART:
      return restart;
    case POWER_SLEEP:
      return sleep;
    default:
      return lock;
    }
}

static void
power_run (LnWindow *w, Power power)
{
  run_command (w, power_argv (power));
}

static const char *
power_question (Power power)
{
  return power == POWER_SHUT_DOWN ? _("Shut down now?") : power == POWER_RESTART ? _("Restart now?") : _("Log out now?");
}

static const char *
power_name (Power power)
{
  return power == POWER_SHUT_DOWN ? _("Shut down") : power == POWER_RESTART ? _("Restart") : _("Log out");
}

/* The row asks "Tắt máy?" or "Đăng xuất?" for POWER (shut down or log out), or shows its buttons again (-1). */
static void
power_ask (LnWindow *w, int power)
{
  if (power != POWER_SHUT_DOWN && power != POWER_LOG_OUT)
    {
      gtk_stack_set_visible_child_name (GTK_STACK (w->power_stack), "buttons");
      return;
    }
  w->power_asked = power;
  gtk_label_set_text (GTK_LABEL (w->power_question), power_question (power));
  gtk_button_set_label (GTK_BUTTON (w->power_yes), power_name (power));
  gtk_stack_set_visible_child_name (GTK_STACK (w->power_stack), "question");
}

static gboolean
power_asking (LnWindow *w)
{
  return w->power != NULL && gtk_widget_get_visible (w->power)
         && g_strcmp0 (gtk_stack_get_visible_child_name (GTK_STACK (w->power_stack)), "question") == 0;
}

static void
on_power_clicked (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;
  Power power = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (button), "ln-power"));

  if (power == POWER_LOCK)
    power_run (w, power);
  else
    power_ask (w, power);
}

static void
on_power_yes (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;

  power_ask (w, -1);
  power_run (w, w->power_asked);
}

static void
on_power_no (GtkButton *button, gpointer user_data)
{
  power_ask (user_data, -1);
}

/* A button of the row: an icon and its name. */
static GtkWidget *
power_button_new (LnWindow *w, const char *icon, const char *name, Power power)
{
  GtkWidget *button = styled (gtk_button_new (), "caramos-ln-power-button");
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
  GtkWidget *image = gtk_image_new_from_icon_name (icon, GTK_ICON_SIZE_BUTTON);

  gtk_image_set_pixel_size (GTK_IMAGE (image), 16);
  gtk_box_pack_start (GTK_BOX (box), image, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), gtk_label_new (name), FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  gtk_widget_set_can_focus (button, FALSE);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  g_object_set_data (G_OBJECT (button), "ln-power", GINT_TO_POINTER (power));
  g_signal_connect (button, "clicked", G_CALLBACK (on_power_clicked), w);
  return button;
}

/* The row under the apps: Tắt máy, Đăng xuất, Khóa; or the question and its two buttons. Hidden until
 * power-buttons. */
static GtkWidget *
power_row_new (LnWindow *w)
{
  GtkWidget *row = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ln-power");
  GtkWidget *buttons = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 4);
  GtkWidget *question = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 4);
  GtkWidget *no;

  gtk_box_pack_start (GTK_BOX (buttons), power_button_new (w, "system-shutdown-symbolic", _("Shut down"),
                                                           POWER_SHUT_DOWN), FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (buttons), power_button_new (w, "system-log-out-symbolic", _("Log out"),
                                                           POWER_LOG_OUT), FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (buttons), power_button_new (w, "system-lock-screen-symbolic", _("Lock"),
                                                           POWER_LOCK), FALSE, FALSE, 0);

  w->power_question = styled (gtk_label_new (NULL), "caramos-ln-power-question");
  gtk_label_set_xalign (GTK_LABEL (w->power_question), 0);
  gtk_label_set_ellipsize (GTK_LABEL (w->power_question), PANGO_ELLIPSIZE_END);
  no = styled (gtk_button_new_with_label (_("Cancel")), "caramos-ln-power-button");
  w->power_yes = styled (styled (gtk_button_new_with_label (_("Shut down")), "caramos-ln-power-button"),
                         "caramos-ln-power-yes");
  for (GtkWidget **b = (GtkWidget *[]) { no, w->power_yes, NULL }; *b != NULL; b++)
    {
      gtk_widget_set_can_focus (*b, FALSE);
      gtk_button_set_relief (GTK_BUTTON (*b), GTK_RELIEF_NONE);
    }
  g_signal_connect (no, "clicked", G_CALLBACK (on_power_no), w);
  g_signal_connect (w->power_yes, "clicked", G_CALLBACK (on_power_yes), w);
  gtk_box_pack_start (GTK_BOX (question), w->power_question, TRUE, TRUE, 0);
  gtk_box_pack_end (GTK_BOX (question), w->power_yes, FALSE, FALSE, 0);
  gtk_box_pack_end (GTK_BOX (question), no, FALSE, FALSE, 0);

  w->power_stack = gtk_stack_new ();
  gtk_stack_set_homogeneous (GTK_STACK (w->power_stack), TRUE);
  gtk_stack_add_named (GTK_STACK (w->power_stack), buttons, "buttons");
  gtk_stack_add_named (GTK_STACK (w->power_stack), question, "question");
  gtk_box_pack_start (GTK_BOX (row), line_new ("caramos-ln-power-line"), FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (row), w->power_stack, FALSE, FALSE, 0);
  return row;
}

/* ---- the power button (as launcher.js, _powerMenu) ---- */

static void
on_menu_yes (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;
  int twice = 400;

  /* The question's button lies where "Restart" was: the second click of a double click is no answer. */
  g_object_get (gtk_widget_get_settings (GTK_WIDGET (button)), "gtk-double-click-time", &twice, NULL);
  if (g_get_monotonic_time () - w->asked_at < (gint64) MAX (twice, 400) * 1000)
    return;
  power_run (w, GPOINTER_TO_INT (g_object_get_data (G_OBJECT (button), "ln-power")));
}

static void
on_menu_no (GtkButton *button, gpointer user_data)
{
  close_menu (user_data);
}

/* Under the power button, its right side on the button's. */
static void
show_power_menu (LnWindow *w)
{
  show_menu (w, w->power_button, gtk_widget_get_allocated_width (w->power_button),
             gtk_widget_get_allocated_height (w->power_button) + 4, TRUE);
}

/* An entry of the power menu: to sleep at once, the rest after a question in the menu's place. */
static void
on_menu_power (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;
  Power power = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (button), "ln-power"));
  GtkWidget *menu, *question, *unsaved, *yes;

  if (power == POWER_SLEEP)
    {
      power_run (w, power);
      return;
    }
  menu = open_menu (w, w->power_button);
  g_object_set_data (G_OBJECT (w->menu), "ln-question", w);
  question = styled (gtk_label_new (power_question (power)), "caramos-ln-menu-question");
  gtk_label_set_xalign (GTK_LABEL (question), 0);
  gtk_box_pack_start (GTK_BOX (menu), question, FALSE, FALSE, 0);
  unsaved = styled (gtk_label_new (_("An app is busy or has unsaved work. What is not saved will be lost.")),
                    "caramos-ln-menu-question");
  gtk_label_set_xalign (GTK_LABEL (unsaved), 0);
  gtk_label_set_line_wrap (GTK_LABEL (unsaved), TRUE);
  gtk_label_set_max_width_chars (GTK_LABEL (unsaved), 28);
  caramos_unsaved_work_watch (unsaved);
  g_signal_connect_swapped (unsaved, "show", G_CALLBACK (show_power_menu), w); /* the menu grew: its place again */
  gtk_box_pack_start (GTK_BOX (menu), unsaved, FALSE, FALSE, 0);
  yes = menu_item (w, menu, NULL, power_name (power), G_CALLBACK (on_menu_yes));
  g_object_set_data (G_OBJECT (yes), "ln-power", GINT_TO_POINTER (power));
  menu_item (w, menu, NULL, _("Cancel"), G_CALLBACK (on_menu_no));
  show_power_menu (w);
  w->asked_at = g_get_monotonic_time (); /* from now on it can be seen; asking for the session bus above may take a while */
}

static void
on_power_button (GtkButton *button, gpointer user_data)
{
  LnWindow *w = user_data;
  const struct { const char *icon, *label; Power power; } items[] = {
    { ln_sleep_icon (), _("Sleep"), POWER_SLEEP },
    { "system-reboot-symbolic", _("Restart"), POWER_RESTART },
    { "system-shutdown-symbolic", _("Shut down"), POWER_SHUT_DOWN },
    { "system-log-out-symbolic", _("Log out"), POWER_LOG_OUT },
  };
  GtkWidget *menu;

  if (w->menu != NULL && w->menu_of == GTK_WIDGET (button))
    {
      close_menu (w);
      return;
    }
  menu = open_menu (w, GTK_WIDGET (button));
  for (guint i = 0; i < G_N_ELEMENTS (items); i++)
    g_object_set_data (G_OBJECT (menu_item (w, menu, items[i].icon, items[i].label, G_CALLBACK (on_menu_power))),
                       "ln-power", GINT_TO_POINTER (items[i].power));
  show_power_menu (w);
}

/* ---- opening and closing ---- */

static void grab (LnWindow *w);

static gboolean
retry_grab (gpointer data)
{
  LnWindow *w = data;

  w->grab_retry = 0;
  if (w->open && !w->grabbed)
    grab (w);
  return G_SOURCE_REMOVE;
}

/* The pointer and the keyboard, as a menu takes them: a click outside or Esc closes it. */
static void
grab (LnWindow *w)
{
  GdkWindow *window = gtk_widget_get_window (w->window);
  GdkSeat *seat = gdk_display_get_default_seat (gtk_widget_get_display (w->window));

  /* A map event can come after the launcher was closed again (two quick presses of Super). */
  if (!w->open || window == NULL || seat == NULL || !gdk_window_is_visible (window))
    return;
  w->grabbed = gdk_seat_grab (seat, window, GDK_SEAT_CAPABILITY_ALL, TRUE, NULL, NULL, NULL, NULL)
               == GDK_GRAB_SUCCESS;
  /* Someone else holds the pointer (the button's own click, a menu): once more in a moment. */
  if (!w->grabbed && w->grab_retry == 0)
    w->grab_retry = g_timeout_add (50, retry_grab, w);
}

static void
ungrab (LnWindow *w)
{
  g_clear_handle_id (&w->grab_retry, g_source_remove);
  if (w->grabbed)
    {
      GdkSeat *seat = gdk_display_get_default_seat (gtk_widget_get_display (w->window));

      if (seat != NULL)
        gdk_seat_ungrab (seat);
      w->grabbed = FALSE;
    }
}

/* A popup window never gets the focus from the window manager: it is given to it, as GTK does for its tree views'
 * search popups, so the search box draws its caret and the input method (Lotus) serves it. */
static void
send_focus (LnWindow *w, gboolean in)
{
  GdkWindow *window = gtk_widget_get_window (w->window);
  GdkEvent *event;

  if (window == NULL)
    return;
  event = gdk_event_new (GDK_FOCUS_CHANGE);
  event->focus_change.type = GDK_FOCUS_CHANGE;
  event->focus_change.window = g_object_ref (window);
  event->focus_change.in = in;
  gdk_event_set_device (event, gdk_seat_get_keyboard (gdk_display_get_default_seat (gdk_window_get_display (window))));
  gtk_widget_send_focus_change (w->window, event);
  gdk_event_free (event);
}

static gboolean
on_map (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  LnWindow *w = user_data;

  grab (w);
  gtk_window_set_focus (GTK_WINDOW (w->window), w->entry);
  send_focus (w, TRUE);
  return FALSE;
}

static gboolean
on_button_press (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  LnWindow *w = user_data;
  GdkWindow *window = gtk_widget_get_window (w->window);
  int x, y, width, height;

  if (window == NULL)
    return FALSE;
  gdk_window_get_origin (window, &x, &y);
  width = gdk_window_get_width (window);
  height = gdk_window_get_height (window);
  if (event->x_root >= x && event->x_root < x + width && event->y_root >= y && event->y_root < y + height)
    return FALSE;
  ln_window_hide (w);
  return TRUE;
}

/* The small menu is open: a press anywhere else only closes it, as on Cinnamon (launcher.js, _onCaptured), before the
 * tile, the folder or the button under it gets the press. */
static void
on_press_first (GtkGestureMultiPress *gesture, int n_press, double x, double y, gpointer user_data)
{
  LnWindow *w = user_data;
  g_autoptr (GdkEvent) event = gtk_get_current_event ();
  GtkWidget *on = event != NULL ? gtk_get_event_widget (event) : NULL;

  if (w->menu == NULL || (on != NULL && (on == w->menu || gtk_widget_is_ancestor (on, w->menu))))
    return;
  gtk_gesture_set_state (GTK_GESTURE (gesture), GTK_EVENT_SEQUENCE_CLAIMED);
  close_menu (w);
}

static gboolean
on_grab_broken (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  LnWindow *w = user_data;

  /* Our own windows (the scroll bar's) taking it back are no reason to close. */
  if (((GdkEventGrabBroken *) event)->grab_window != NULL
      && gdk_window_get_toplevel (((GdkEventGrabBroken *) event)->grab_window) == gtk_widget_get_window (w->window))
    return FALSE;
  w->grabbed = FALSE;
  ln_window_hide (w);
  return FALSE;
}

/* Without a compositor the window cannot be see-through: its shape is cut to the bubble's round corners. */
static void
update_shape (LnWindow *w)
{
  int width = gtk_widget_get_allocated_width (w->window), height = gtk_widget_get_allocated_height (w->window);
  cairo_surface_t *surface;
  cairo_region_t *region;
  cairo_t *cr;
  double r = RADIUS;

  if (!w->opaque || width <= 1 || height <= 1)
    {
      gtk_widget_shape_combine_region (w->window, NULL);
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
  gtk_widget_shape_combine_region (w->window, region);
  cairo_region_destroy (region);
  cairo_surface_destroy (surface);
}

static void
on_size_allocate (GtkWidget *widget, GdkRectangle *allocation, gpointer user_data)
{
  update_shape (user_data);
}

/* The rise and the fall of launcher.js: opening, from 96/255 seen and 16 px lower to all seen in place in 200 ms
 * (ease-out cubic); closing, to nothing and 16 px lower in 120 ms (ease-in quad). Only with a compositor, which
 * draws the window's opacity and moves its picture: each frame sets the opacity (_NET_WM_WINDOW_OPACITY) and moves
 * the window, and GTK neither lays it out nor draws it again. */
static gboolean
animates (LnWindow *w)
{
  gboolean enabled = TRUE;

  if (w->opaque)
    return FALSE;
  g_object_get (gtk_widget_get_settings (w->window), "gtk-enable-animations", &enabled, NULL);
  return enabled;
}

static void
stop_anim (LnWindow *w)
{
  if (w->anim_id != 0)
    gtk_widget_remove_tick_callback (w->window, w->anim_id);
  w->anim_id = 0;
}

/* One frame of it: the compositor's opacity and the window's place, straight on the X window. gtk_widget_set_opacity
 * would draw the whole bubble again at each frame, and gtk_window_move would go through GTK's sizing. A frame that
 * changes neither (the first one, the rounding) sends nothing. */
static void
anim_apply (LnWindow *w, double alpha, int dy)
{
  GdkWindow *window = gtk_widget_get_window (w->window);

  if (window == NULL)
    return;
  /* The ends exactly (all seen, nothing seen), steps of less than a level of 255 skipped. */
  if (alpha != w->shown_alpha && (fabs (alpha - w->shown_alpha) >= 0.5 / 255.0 || alpha == 1.0 || alpha == 0.0))
    {
      gdk_window_set_opacity (window, alpha);
      w->shown_alpha = alpha;
    }
  if (dy != w->shown_dy)
    {
      gdk_window_move (window, w->x, w->y + dy);
      w->shown_dy = dy;
    }
}

static gboolean
anim_tick (GtkWidget *widget, GdkFrameClock *clock, gpointer data)
{
  LnWindow *w = data;
  gint64 now = gdk_frame_clock_get_frame_time (clock);
  double t, e;

  if (w->anim_start == 0)
    w->anim_start = now;
  t = (now - w->anim_start) / (1000.0 * (w->anim_closing ? LN_CLOSE_MS : LN_OPEN_MS));
  t = CLAMP (t, 0.0, 1.0);
  if (w->anim_closing)
    {
      e = t * t;
      anim_apply (w, 1.0 - e, (int) lround (w->anim_dy * e));
    }
  else
    {
      e = 1.0 - (1.0 - t) * (1.0 - t) * (1.0 - t);
      anim_apply (w, t >= 1.0 ? 1.0 : LN_OPEN_FROM + (1.0 - LN_OPEN_FROM) * e, (int) lround (w->anim_dy * (1.0 - e)));
    }
  if (t < 1.0)
    return G_SOURCE_CONTINUE;
  w->anim_id = 0;
  if (w->anim_closing)
    gone (w);
  return G_SOURCE_REMOVE;
}

static void
start_anim (LnWindow *w, gboolean closing)
{
  stop_anim (w);
  w->anim_closing = closing;
  w->anim_start = 0;
  w->anim_id = gtk_widget_add_tick_callback (w->window, anim_tick, w, NULL);
}

/* The height the bubble needs for its home view as it is now: everything around the list, and the taller of the list
 * and the groups' column (both in scrolled boxes, whose own height says nothing). */
static int
home_height (LnWindow *w)
{
  GtkStyleContext *context = gtk_widget_get_style_context (w->card);
  GtkStateFlags state = gtk_style_context_get_state (context);
  g_autoptr (GList) children = gtk_container_get_children (GTK_CONTAINER (w->card));
  GtkBorder border, padding;
  int total, list = 0, column = 0;

  gtk_style_context_get_border (context, state, &border);
  gtk_style_context_get_padding (context, state, &padding);
  total = border.top + border.bottom + padding.top + padding.bottom;
  for (GList *l = children; l != NULL; l = l->next)
    {
      int natural = 0;

      if (l->data == (gpointer) w->middle || !gtk_widget_get_visible (l->data))
        continue;
      gtk_widget_get_preferred_height (l->data, NULL, &natural);
      total += natural;
    }
  gtk_widget_get_preferred_height (w->body, NULL, &list);
  if (sidebar_mode (w))
    gtk_widget_get_preferred_height (w->sidebar, NULL, &column);
  return total + MAX (list, column);
}

/* ---- bigger and smaller icons (ln-zoom.h) ---- */

static int
icons_shown (const LnZoomRange **range, gpointer data)
{
  LnWindow *w = data;

  *range = w->settings.style == LN_STYLE_LIST ? &ln_zoom_list : &ln_zoom_grid;
  return ln_settings_icon_size (&w->settings);
}

static void
resize_icon (GtkWidget *image, gpointer data)
{
  gtk_image_set_pixel_size (GTK_IMAGE (image), GPOINTER_TO_INT (data));
}

/* TILE at the size of w->layout, as it is: nothing in it is made again. */
static void
resize_tile (LnWindow *w, GtkWidget *tile)
{
  GtkWidget *top = g_object_get_data (G_OBJECT (tile), "ln-top");
  GtkWidget *label = g_object_get_data (G_OBJECT (tile), "ln-label");

  gtk_widget_set_size_request (tile, w->layout.cell_width, w->layout.cell_height);
  if (w->settings.style != LN_STYLE_LIST)
    gtk_widget_set_size_request (label, MAX (w->layout.cell_width - 12, 1), -1);
  if (GTK_IS_IMAGE (top))
    resize_icon (top, GINT_TO_POINTER (w->layout.icon));
  else if (top != NULL)
    {
      gtk_widget_set_size_request (top, MAX (w->layout.icon, 16), MAX (w->layout.icon, 16));
      gtk_container_foreach (GTK_CONTAINER (top), resize_icon, GINT_TO_POINTER (w->layout.folder_icon));
    }
}

static void
resize_tiles (LnWindow *w, GPtrArray *tiles)
{
  for (guint i = 0; tiles != NULL && i < tiles->len; i++)
    resize_tile (w, tiles->pdata[i]);
}

/* GRID's tiles, which were COLUMNS to a row, to as many as there are now. */
static void
regrid (LnWindow *w, GtkWidget *grid, int columns)
{
  g_autoptr (GPtrArray) tiles = g_ptr_array_new ();
  GtkWidget *tile;

  for (int i = 0; (tile = gtk_grid_get_child_at (GTK_GRID (grid), i % columns, i / columns)) != NULL; i++)
    g_ptr_array_add (tiles, tile);
  for (guint i = 0; i < tiles->len; i++)
    {
      int col = i % w->layout.columns, row = i / w->layout.columns;

      tile = tiles->pdata[i];
      gtk_container_child_set (GTK_CONTAINER (grid), tile, "left-attach", col, "top-attach", row, NULL);
      g_object_set_data (G_OBJECT (tile), "ln-pos",
                         POS (POS_GRID (g_object_get_data (G_OBJECT (tile), "ln-pos")), row, col));
    }
}

/* The open bubble taller for a home view that needs it: never lower, or the tiles would run away from the pointer. */
static void
grow (LnWindow *w)
{
  LnLayout place = w->tall;
  int height = 0;

  gtk_widget_get_size_request (w->card, NULL, &height);
  ln_layout_fit (&w->settings, w->at_top, MAX (home_height (w), height), &place);
  if (place.height == height)
    return;
  gtk_widget_set_size_request (w->card, place.width, place.height);
  gtk_window_resize (GTK_WINDOW (w->window), place.width, place.height);
  w->y = place.y;
  gtk_window_move (GTK_WINDOW (w->window), w->x, w->y);
  update_glass (w);
}

/* Every tile at the size chosen now. */
static void
resize (LnWindow *w)
{
  GHashTable *const kept[] = { w->app_tiles, w->pinned_tiles, w->recent_tiles };
  GtkWidget *const grids[] = { w->pinned_grid, w->recent_grid, w->folder_grid, w->folder_apps, w->search_grid,
                               w->suggest_grid, w->files_grid };
  GtkAdjustment *adj = gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (w->scroll));
  double room = gtk_adjustment_get_upper (adj) - gtk_adjustment_get_page_size (adj);
  double part = room > 0 ? gtk_adjustment_get_value (adj) / room : 0;
  int columns = w->layout.columns;

  close_menu (w);
  update_cells (w);
  if (w->plate != NULL)
    update_plate (w);
  for (guint i = 0; i < G_N_ELEMENTS (kept); i++)
    {
      GHashTableIter iter;
      gpointer tile;

      g_hash_table_iter_init (&iter, kept[i]);
      while (g_hash_table_iter_next (&iter, NULL, &tile))
        resize_tile (w, tile);
    }
  resize_tiles (w, w->folder_tiles);
  resize_tiles (w, w->group_tiles);
  resize_tiles (w, w->file_tiles);
  if (w->layout.columns != columns)
    {
      for (guint i = 0; i < G_N_ELEMENTS (grids); i++)
        regrid (w, grids[i], columns);
      for (guint i = 0; i < w->group_grids->len; i++)
        regrid (w, w->group_grids->pdata[i], columns);
    }
  if (!w->open)
    return;
  if (w->view == LN_VIEW_HOME)
    grow (w);
  /* What was a third of the way down is there again, before anything is drawn. */
  gtk_container_check_resize (GTK_CONTAINER (w->window));
  room = gtk_adjustment_get_upper (adj) - gtk_adjustment_get_page_size (adj);
  if (part > 0)
    gtk_adjustment_set_value (adj, round (part * MAX (room, 0)));
  if (w->picked && w->selected >= 0)
    scroll_to (w, w->rows->pdata[w->selected]);
}

static void
on_zoom (gpointer data)
{
  resize (data);
}

void
ln_window_show (LnWindow *w, const GdkRectangle *shelf, guint32 time)
{
  ln_window_show_at (w, shelf, -1, time);
}

void
ln_window_set_side_bar (LnWindow *w, gboolean side)
{
  w->side_bar = side;
}

void
ln_window_show_at (LnWindow *w, const GdkRectangle *shelf, int button_x, guint32 time)
{
  GdkDisplay *display = gtk_widget_get_display (w->window);
  GdkMonitor *monitor = NULL;
  GdkRectangle geometry;
  LnLayout place;
  int width, height, x, y;
  gboolean at_top;

  if (w->open || ln_pad_is_open (w->pad) || ln_winstart_is_open (w->ws))
    return;
  w->show_time = g_get_monotonic_time ();
  w->open_ms = -1;
  if (ln_zoom_read (w->zoom)) /* the Windows 11 Start or Launchpad may have changed it */
    resize (w);
  if (shelf != NULL)
    monitor = gdk_display_get_monitor_at_point (display, shelf->x + shelf->width / 2, shelf->y + shelf->height / 2);
  if (monitor == NULL)
    monitor = gdk_display_get_primary_monitor (display);
  if (monitor == NULL)
    monitor = gdk_display_get_monitor (display, 0);
  if (monitor == NULL)
    return;
  gdk_monitor_get_geometry (monitor, &geometry);
  if (w->settings.mode == LN_MODE_LAUNCHPAD)
    {
      ln_pad_show (w->pad, &geometry, time);
      return;
    }
  at_top = shelf != NULL && shelf->y + shelf->height / 2 < geometry.y + geometry.height / 2;
  if (w->settings.mode == LN_MODE_WIN11)
    {
      if (w->side_bar && shelf != NULL)
        {
          /* A panel at a side is as tall as the screen: what the Start sits on is the bottom of the work area, the
           * strip under it a panel there reserves (none: the screen's edge). */
          GdkRectangle area, below;

          gdk_monitor_get_workarea (monitor, &area);
          below.x = geometry.x;
          below.width = geometry.width;
          below.y = MIN (area.y + area.height, geometry.y + geometry.height);
          below.height = geometry.y + geometry.height - below.y;
          ln_winstart_show (w->ws, &geometry, &below, FALSE, time);
          return;
        }
      ln_winstart_show (w->ws, &geometry, shelf, at_top, time);
      return;
    }

  w->open = TRUE;
  /* Opened again while it was fading out: what the end of the fall would have done, the window left on screen. */
  if (w->anim_id != 0)
    {
      stop_anim (w);
      reset_content (w);
    }
  /* At the top of the list, nothing chosen, "Mở gần đây" as it is now; start-group = all: every app again, as
   * Cinnamon's menu opens (launcher-3); pins: "Đã ghim" again (launcher-6). Otherwise the sidebar's group chosen
   * last. */
  if (sidebar_mode (w) && (w->settings.start_group == LN_START_ALL || w->settings.pins[0] != '\0'))
    w->chosen = 0;
  if (w->model != NULL)
    set_view_home (w);

  /* The bubble's size for this screen and bar, as launcher.js: 624 x 656 at most (size), 8 px from everything; by
   * the Start button or in the middle (place). */
  ln_layout_compute (&w->settings, &geometry, shelf, at_top, button_x, &place);
  w->tall = place;
  w->at_top = at_top;
  /* As tall as what it opens on ("Co theo nội dung", owner 19/12); a search, a folder or another group scrolls in it. */
  if (w->model != NULL)
    ln_layout_fit (&w->settings, at_top, home_height (w), &place);
  width = place.width;
  height = place.height;
  x = place.x;
  y = place.y;
  gtk_widget_set_size_request (w->card, width, height);
  gtk_window_resize (GTK_WINDOW (w->window), width, height);
  w->x = x;
  w->y = y;
  w->monitor = geometry;
  update_glass (w); /* the wallpaper may have changed while it was closed */
  w->anim_dy = at_top ? -LN_RISE : LN_RISE;
  /* GTK keeps the place where it rests, for the end of the fall and for the next opening; a window still on the
   * screen (opened again while it fades out) moves there now, another one when it is mapped. */
  gtk_window_move (GTK_WINDOW (w->window), x, y);
  w->shown_dy = 0;
  if (gtk_widget_get_mapped (w->window))
    /* Opened again while it was fading out: it never left the screen, so no map event comes to take the keyboard. */
    on_map (w->window, NULL, w);
  else
    gtk_widget_show (w->window);
  /* After the show, which places the window where GTK keeps it; before its first frame. */
  if (animates (w))
    {
      /* The first frame half seen and 16 px lower, as launcher.js: a rise from nothing showed nothing for a frame. */
      anim_apply (w, LN_OPEN_FROM, w->anim_dy);
      start_anim (w, FALSE);
    }
  else
    anim_apply (w, 1.0, 0);
  if (w->open_changed != NULL)
    w->open_changed (TRUE, w->open_changed_data);
}

/* What the launcher shows when it opens again: the list, an empty box. Done once it is off the screen. */
static void
reset_content (LnWindow *w)
{
  if (gtk_entry_get_text (GTK_ENTRY (w->entry))[0] != '\0' || w->preedit != NULL)
    {
      gtk_entry_reset_im_context (GTK_ENTRY (w->entry));
      g_clear_pointer (&w->preedit, g_free);
      g_signal_handlers_block_by_func (w->entry, on_changed, w);
      gtk_entry_set_text (GTK_ENTRY (w->entry), "");
      g_signal_handlers_unblock_by_func (w->entry, on_changed, w);
      update_hint (w);
    }
  power_ask (w, -1);
  w->picked = FALSE;
  /* The default browser may have changed while it was open (it is read here, not when it opens). */
  update_defaults (w);
  if (w->view != LN_VIEW_HOME && w->model != NULL)
    set_view_home (w);
}

/* Off the screen: hidden, and fully opaque again for the next opening. */
static void
gone (LnWindow *w)
{
  gtk_widget_hide (w->window);
  anim_apply (w, 1.0, 0);
  reset_content (w);
  g_ptr_array_set_size (w->warm, 0); /* the images have their icons now */
}

void
ln_window_hide (LnWindow *w)
{
  ln_pad_hide (w->pad);
  ln_winstart_hide (w->ws);
  ln_files_stop (w->files);
  close_menu (w);
  if (!w->open)
    return;
  ln_zoom_rest (w->zoom);
  w->open = FALSE;
  ungrab (w);
  send_focus (w, FALSE);
  w->hidden_at = g_get_monotonic_time ();
  g_clear_handle_id (&w->search_id, g_source_remove);
  stop_anim (w);
  /* Closed at once for the keyboard and the mouse; on screen it fades out and sinks, then goes. */
  if (animates (w) && gtk_widget_get_mapped (w->window))
    start_anim (w, TRUE);
  else
    gone (w);
  if (w->open_changed != NULL)
    w->open_changed (FALSE, w->open_changed_data);
}

gboolean
ln_window_is_open (LnWindow *w)
{
  return w->open || ln_pad_is_open (w->pad) || ln_winstart_is_open (w->ws);
}

gboolean
ln_window_closed_just_now (LnWindow *w)
{
  return (w->hidden_at != 0 && g_get_monotonic_time () - w->hidden_at < 300 * 1000) || ln_pad_closed_just_now (w->pad)
         || ln_winstart_closed_just_now (w->ws);
}

/* ---- the window ---- */

static GtkWidget *
line_new (const char *extra)
{
  GtkWidget *line = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-ln-line");

  if (extra != NULL)
    set_class (line, extra, TRUE);
  return line;
}

static GtkWidget *
grid_new (void)
{
  GtkWidget *grid = styled (gtk_grid_new (), "caramos-ln-grid");

  gtk_widget_set_halign (grid, GTK_ALIGN_START);
  return grid;
}

LnWindow *
ln_window_new (void)
{
  LnWindow *w = g_new0 (LnWindow, 1);
  GtkWidget *top, *field, *icon, *image, *overlay, *title, *head, *back;
  GdkVisual *visual;

  w->shown_alpha = 1.0;
  w->open_ms = -1;
  w->groups_shown = GROUP_NONE;
  w->warm = g_ptr_array_new_with_free_func (g_object_unref);
  ln_settings_init (&w->settings);
  w->zoom = ln_zoom_new (icons_shown, on_zoom, w);
  update_cells (w);

  w->window = gtk_window_new (GTK_WINDOW_POPUP);
  gtk_window_set_title (GTK_WINDOW (w->window), "CaramOS launcher");
  styled (w->window, "caramos-ln-window");
  visual = gdk_screen_get_rgba_visual (gtk_widget_get_screen (w->window));
  if (visual != NULL)
    gtk_widget_set_visual (w->window, visual);
  gtk_widget_set_app_paintable (w->window, TRUE);
  gtk_window_set_type_hint (GTK_WINDOW (w->window), GDK_WINDOW_TYPE_HINT_POPUP_MENU);
  gtk_window_set_resizable (GTK_WINDOW (w->window), FALSE);
  gtk_widget_add_events (w->window, GDK_BUTTON_PRESS_MASK | GDK_KEY_PRESS_MASK);
  g_signal_connect (w->window, "map-event", G_CALLBACK (on_map), w);
  g_signal_connect_after (w->window, "draw", G_CALLBACK (on_drawn), w);
  g_signal_connect (w->window, "button-press-event", G_CALLBACK (on_button_press), w);
  w->press_first = gtk_gesture_multi_press_new (w->window);
  gtk_gesture_single_set_button (GTK_GESTURE_SINGLE (w->press_first), 0);
  gtk_event_controller_set_propagation_phase (GTK_EVENT_CONTROLLER (w->press_first), GTK_PHASE_CAPTURE);
  g_signal_connect (w->press_first, "pressed", G_CALLBACK (on_press_first), w);
  g_signal_connect (w->window, "key-press-event", G_CALLBACK (on_key_press), w);
  g_signal_connect (w->window, "grab-broken-event", G_CALLBACK (on_grab_broken), w);
  g_signal_connect (w->window, "size-allocate", G_CALLBACK (on_size_allocate), w);

  w->card = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ln");
  gtk_widget_set_size_request (w->card, w->layout.width, w->layout.height);
  gtk_container_add (GTK_CONTAINER (w->window), w->card);

  /* The search box: the field's colour is on a box around the icon and the entry, as St draws it. */
  top = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-ln-top");
  field = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-ln-search");
  gtk_widget_set_valign (field, GTK_ALIGN_CENTER);
  icon = styled (gtk_image_new_from_icon_name ("edit-find-symbolic", GTK_ICON_SIZE_BUTTON), "caramos-ln-search-icon");
  gtk_image_set_pixel_size (GTK_IMAGE (icon), 20);
  w->entry = styled (gtk_entry_new (), "caramos-ln-entry");
  gtk_entry_set_has_frame (GTK_ENTRY (w->entry), FALSE);
  gtk_entry_set_width_chars (GTK_ENTRY (w->entry), 1);
  w->hint = styled (gtk_label_new (_("Search for apps and settings…")), "caramos-ln-hint");
  gtk_label_set_xalign (GTK_LABEL (w->hint), 0);
  gtk_label_set_ellipsize (GTK_LABEL (w->hint), PANGO_ELLIPSIZE_END);
  overlay = gtk_overlay_new ();
  gtk_container_add (GTK_CONTAINER (overlay), w->entry);
  gtk_overlay_add_overlay (GTK_OVERLAY (overlay), w->hint);
  gtk_overlay_set_overlay_pass_through (GTK_OVERLAY (overlay), w->hint, TRUE);
  gtk_box_pack_start (GTK_BOX (field), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (field), overlay, TRUE, TRUE, 0);
  gtk_box_pack_start (GTK_BOX (top), field, TRUE, TRUE, 0);
  w->power_button = styled (gtk_button_new (), "caramos-ln-power-corner");
  ln_button_first_click (w->power_button);
  image = gtk_image_new_from_icon_name ("system-shutdown-symbolic", GTK_ICON_SIZE_MENU);
  gtk_image_set_pixel_size (GTK_IMAGE (image), 16);
  gtk_container_add (GTK_CONTAINER (w->power_button), image);
  gtk_button_set_relief (GTK_BUTTON (w->power_button), GTK_RELIEF_NONE);
  gtk_widget_set_can_focus (w->power_button, FALSE);
  gtk_widget_set_valign (w->power_button, GTK_ALIGN_CENTER);
  atk_object_set_name (gtk_widget_get_accessible (w->power_button), _("Power"));
  g_signal_connect (w->power_button, "clicked", G_CALLBACK (on_power_button), w);
  gtk_box_pack_start (GTK_BOX (top), w->power_button, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->card), top, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->card), line_new ("caramos-ln-top-line"), FALSE, FALSE, 0);
  g_signal_connect (w->entry, "changed", G_CALLBACK (on_changed), w);
  ln_entry_replaces_selection (GTK_ENTRY (w->entry));
  g_signal_connect (w->entry, "preedit-changed", G_CALLBACK (on_preedit), w);

  w->scroll = styled (gtk_scrolled_window_new (NULL, NULL), "caramos-ln-scroll");
  gtk_scrolled_window_set_policy (GTK_SCROLLED_WINDOW (w->scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
  gtk_scrolled_window_set_propagate_natural_height (GTK_SCROLLED_WINDOW (w->scroll), FALSE);
  w->body = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 4), "caramos-ln-body");
  gtk_container_add (GTK_CONTAINER (w->scroll), w->body);
  /* groups = sidebar: the groups' column left of the list. */
  {
    GtkWidget *middle = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);

    w->sidebar_scroll = styled (gtk_scrolled_window_new (NULL, NULL), "caramos-ln-sidebar-scroll");
    gtk_scrolled_window_set_policy (GTK_SCROLLED_WINDOW (w->sidebar_scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_widget_set_size_request (w->sidebar_scroll, LN_SIDEBAR_WIDTH, -1);
    w->sidebar = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 2), "caramos-ln-sidebar");
    gtk_container_add (GTK_CONTAINER (w->sidebar_scroll), w->sidebar);
    gtk_box_pack_start (GTK_BOX (middle), w->sidebar_scroll, FALSE, FALSE, 0);
    gtk_box_pack_start (GTK_BOX (middle), w->scroll, TRUE, TRUE, 0);
    gtk_box_pack_start (GTK_BOX (w->card), middle, TRUE, TRUE, 0);
    w->middle = middle;
  }
  ln_zoom_watch (w->zoom, w->scroll);
  ln_zoom_watch (w->zoom, w->sidebar_scroll);
  ln_zoom_watch (w->zoom, w->window);
  w->power = power_row_new (w);
  gtk_box_pack_start (GTK_BOX (w->card), w->power, FALSE, FALSE, 0);

  /* Home: "Mở gần đây", a line, the folders. */
  w->home = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  w->pinned_box = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  title = styled (gtk_label_new (_("Pinned")), "caramos-ln-title");
  gtk_label_set_xalign (GTK_LABEL (title), 0);
  gtk_widget_set_halign (title, GTK_ALIGN_START);
  w->pinned_grid = grid_new ();
  gtk_box_pack_start (GTK_BOX (w->pinned_box), title, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->pinned_box), w->pinned_grid, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->pinned_box), line_new (NULL), FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->home), w->pinned_box, FALSE, FALSE, 0);
  w->recent_box = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  title = styled (gtk_label_new (_("Recently opened")), "caramos-ln-title");
  gtk_label_set_xalign (GTK_LABEL (title), 0);
  gtk_widget_set_halign (title, GTK_ALIGN_START);
  w->recent_grid = grid_new ();
  gtk_box_pack_start (GTK_BOX (w->recent_box), title, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->recent_box), w->recent_grid, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->recent_box), line_new (NULL), FALSE, FALSE, 0);
  w->folder_grid = grid_new ();
  w->groups_box = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-ln-groups");
  gtk_box_pack_start (GTK_BOX (w->home), w->recent_box, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->home), w->folder_grid, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->home), w->groups_box, FALSE, FALSE, 0);

  /* A folder: a way back and its name, then its apps. */
  w->folder = gtk_box_new (GTK_ORIENTATION_VERTICAL, 4);
  head = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 6), "caramos-ln-head");
  back = styled (gtk_button_new_from_icon_name ("go-previous-symbolic", GTK_ICON_SIZE_MENU), "caramos-ln-back");
  gtk_widget_set_can_focus (back, FALSE);
  gtk_button_set_relief (GTK_BUTTON (back), GTK_RELIEF_NONE);
  gtk_widget_set_size_request (back, 32, 32);
  gtk_widget_set_valign (back, GTK_ALIGN_CENTER);
  gtk_widget_set_tooltip_text (back, _("Back"));
  atk_object_set_name (gtk_widget_get_accessible (back), _("Back"));
  g_signal_connect (back, "clicked", G_CALLBACK (on_back), w);
  w->folder_title = styled (styled (gtk_label_new (NULL), "caramos-ln-title"), "caramos-ln-folder-title");
  gtk_label_set_xalign (GTK_LABEL (w->folder_title), 0);
  gtk_label_set_ellipsize (GTK_LABEL (w->folder_title), PANGO_ELLIPSIZE_END);
  gtk_widget_set_valign (w->folder_title, GTK_ALIGN_CENTER);
  gtk_box_pack_start (GTK_BOX (head), back, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (head), w->folder_title, TRUE, TRUE, 0);
  w->folder_apps = grid_new ();
  gtk_box_pack_start (GTK_BOX (w->folder), head, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->folder), w->folder_apps, FALSE, FALSE, 0);

  /* A search: every app that matches, or a line saying there is none; then apps to get from the App Center. */
  w->search = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  w->search_grid = grid_new ();
  w->empty = styled (gtk_label_new (_("No apps found.")), "caramos-ln-empty");
  w->suggest_title = styled (gtk_label_new (_("Get it from the App Center")), "caramos-ln-title");
  gtk_label_set_xalign (GTK_LABEL (w->suggest_title), 0);
  gtk_widget_set_halign (w->suggest_title, GTK_ALIGN_START);
  gtk_widget_set_no_show_all (w->suggest_title, TRUE);
  w->suggest_grid = grid_new ();
  gtk_widget_set_no_show_all (w->suggest_grid, TRUE);
  /* Then the files of the home folder (ln-files.h), once typing pauses. */
  w->files_title = styled (gtk_label_new (_("Files")), "caramos-ln-title");
  gtk_label_set_xalign (GTK_LABEL (w->files_title), 0);
  gtk_widget_set_halign (w->files_title, GTK_ALIGN_START);
  gtk_widget_set_no_show_all (w->files_title, TRUE);
  w->files_grid = grid_new ();
  gtk_widget_set_no_show_all (w->files_grid, TRUE);
  w->file_tiles = g_ptr_array_new_with_free_func (g_object_unref);
  w->files = ln_files_new (on_files_found, w);
  gtk_box_pack_start (GTK_BOX (w->search), w->search_grid, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->search), w->empty, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->search), w->suggest_title, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->search), w->suggest_grid, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->search), w->files_title, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->search), w->files_grid, FALSE, FALSE, 0);

  gtk_box_pack_start (GTK_BOX (w->body), w->home, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->body), w->folder, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (w->body), w->search, FALSE, FALSE, 0);
  gtk_widget_show_all (w->card);
  gtk_widget_hide (w->folder);
  gtk_widget_hide (w->search);
  gtk_widget_hide (w->pinned_box);
  gtk_widget_hide (w->recent_box);
  gtk_widget_hide (w->sidebar_scroll);
  gtk_widget_hide (w->power);

  w->app_tiles = g_hash_table_new_full (NULL, NULL, NULL, g_object_unref);
  w->pinned_tiles = g_hash_table_new_full (NULL, NULL, NULL, g_object_unref);
  w->recent_tiles = g_hash_table_new_full (NULL, NULL, NULL, g_object_unref);
  w->rows = g_ptr_array_new ();
  w->group_tiles = g_ptr_array_new_with_free_func (g_object_unref);
  w->group_grids = g_ptr_array_new ();
  w->sidebar_buttons = g_ptr_array_new ();
  w->selected = -1;
  w->recent = ln_recent_read ();
  w->pad = ln_pad_new (pad_launch, pad_open_changed, w);
  w->ws = ln_winstart_new (pad_launch, pad_open_changed, w);
  ln_window_set_look (w, FALSE, !gdk_screen_is_composited (gtk_widget_get_screen (w->window)));
  return w;
}

void
ln_window_free (LnWindow *w)
{
  if (w == NULL)
    return;
  ln_window_hide (w);
  stop_anim (w);
  ln_pad_free (w->pad);
  ln_winstart_free (w->ws);
  ln_files_free (w->files);
  ln_zoom_free (w->zoom);
  g_clear_handle_id (&w->search_id, g_source_remove);
  g_clear_handle_id (&w->grab_retry, g_source_remove);
  g_clear_handle_id (&w->warm_id, g_source_remove);
  g_ptr_array_unref (w->warm);
  if (w->looks != NULL)
    gtk_style_context_remove_provider_for_screen (gtk_widget_get_screen (w->window), GTK_STYLE_PROVIDER (w->looks));
  g_clear_object (&w->looks);
  g_clear_object (&w->press_first);
  gtk_widget_destroy (w->window);
  g_hash_table_unref (w->app_tiles);
  g_hash_table_unref (w->pinned_tiles);
  g_hash_table_unref (w->recent_tiles);
  if (w->folder_tiles != NULL)
    g_ptr_array_unref (w->folder_tiles);
  g_ptr_array_unref (w->rows);
  g_ptr_array_unref (w->file_tiles);
  g_ptr_array_unref (w->group_tiles);
  g_ptr_array_unref (w->group_grids);
  g_ptr_array_unref (w->sidebar_buttons);
  g_clear_pointer (&w->groups, g_ptr_array_unref);
  g_clear_pointer (&w->all, g_ptr_array_unref);
  g_clear_pointer (&w->pinned, g_ptr_array_unref);
  g_clear_object (&w->alpha);
  g_clear_pointer (&w->glass_key, g_free);
  g_clear_object (&w->plate);
  ln_model_unref (w->model);
  g_free (w->recent_key);
  g_free (w->preedit);
  g_free (w->searched);
  g_clear_pointer (&w->recent, g_ptr_array_unref);
  g_clear_pointer (&w->seed, g_ptr_array_unref);
  g_strfreev (w->defaults);
  g_free (w);
}

/* What the first opening would do besides drawing, done a few seconds after the apps are read, while the launcher is
 * closed: the styles and sizes of every widget of the home view, and its icons in the icon theme's cache. It took the
 * first opening from about 280 ms to the 130 ms of the later ones on a 2-CPU VM without a graphics driver. */
static void
warm_icon (LnWindow *w, GtkWidget *image)
{
  /* As GtkImage looks its icon up (gtkiconhelper.c), or GTK reads it again to draw it: its cache goes by size, flags and
   * all the names of the GThemedIcon, which has the symbolic one too. */
  int flags = GTK_ICON_LOOKUP_USE_BUILTIN | GTK_ICON_LOOKUP_FORCE_SIZE
              | (gtk_widget_get_direction (image) == GTK_TEXT_DIR_RTL ? GTK_ICON_LOOKUP_DIR_RTL
                                                                       : GTK_ICON_LOOKUP_DIR_LTR);
  g_autoptr (GIcon) icon = NULL;
  g_autoptr (GdkPixbuf) pixbuf = NULL;
  const char *name = NULL;
  GtkIconInfo *info;

  if (gtk_image_get_storage_type (GTK_IMAGE (image)) == GTK_IMAGE_ICON_NAME)
    gtk_image_get_icon_name (GTK_IMAGE (image), &name, NULL);
  if (name == NULL)
    return;
  icon = g_themed_icon_new (name);
  info = gtk_icon_theme_lookup_by_gicon_for_scale (gtk_icon_theme_get_default (), icon,
                                                   gtk_image_get_pixel_size (GTK_IMAGE (image)),
                                                   gtk_widget_get_scale_factor (image), flags);
  if (info == NULL)
    return;
  pixbuf = gtk_icon_info_load_icon (info, NULL);
  g_ptr_array_add (w->warm, info); /* held until an opening has drawn them: GTK itself keeps only the last 32 */
}

static void
warm_icons (GtkWidget *widget, gpointer data)
{
  if (GTK_IS_IMAGE (widget))
    warm_icon (data, widget);
  else if (GTK_IS_CONTAINER (widget))
    gtk_container_forall (GTK_CONTAINER (widget), warm_icons, data);
}

static gboolean
warm_up (gpointer data)
{
  LnWindow *w = data;

  w->warm_id = 0;
  if (w->open || w->model == NULL)
    return G_SOURCE_REMOVE;
  gtk_widget_get_preferred_size (w->card, NULL, NULL);
  g_ptr_array_set_size (w->warm, 0);
  warm_icons (w->home, w);
  return G_SOURCE_REMOVE;
}

/* Every view built again: for new apps, or new settings. The window is closed. */
static void
rebuild (LnWindow *w)
{
  /* The tiles belong to the old apps and settings. */
  close_menu (w);
  clear_container (w->pinned_grid);
  clear_container (w->recent_grid);
  clear_container (w->folder_grid);
  clear_container (w->folder_apps);
  clear_container (w->search_grid);
  clear_container (w->suggest_grid);
  clear_container (w->files_grid);
  g_ptr_array_set_size (w->file_tiles, 0);
  clear_groups (w);
  clear_container (w->sidebar);
  g_hash_table_remove_all (w->app_tiles);
  g_hash_table_remove_all (w->pinned_tiles);
  g_hash_table_remove_all (w->recent_tiles);
  g_clear_pointer (&w->folder_tiles, g_ptr_array_unref);
  g_ptr_array_set_size (w->group_tiles, 0);
  g_ptr_array_set_size (w->sidebar_buttons, 0);
  g_clear_pointer (&w->groups, g_ptr_array_unref);
  g_clear_pointer (&w->all, g_ptr_array_unref);
  g_clear_pointer (&w->pinned, g_ptr_array_unref);
  g_clear_pointer (&w->recent_key, g_free);
  g_ptr_array_set_size (w->rows, 0);
  w->selected = -1;
  w->chosen = 0;
  g_clear_object (&w->plate);
  update_cells (w);
  set_class (w->card, "caramos-ln-list", w->settings.style == LN_STYLE_LIST);
  gtk_widget_set_visible (w->sidebar_scroll, w->settings.groups == LN_GROUPS_SIDEBAR);
  gtk_widget_set_visible (w->power, w->settings.power_buttons);
  /* Not beside the bottom row, nor in the Hyprland look: a search box over the apps, nothing else. */
  gtk_widget_set_visible (w->power_button, !w->settings.power_buttons && !w->settings.square);
  power_ask (w, -1);
  gtk_widget_set_visible (w->folder_grid, folder_tiles_mode (w));
  gtk_widget_set_visible (w->groups_box, !folder_tiles_mode (w));
  gtk_widget_hide (w->pinned_box);
  gtk_widget_hide (w->recent_box);
  w->home_built = FALSE;
  w->view = LN_VIEW_NONE;
  if (w->model != NULL)
    {
      set_view_home (w);
      /* The window's own resources now, not at the first opening. */
      gtk_widget_realize (w->window);
      if (w->warm_id == 0)
        w->warm_id = g_timeout_add_seconds_full (G_PRIORITY_LOW, 3, warm_up, w, NULL);
    }
}

/* Closed at once: no fall, so that nothing is built again while it is on the screen. */
static void
close_now (LnWindow *w)
{
  ln_window_hide (w);
  if (w->anim_id != 0)
    {
      stop_anim (w);
      gone (w);
    }
}

void
ln_window_set_model (LnWindow *w, LnModel *model)
{
  if (w->open)
    ln_window_hide (w);
  ln_model_unref (w->model);
  w->model = model != NULL ? ln_model_ref (model) : NULL;
  update_defaults (w);
  rebuild (w);
  ln_pad_set_model (w->pad, w->model);
  ln_winstart_set_model (w->ws, w->model);
}

char *
ln_window_glass_css (const char *uri, int width, int height, const GdkRectangle *monitor, int x, int y, int opacity,
                     const char *ground)
{
  static const struct
  {
    const char *scope;
    int r, g, b;
  } tones[] = { { ".caramos-ln-window", 247, 249, 247 }, { ".caramos-ln-window.dark", 30, 35, 32 } };
  GString *css = g_string_new (NULL);
  char alpha[G_ASCII_DTOSTR_BUF_SIZE];
  GdkRGBA own;
  gboolean has_own = ground != NULL && gdk_rgba_parse (&own, ground);
  gboolean glass = uri != NULL && width > 0 && height > 0 && monitor != NULL && monitor->width > 0
                   && monitor->height > 0 && opacity < 100;
  int w = 0, h = 0, left = 0, top = 0;

  g_ascii_formatd (alpha, sizeof alpha, "%.3f", CLAMP (opacity, 0, 100) / 100.0);
  if (glass)
    {
      /* As launcher.js: the picture over the monitor as "Phóng to" lays the wallpaper, moved by the bubble's place on
       * the monitor (Math.round: halves up). */
      double scale = MAX ((double) monitor->width / width, (double) monitor->height / height);

      w = (int) ceil (width * scale);
      h = (int) ceil (height * scale);
      left = (int) floor ((monitor->width - w) / 2.0 + 0.5) - (x - monitor->x);
      top = (int) floor ((monitor->height - h) / 2.0 + 0.5) - (y - monitor->y);
    }
  for (guint i = 0; i < G_N_ELEMENTS (tones); i++)
    {
      /* GROUND: the look's own colour, light and dark (frame = square: the Hyprland look's). */
      int r = has_own ? (int) lround (own.red * 255) : tones[i].r, g = has_own ? (int) lround (own.green * 255) : tones[i].g,
          b = has_own ? (int) lround (own.blue * 255) : tones[i].b;

      if (glass)
        g_string_append_printf (css,
                                "%s .caramos-ln { background-color: rgb(%d, %d, %d); background-image: "
                                "linear-gradient(rgba(%d, %d, %d, %s), rgba(%d, %d, %d, %s)), url(\"%s\"); "
                                "background-size: auto, %dpx %dpx; background-position: 0 0, %dpx %dpx; "
                                "background-repeat: no-repeat; background-origin: border-box; }\n",
                                tones[i].scope, r, g, b, r, g, b, alpha, r, g, b, alpha, uri, w, h, left, top);
      else
        g_string_append_printf (css, "%s .caramos-ln { background-color: rgb(%d, %d, %d); background-image: none; }\n",
                                tones[i].scope, r, g, b);
    }
  return g_string_free (css, FALSE);
}

/* The bubble's background, its glass (owner, 20/12): the blurred wallpaper under it (ln_pad_glass_path), the
 * launcher's colour over it at opacity % ("Độ trong suốt" of CaramOS Looks is how much of the picture shows, as
 * launcher.js on Cinnamon), on the card alone. Never the windows or the desktop behind it: at opacity 100 (the
 * default, the Start menus of the other looks) or with no blurred picture the colour is solid. Made again when the
 * picture, its file, the monitor, the place or the opacity change. */
static void
update_glass (LnWindow *w)
{
  GtkStyleContext *context = gtk_widget_get_style_context (w->card);
  g_autofree char *wall = NULL, *path = NULL, *uri = NULL, *css = NULL, *key = NULL;
  int width = 0, height = 0;
  GStatBuf st;
  const char *ground = w->settings.square && w->settings.frame_colors[0][0] != '\0' ? w->settings.frame_colors[0] : NULL;

  /* Before the bubble has a monitor to open on, the colour alone, and xfconf is not asked. */
  if (w->monitor.width > 0)
    {
      wall = ln_pad_wallpaper ();
      path = ln_pad_glass_path (wall);
    }
  if (path != NULL && gdk_pixbuf_get_file_info (path, &width, &height) != NULL && width > 0 && height > 0)
    uri = g_filename_to_uri (path, NULL, NULL);
  key = g_strdup_printf ("%s|%" G_GINT64_FORMAT "|%d,%d,%dx%d|%d,%d|%d|%s", uri != NULL ? uri : "",
                         uri != NULL && g_stat (path, &st) == 0 ? (gint64) st.st_mtime : (gint64) 0, w->monitor.x,
                         w->monitor.y, w->monitor.width, w->monitor.height, w->x, w->y, w->settings.opacity,
                         ground != NULL ? ground : "");
  if (w->alpha != NULL && g_strcmp0 (key, w->glass_key) == 0)
    return;
  if (w->alpha != NULL)
    {
      gtk_style_context_remove_provider (context, GTK_STYLE_PROVIDER (w->alpha));
      g_clear_object (&w->alpha);
    }
  css = ln_window_glass_css (uri, width, height, &w->monitor, w->x, w->y, w->settings.opacity, ground);
  w->alpha = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (w->alpha, css, -1, NULL);
  gtk_style_context_add_provider (context, GTK_STYLE_PROVIDER (w->alpha), GTK_STYLE_PROVIDER_PRIORITY_USER + 2);
  g_free (w->glass_key);
  w->glass_key = g_steal_pointer (&key);
}

/* launcher-2: the rules of ln_settings_css, for the screen (they reach the tiles inside the window) at USER + 2, above
 * launcher.css (USER + 1), whose rules they replace whatever their selectors. None at all while every setting is at its
 * default: the launcher of before, to the pixel. */
static void
update_looks (LnWindow *w)
{
  GdkScreen *screen = gtk_widget_get_screen (w->window);
  g_autofree char *css = ln_settings_css (&w->settings);

  if (w->looks != NULL)
    {
      gtk_style_context_remove_provider_for_screen (screen, GTK_STYLE_PROVIDER (w->looks));
      g_clear_object (&w->looks);
    }
  if (css[0] == '\0')
    return;
  w->looks = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (w->looks, css, -1, NULL);
  gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (w->looks), GTK_STYLE_PROVIDER_PRIORITY_USER + 2);
}

void
ln_window_set_settings (LnWindow *w, const LnSettings *settings)
{
  LnSettings before = w->settings;
  gboolean same_views;

  if (ln_settings_equal (&before, settings))
    return;
  close_now (w);
  w->settings = *settings;
  ln_pad_set_settings (w->pad, settings);
  ln_winstart_set_settings (w->ws, settings);
  update_glass (w);
  update_looks (w);
  /* The place, the opacity and the launcher-2 colours and font change nothing inside: the next opening takes the
   * place, the style sheet does the rest. */
  before.place = settings->place;
  before.opacity = settings->opacity;
  before.select = settings->select;
  before.border = settings->border;
  memcpy (before.select_color, settings->select_color, sizeof before.select_color);
  memcpy (before.font, settings->font, sizeof before.font);
  /* Launchpad's own (launchpad-1): the bubble does not use them. */
  before.mode = settings->mode;
  before.pad_columns = settings->pad_columns;
  before.pad_rows = settings->pad_rows;
  memcpy (before.pad_background, settings->pad_background, sizeof before.pad_background);
  /* The Windows 11 Start's own (launcher-5); the pins are the bubble's too (launcher-6). */
  before.pin_rows = settings->pin_rows;
  before.recommended = settings->recommended;
  same_views = ln_settings_equal (&before, settings);
  if (!same_views)
    rebuild (w);
}

const LnSettings *
ln_window_get_settings (LnWindow *w)
{
  return &w->settings;
}

void
ln_window_set_recent_seed (LnWindow *w, const char *const *ids)
{
  g_clear_pointer (&w->seed, g_ptr_array_unref);
  w->seed = ln_recent_from_ids (ids);
}

void
ln_window_on_open_changed (LnWindow *w, void (*func) (gboolean open, gpointer data), gpointer data)
{
  w->open_changed = func;
  w->open_changed_data = data;
}

void
ln_window_set_look (LnWindow *w, gboolean dark, gboolean opaque)
{
  w->dark = dark;
  w->opaque = opaque;
  ln_pad_set_opaque (w->pad, opaque);
  if (w->ws != NULL)
    ln_winstart_set_look (w->ws, dark, opaque);
  set_class (w->window, "dark", dark);
  set_class (w->window, "opaque", opaque);
  update_shape (w);
}

/* ---- the stylesheet ---- */

/* One of the data folder's style sheets, for the screen at PRIORITY. */
static void
style_add (GdkScreen *screen, const char *name, guint priority)
{
  const char *dir = g_getenv ("CARAMOS_LN_DATADIR");
  g_autofree char *path = g_build_filename (dir != NULL && dir[0] != '\0' ? dir : DEFAULT_DATADIR, name, NULL);
  g_autoptr (GtkCssProvider) provider = gtk_css_provider_new ();
  g_autoptr (GError) error = NULL;

  if (!gtk_css_provider_load_from_path (provider, path, &error))
    g_warning ("launcher: %s", error->message);
  gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (provider), priority);
}

void
ln_style_load (void)
{
  static gboolean loaded;
  GdkScreen *screen = gdk_screen_get_default ();

  if (loaded || screen == NULL)
    return;
  loaded = TRUE;
  /* Above the account's own gtk.css, which CaramOS Looks writes for the panel: every rule is under .caramos-ln. */
  style_add (screen, "launcher.css", GTK_STYLE_PROVIDER_PRIORITY_USER + 1);
  /* The Windows 11 Start (launcher-5): its sizes the same way; its colours under the theme, which CaramOS Looks
   * writes with the look's (start-menu/win11 xfce.css). */
  style_add (screen, "winstart.css", GTK_STYLE_PROVIDER_PRIORITY_USER + 1);
  style_add (screen, "winstart-colors.css", GTK_STYLE_PROVIDER_PRIORITY_FALLBACK);
}

/* ---- for the tests ---- */

double
ln_window_get_shown_opacity (LnWindow *w)
{
  return w->shown_alpha;
}

GtkWidget *
ln_window_get_widget (LnWindow *w)
{
  return w->window;
}

LnView
ln_window_get_view (LnWindow *w)
{
  return w->view;
}

GPtrArray *
ln_window_get_tiles (LnWindow *w)
{
  return w->rows;
}

int
ln_window_get_selected (LnWindow *w)
{
  return w->selected;
}

GtkWidget *
ln_window_get_entry (LnWindow *w)
{
  return w->entry;
}

const char *
ln_window_get_title (LnWindow *w)
{
  return gtk_label_get_text (GTK_LABEL (w->folder_title));
}

void
ln_window_set_launch_hook (LnWindow *w, gboolean (*hook) (const LnApp *app, gpointer data), gpointer data)
{
  w->launch_hook = hook;
  w->launch_hook_data = data;
}

int
ln_window_get_columns (LnWindow *w)
{
  return w->layout.columns;
}

GtkWidget *
ln_window_get_sidebar (LnWindow *w)
{
  return gtk_widget_get_visible (w->sidebar_scroll) ? w->sidebar : NULL;
}

char *
ln_window_get_glass_css (LnWindow *w)
{
  return w->alpha != NULL ? gtk_css_provider_to_string (w->alpha) : NULL;
}

GtkWidget *
ln_window_get_card (LnWindow *w)
{
  return w->card;
}

int
ln_window_get_open_ms (LnWindow *w)
{
  return w->open_ms;
}

GtkWidget *
ln_window_get_menu (LnWindow *w)
{
  return w->menu != NULL ? gtk_bin_get_child (GTK_BIN (w->menu)) : NULL;
}

GtkWidget *
ln_window_get_power_button (LnWindow *w)
{
  return gtk_widget_get_visible (w->power_button) ? w->power_button : NULL;
}

GtkWidget *
ln_window_get_power (LnWindow *w)
{
  return gtk_widget_get_visible (w->power) ? w->power_stack : NULL;
}

void
ln_window_set_command_hook (LnWindow *w, gboolean (*hook) (const char *const *argv, gpointer data), gpointer data)
{
  w->command_hook = hook;
  w->command_hook_data = data;
  ln_winstart_set_command_hook (w->ws, hook, data);
  ln_pad_set_command_hook (w->pad, hook, data);
}

LnWinStart *
ln_window_get_winstart (LnWindow *w)
{
  return w->ws;
}

LnPad *
ln_window_get_pad (LnWindow *w)
{
  return w->pad;
}
