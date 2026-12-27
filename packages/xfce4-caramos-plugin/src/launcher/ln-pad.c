/*
 * CaramOS launcher for the Xfce panel: Launchpad, the full-screen grid of apps (launchpad-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-pad.h. Two views, each a GtkStack of pages (a GtkGrid each): the groups (or every app), kept between
 * openings and built again only for new apps, new settings or another monitor size; and a folder or a search, built
 * when shown.
 */

#include <gdk/gdkkeysyms.h>
#include <glib/gstdio.h>
#include <math.h>
#include <string.h>
#include <xfconf/xfconf.h>

#include "ln-appcenter.h"
#include "ln-desktop.h"
#include "ln-files.h"
#include "ln-i18n.h"
#include "ln-pad.h"
#include "ln-zoom.h"

#define FADE_IN_MS 150
#define FADE_OUT_MS 100
#define SLIDE_MS 260
#define SCROLL_GAP_US (350 * 1000)
#define MENU_EDGE 8 /* an app's menu keeps this far from the screen's sides, as appmenu.js */
/* No picture: launchpad.js's plain backdrop under its 30 % dim. */
#define PLAIN_R (0x24 / 255.0)
#define PLAIN_G (0x30 / 255.0)
#define PLAIN_B (0x2b / 255.0)
#define PLAIN_DIM 0.30

typedef struct
{
  GtkWidget *stack;
  GPtrArray *items; /* the buttons of every page, in order (borrowed: the pages own them) */
  int pages;
} PadView;

struct _LnPad
{
  GtkWidget *window;
  GtkWidget *fixed;
  GtkWidget *search_row;
  GtkWidget *field;
  GtkWidget *entry;
  GtkWidget *hint;
  GtkWidget *title_row;
  GtkWidget *title;
  GtkWidget *empty_row;
  GtkWidget *dots_row;
  GtkWidget *dots;
  GtkWidget *menu;       /* the open menu of an app, or NULL */
  GPtrArray *menu_items; /* its entries, borrowed */
  int menu_chosen;       /* the entry chosen with Up and Down, -1 for none */
  GtkGesture *press_first; /* sees a press before the items do (on_press_first) */
  PadView root;  /* the groups as folders, or every app (groups = flat) */
  PadView other; /* an open folder, or a search */
  PadView *view; /* the one shown */
  GtkCssProvider *sizes; /* the folders' plates for this monitor's icon size */

  LnModel *model;
  GPtrArray *groups; /* ln_groups_arrange */
  LnSettings settings;
  LnPadGeometry geometry;
  LnZoom *zoom;        /* Ctrl and the mouse wheel (ln-zoom.h) */
  int width, height;   /* the monitor's size the root view was built for; 0: not built */
  gboolean opaque;

  LnFolder *folder; /* open (borrowed from groups) */
  int page;
  int selected;
  gboolean picked; /* the selection moved by the keys since the query was typed: it follows its file (on_files_found) */
  char *preedit;
  char *searched; /* what the search shown looks for */
  guint search_id;
  LnFiles *files; /* the files of the home folder for the search (ln-files.h) */

  gboolean open;
  gboolean grabbed;
  guint grab_retry;
  gint64 hidden_at;
  gboolean pressed_empty;
  gint64 last_scroll;

  /* The picture: scaled for the monitor once, in a surface of the X server. */
  cairo_surface_t *background;
  char *background_key;
  char *background_path;
  double background_dim;

  guint anim_id;
  gint64 anim_start;
  gboolean anim_closing;
  double shown_alpha;

  gint64 show_time;
  int open_ms;

  void (*launch) (const LnApp *app, gpointer data);
  void (*open_changed) (gboolean open, gpointer data);
  gpointer data;
  gboolean (*command_hook) (const char *const *argv, gpointer data);
  gpointer command_hook_data;
};

static void show_root (LnPad *p);
static void close_menu (LnPad *p);
static gboolean on_app_press (GtkWidget *item, GdkEventButton *event, gpointer user_data);

/* ---- rules ---- */

/* The room of the grid: Launchpad keeps wide margins. */
static void
grid_size (int width, int height, int *grid_width, int *grid_height)
{
  *grid_width = MIN ((int) lround (width * 0.76), 1500);
  *grid_height = (int) lround (height * 0.70);
}

void
ln_pad_geometry (int width, int height, int columns, int rows, LnPadGeometry *g)
{
  int grid_width, grid_height;

  grid_size (width, height, &grid_width, &grid_height);
  columns = MAX (columns, 1);
  rows = MAX (rows, 1);
  g->columns = columns;
  g->rows = rows;
  g->cell_width = MAX (grid_width / columns, 1);
  g->cell_height = MAX (grid_height / rows, 1);
  g->icon = (int) lround (MIN (96.0, MIN (g->cell_height * 0.62, g->cell_width * 0.52)));
  g->grid_x = (int) lround ((width - g->cell_width * columns) / 2.0);
  g->grid_y = (int) lround (height * 0.135);
  g->folder_dy = (int) lround (height * 0.05);
  g->search_width = MAX (240, (int) lround (width * 0.14));
  g->search_y = (int) lround (height * 0.055);
  g->title_y = (int) lround (height * 0.118);
  g->dots_y = (int) lround (height * 0.905);
}

void
ln_pad_zoom (int width, int height, int level, LnPadGeometry *g)
{
  int usual = g->icon, grid_width, grid_height;

  grid_size (width, height, &grid_width, &grid_height);
  g->icon = ln_zoom_size (usual, level, &ln_zoom_grid);
  g->columns = ln_zoom_cells (grid_width, g->columns, usual, g->icon, 66, 96);
  g->rows = ln_zoom_cells (grid_height, g->rows, usual, g->icon, 41, 72);
  g->cell_width = MAX (grid_width / g->columns, 1);
  g->cell_height = MAX (grid_height / g->rows, 1);
  g->grid_x = (int) lround ((width - g->cell_width * g->columns) / 2.0);
}

double
ln_pad_dim_for_lightness (double lightness)
{
  double light = CLAMP ((lightness - 0.45) / 0.45, 0.0, 1.0);

  return round ((0.30 + 0.25 * light) * 100.0) / 100.0;
}

char *
ln_pad_blur_path (const char *wallpaper)
{
  g_autofree char *dir = NULL, *set = NULL, *set_name = NULL, *name = NULL, *stem = NULL;
  char *dot;

  if (wallpaper == NULL || wallpaper[0] == '\0')
    return NULL;
  dir = g_path_get_dirname (wallpaper);
  set = g_path_get_dirname (dir);
  set_name = g_path_get_basename (set);
  name = g_path_get_basename (wallpaper);
  if (g_str_equal (set_name, "caramos-wallpapers"))
    {
      char *own = g_build_filename (set, "blur", name, NULL);

      if (g_file_test (own, G_FILE_TEST_IS_REGULAR))
        return own;
      g_free (own);
    }
  stem = g_strdup (wallpaper);
  dot = strrchr (stem, '.');
  if (dot != NULL && strchr (dot, '/') == NULL)
    *dot = '\0';
  {
    char *blur = g_strconcat (stem, "-blur.jpg", NULL);

    if (g_file_test (blur, G_FILE_TEST_IS_REGULAR))
      return blur;
    g_free (blur);
  }
  return NULL;
}

char *
ln_pad_glass_path (const char *wallpaper)
{
  g_autofree char *sum = NULL, *name = NULL, *made = NULL;
  GStatBuf picture, copy;

  if (wallpaper == NULL || wallpaper[0] == '\0')
    return NULL;
  /* CaramOS Looks' own copy, blurred a little (owner 20/12, "Mờ vừa"); Launchpad's (36 px) only without one. */
  sum = g_compute_checksum_for_string (G_CHECKSUM_SHA256, wallpaper, -1);
  name = g_strdup_printf ("glass-%.16s.jpg", sum);
  made = g_build_filename (g_get_user_config_dir (), "caramos", "look", "build", "wall", name, NULL);
  if (g_stat (made, &copy) == 0 && S_ISREG (copy.st_mode) && g_stat (wallpaper, &picture) == 0
      && copy.st_mtime >= picture.st_mtime)
    return g_steal_pointer (&made);
  return ln_pad_blur_path (wallpaper);
}

int
ln_pad_page_count (guint n, guint per_page)
{
  per_page = MAX (per_page, 1);
  return MAX (1, (int) ((n + per_page - 1) / per_page));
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

static int
per_page (LnPad *p)
{
  return p->geometry.columns * p->geometry.rows;
}

static gboolean
animates (LnPad *p)
{
  gboolean enabled = TRUE;

  if (p->opaque)
    return FALSE;
  g_object_get (gtk_widget_get_settings (p->window), "gtk-enable-animations", &enabled, NULL);
  return enabled;
}

/* ---- items and pages ---- */

static void on_item_clicked (GtkButton *button, gpointer user_data);

static GtkWidget *
item_new (LnPad *p, const char *name, GtkWidget *icon)
{
  GtkWidget *button = styled (gtk_button_new (), "caramos-lp-item");
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  GtkWidget *label = styled (gtk_label_new (name), "caramos-lp-label");

  gtk_widget_set_can_focus (button, FALSE);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  gtk_widget_set_size_request (button, p->geometry.cell_width, p->geometry.cell_height);
  gtk_widget_set_valign (box, GTK_ALIGN_CENTER);
  gtk_widget_set_halign (icon, GTK_ALIGN_CENTER);
  gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
  gtk_label_set_single_line_mode (GTK_LABEL (label), TRUE);
  gtk_label_set_max_width_chars (GTK_LABEL (label), 1);
  gtk_label_set_justify (GTK_LABEL (label), GTK_JUSTIFY_CENTER);
  gtk_widget_set_size_request (label, MAX (p->geometry.cell_width - 16, 1), -1);
  gtk_widget_set_halign (label, GTK_ALIGN_CENTER);
  gtk_box_pack_start (GTK_BOX (box), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), label, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  atk_object_set_name (gtk_widget_get_accessible (button), name);
  g_object_set_data (G_OBJECT (button), "ln-icon", icon); /* for another size (resize_item) */
  g_object_set_data (G_OBJECT (button), "ln-label", label);
  ln_button_first_click (button);
  g_signal_connect (button, "clicked", G_CALLBACK (on_item_clicked), p);
  return button;
}

static GtkWidget *
app_item_new (LnPad *p, LnApp *app)
{
  GtkWidget *item = item_new (p, app->name, icon_new (app->icon, p->geometry.icon));

  g_object_set_data (G_OBJECT (item), "ln-app", app);
  g_signal_connect (item, "button-press-event", G_CALLBACK (on_app_press), p);
  return item;
}

/* A folder: the first four icons of its apps, two by two, on a round plate as big as an app's icon (launchpad.js
 * _folderIcon; the padding and radius are in the sizes sheet). */
static GtkWidget *
folder_item_new (LnPad *p, LnFolder *folder)
{
  int icon = p->geometry.icon, small = (int) lround (icon * 0.36), gap = (int) lround (icon * 0.08);
  GtkWidget *plate = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, gap), "caramos-lp-folder");
  GtkWidget *item;

  gtk_widget_set_size_request (plate, icon, icon);
  for (guint row = 0; row < 2; row++)
    {
      GtkWidget *line = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, gap);

      for (guint i = row * 2; i < row * 2 + 2 && i < folder->apps->len; i++)
        gtk_box_pack_start (GTK_BOX (line), icon_new (((LnApp *) folder->apps->pdata[i])->icon, small), FALSE, FALSE,
                            0);
      gtk_box_pack_start (GTK_BOX (plate), line, FALSE, FALSE, 0);
    }
  item = item_new (p, folder->name, plate);
  g_object_set_data (G_OBJECT (item), "ln-folder", folder);
  return item;
}

static void
view_clear (PadView *v)
{
  GList *pages = gtk_container_get_children (GTK_CONTAINER (v->stack));

  for (GList *l = pages; l != NULL; l = l->next)
    gtk_widget_destroy (l->data);
  g_list_free (pages);
  g_ptr_array_set_size (v->items, 0);
  v->pages = 0;
}

/* A file of the home folder found by the search (ln-files.h): its type's icon and its name. */
static GtkWidget *
file_item_new (LnPad *p, LnFile *file)
{
  g_autoptr (GIcon) gicon = ln_file_icon (file);
  GtkWidget *image = gtk_image_new_from_gicon (gicon, GTK_ICON_SIZE_DIALOG);
  GtkWidget *item;

  gtk_image_set_pixel_size (GTK_IMAGE (image), p->geometry.icon);
  item = item_new (p, file->name, image);
  gtk_widget_set_tooltip_text (item, file->name);
  g_object_set_data_full (G_OBJECT (item), "ln-uri", g_strdup (file->uri), g_free);
  return item;
}

/* V's items on its pages, columns x rows of them on each. */
static void
view_lay (LnPad *p, PadView *v)
{
  int per = per_page (p), columns = p->geometry.columns;

  v->pages = ln_pad_page_count (v->items->len, per);
  for (int page = 0; page < v->pages; page++)
    {
      char name[16];
      GtkWidget *grid;

      g_snprintf (name, sizeof name, "%d", page);
      grid = gtk_stack_get_child_by_name (GTK_STACK (v->stack), name);
      if (grid == NULL)
        {
          grid = gtk_grid_new ();
          gtk_widget_set_halign (grid, GTK_ALIGN_START);
          gtk_widget_set_valign (grid, GTK_ALIGN_START);
          gtk_widget_show (grid);
          gtk_stack_add_named (GTK_STACK (v->stack), grid, name);
        }
      for (int i = page * per; i < (int) v->items->len && i < (page + 1) * per; i++)
        {
          GtkWidget *item = v->items->pdata[i], *parent = gtk_widget_get_parent (item);
          int at = i - page * per;

          if (parent == grid)
            {
              gtk_container_child_set (GTK_CONTAINER (grid), item, "left-attach", at % columns, "top-attach",
                                       at / columns, NULL);
              continue;
            }
          g_object_ref (item);
          if (parent != NULL)
            gtk_container_remove (GTK_CONTAINER (parent), item);
          gtk_grid_attach (GTK_GRID (grid), item, at % columns, at / columns, 1, 1);
          g_object_unref (item);
        }
    }
  for (int page = v->pages;; page++)
    {
      char name[16];
      GtkWidget *grid;

      g_snprintf (name, sizeof name, "%d", page);
      grid = gtk_stack_get_child_by_name (GTK_STACK (v->stack), name);
      if (grid == NULL)
        break;
      gtk_widget_destroy (grid);
    }
}

/* LIST (LnFolder when FOLDERS, else LnApp), then FILES (LnFile, may be NULL), in pages of columns x rows. */
static void
view_fill (LnPad *p, PadView *v, GPtrArray *list, gboolean folders, GPtrArray *files)
{
  view_clear (v);
  for (guint i = 0; list != NULL && i < list->len; i++)
    g_ptr_array_add (v->items, folders ? folder_item_new (p, list->pdata[i]) : app_item_new (p, list->pdata[i]));
  for (guint i = 0; files != NULL && i < files->len; i++)
    g_ptr_array_add (v->items, file_item_new (p, files->pdata[i]));
  for (guint i = 0; i < v->items->len; i++)
    gtk_widget_show_all (v->items->pdata[i]);
  view_lay (p, v);
}

/* ---- pages and the chosen item ---- */

static void on_dot_clicked (GtkButton *button, gpointer user_data);

static void
update_dots (LnPad *p)
{
  GList *dots = gtk_container_get_children (GTK_CONTAINER (p->dots));
  int i = 0;

  for (GList *l = dots; l != NULL; l = l->next, i++)
    if (i == p->page)
      gtk_widget_set_state_flags (l->data, GTK_STATE_FLAG_CHECKED, FALSE);
    else
      gtk_widget_unset_state_flags (l->data, GTK_STATE_FLAG_CHECKED);
  g_list_free (dots);
}

static void
build_dots (LnPad *p)
{
  GList *dots = gtk_container_get_children (GTK_CONTAINER (p->dots));

  for (GList *l = dots; l != NULL; l = l->next)
    gtk_widget_destroy (l->data);
  g_list_free (dots);
  for (int i = 0; p->view->pages > 1 && i < p->view->pages; i++)
    {
      GtkWidget *dot = styled (gtk_button_new (), "caramos-lp-dot");
      g_autofree char *name = g_strdup_printf (_("Page %d"), i + 1);

      gtk_widget_set_can_focus (dot, FALSE);
      gtk_widget_set_valign (dot, GTK_ALIGN_CENTER);
      atk_object_set_name (gtk_widget_get_accessible (dot), name);
      g_object_set_data (G_OBJECT (dot), "ln-page", GINT_TO_POINTER (i));
      ln_button_first_click (dot);
      g_signal_connect (dot, "clicked", G_CALLBACK (on_dot_clicked), p);
      gtk_box_pack_start (GTK_BOX (p->dots), dot, FALSE, FALSE, 0);
    }
  gtk_widget_show_all (p->dots);
  update_dots (p);
}

static void
go_to (LnPad *p, int page)
{
  char name[16];

  page = CLAMP (page, 0, MAX (p->view->pages - 1, 0));
  if (page == p->page)
    return;
  close_menu (p);
  gtk_stack_set_transition_type (GTK_STACK (p->view->stack), page > p->page ? GTK_STACK_TRANSITION_TYPE_SLIDE_LEFT
                                                                            : GTK_STACK_TRANSITION_TYPE_SLIDE_RIGHT);
  p->page = page;
  g_snprintf (name, sizeof name, "%d", page);
  gtk_stack_set_visible_child_name (GTK_STACK (p->view->stack), name);
  update_dots (p);
}

static void
on_dot_clicked (GtkButton *button, gpointer user_data)
{
  go_to (user_data, GPOINTER_TO_INT (g_object_get_data (G_OBJECT (button), "ln-page")));
}

static void
select_item (LnPad *p, int index)
{
  GPtrArray *items = p->view->items;

  if (p->selected >= 0 && p->selected < (int) items->len)
    set_class (items->pdata[p->selected], "selected", FALSE);
  p->selected = index >= 0 && index < (int) items->len ? index : -1;
  if (p->selected < 0)
    return;
  set_class (items->pdata[p->selected], "selected", TRUE);
  go_to (p, p->selected / per_page (p));
}

/* V shown from its first page, nothing chosen. */
static void
show_view (LnPad *p, PadView *v)
{
  close_menu (p);
  if (p->view != NULL && p->selected >= 0 && p->selected < (int) p->view->items->len)
    set_class (p->view->items->pdata[p->selected], "selected", FALSE);
  p->selected = -1;
  p->view = v;
  gtk_widget_set_visible (p->root.stack, v == &p->root);
  gtk_widget_set_visible (p->other.stack, v == &p->other);
  gtk_stack_set_transition_type (GTK_STACK (v->stack), GTK_STACK_TRANSITION_TYPE_NONE);
  if (v->pages > 0)
    gtk_stack_set_visible_child_name (GTK_STACK (v->stack), "0");
  p->page = 0;
  gtk_widget_set_visible (p->empty_row, v->items->len == 0);
  build_dots (p);
}

static void
open_folder (LnPad *p, LnFolder *folder)
{
  p->folder = folder;
  if (folder == NULL)
    {
      show_root (p);
      return;
    }
  gtk_label_set_text (GTK_LABEL (p->title), folder->name);
  gtk_widget_show (p->title_row);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->other.stack, p->geometry.grid_x, p->geometry.grid_y + p->geometry.folder_dy);
  view_fill (p, &p->other, folder->apps, FALSE, NULL);
  show_view (p, &p->other);
}

static void
show_root (LnPad *p)
{
  p->folder = NULL;
  gtk_widget_hide (p->title_row);
  show_view (p, &p->root);
}

/* ---- building for a monitor ---- */

static void
update_sizes (LnPad *p)
{
  int icon = p->geometry.icon;
  g_autofree char *css = g_strdup_printf (".caramos-ln-window.caramos-lp .caramos-lp-folder { padding: %dpx; "
                                          "border-radius: %dpx; }",
                                          (int) lround (icon * 0.1), (int) lround (icon * 0.24));
  GdkScreen *screen = gtk_widget_get_screen (p->window);

  if (p->sizes == NULL)
    {
      p->sizes = gtk_css_provider_new ();
      gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (p->sizes),
                                                 GTK_STYLE_PROVIDER_PRIORITY_USER + 2);
    }
  gtk_css_provider_load_from_data (p->sizes, css, -1, NULL);
}

/* Where things go now: the look's columns and rows, and the account's own size of the icons. */
static void
measure (LnPad *p)
{
  ln_pad_geometry (p->width, p->height, (int) p->settings.pad_columns, (int) p->settings.pad_rows, &p->geometry);
  ln_pad_zoom (p->width, p->height, ln_zoom_level (p->zoom), &p->geometry);
}

/* The root view for a monitor of WIDTH x HEIGHT, unless it is built for that already. */
static void
build (LnPad *p, int width, int height)
{
  gboolean flat = p->settings.groups == LN_GROUPS_FLAT;

  if (p->width == width && p->height == height)
    return;
  p->width = width;
  p->height = height;
  measure (p);
  update_sizes (p);
  gtk_widget_set_size_request (p->fixed, width, height);
  gtk_widget_set_size_request (p->search_row, width, -1);
  gtk_widget_set_size_request (p->field, p->geometry.search_width, -1);
  gtk_widget_set_size_request (p->title_row, width, -1);
  gtk_widget_set_size_request (p->empty_row, width, -1);
  gtk_widget_set_size_request (p->dots_row, width, -1);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->search_row, 0, p->geometry.search_y);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->title_row, 0, p->geometry.title_y);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->empty_row, 0, (int) lround (height * 0.4));
  gtk_fixed_move (GTK_FIXED (p->fixed), p->dots_row, 0, p->geometry.dots_y);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->root.stack, p->geometry.grid_x, p->geometry.grid_y);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->other.stack, p->geometry.grid_x, p->geometry.grid_y);
  g_clear_pointer (&p->groups, g_ptr_array_unref);
  p->groups = ln_groups_arrange (p->model, flat ? LN_GROUPS_FLAT : LN_GROUPS_FOLDERS);
  if (flat)
    {
      /* Every app by name; the settings dialogs stay in the Settings Manager (and the search), as Cinnamon's
       * Launchpad leaves its settings panes in System Settings. */
      g_autoptr (GPtrArray) apps = g_ptr_array_new ();

      for (guint i = 0; p->groups->len > 0 && i < ((LnFolder *) p->groups->pdata[0])->apps->len; i++)
        {
          LnApp *app = ((LnFolder *) p->groups->pdata[0])->apps->pdata[i];

          if (!app->settings)
            g_ptr_array_add (apps, app);
        }
      view_fill (p, &p->root, apps, FALSE, NULL);
    }
  else
    view_fill (p, &p->root, p->groups, TRUE, NULL);
  view_clear (&p->other);
  p->folder = NULL;
  p->view = NULL;
  show_root (p);
}

/* Built again at the next opening (or now, for the primary monitor, when it is in use: the first opening only
 * shows it). */
static void
invalidate (LnPad *p)
{
  p->width = p->height = 0;
  view_clear (&p->other);
  p->folder = NULL;
  if (p->settings.mode == LN_MODE_LAUNCHPAD && p->model != NULL)
    {
      GdkDisplay *display = gtk_widget_get_display (p->window);
      GdkMonitor *monitor = gdk_display_get_primary_monitor (display);

      if (monitor == NULL)
        monitor = gdk_display_get_monitor (display, 0);
      if (monitor != NULL)
        {
          GdkRectangle geometry;

          gdk_monitor_get_geometry (monitor, &geometry);
          build (p, geometry.width, geometry.height);
        }
    }
}

/* ---- the picture ---- */

char *
ln_pad_wallpaper (void)
{
  const char *forced = g_getenv ("CARAMOS_LN_WALLPAPER");
  GHashTable *properties;
  XfconfChannel *channel;
  char *found = NULL;

  if (forced != NULL)
    return forced[0] != '\0' ? g_strdup (forced) : NULL;
  if (!xfconf_init (NULL))
    return NULL;
  channel = xfconf_channel_new ("xfce4-desktop");
  properties = xfconf_channel_get_properties (channel, "/backdrop");
  if (properties != NULL)
    {
      GList *keys = g_list_sort (g_hash_table_get_keys (properties), (GCompareFunc) g_strcmp0);

      /* xfdesktop 4.18 keeps it per workspace (monitorX/workspace0/last-image); older settings per monitor. */
      for (int pass = 0; pass < 2 && found == NULL; pass++)
        for (GList *l = keys; l != NULL && found == NULL; l = l->next)
          {
            GValue *value = g_hash_table_lookup (properties, l->data);

            if (g_str_has_suffix (l->data, pass == 0 ? "/workspace0/last-image" : "/last-image") && value != NULL
                && G_VALUE_HOLDS_STRING (value) && g_value_get_string (value) != NULL
                && g_value_get_string (value)[0] != '\0')
              found = g_value_dup_string (value);
          }
      g_list_free (keys);
      g_hash_table_unref (properties);
    }
  g_object_unref (channel);
  xfconf_shutdown ();
  return found;
}

static double
mean_lightness (GdkPixbuf *pixbuf)
{
  g_autoptr (GdkPixbuf) small = gdk_pixbuf_scale_simple (pixbuf, 16, 16, GDK_INTERP_BILINEAR);
  const guchar *pixels;
  int channels, stride;
  double sum = 0;

  if (small == NULL)
    return 0.5;
  pixels = gdk_pixbuf_read_pixels (small);
  channels = gdk_pixbuf_get_n_channels (small);
  stride = gdk_pixbuf_get_rowstride (small);
  for (int y = 0; y < 16; y++)
    for (int x = 0; x < 16; x++)
      {
        const guchar *px = pixels + y * stride + x * channels;

        sum += 0.2126 * px[0] + 0.7152 * px[1] + 0.0722 * px[2];
      }
  return sum / (16 * 16) / 255.0;
}

/* PATH scaled to cover WIDTH x HEIGHT; NULL when it cannot be read. */
static GdkPixbuf *
cover (const char *path, int width, int height)
{
  int w = 0, h = 0;
  double scale;

  if (gdk_pixbuf_get_file_info (path, &w, &h) == NULL || w <= 0 || h <= 0)
    return NULL;
  scale = MAX ((double) width / w, (double) height / h);
  return gdk_pixbuf_new_from_file_at_scale (path, MAX ((int) ceil (w * scale), 1), MAX ((int) ceil (h * scale), 1),
                                            FALSE, NULL);
}

/* The picture for this opening: CaramOS Looks' (pad-background: blurred and dimmed already), else the wallpaper's
 * blurred copy under launchpad.js's dim, else a plain colour. Scaled and dimmed once into a surface like the
 * window's, kept while the picture, its file and the monitor's size stay the same. */
static void
prepare_background (LnPad *p)
{
  GdkWindow *window = gtk_widget_get_window (p->window);
  g_autofree char *path = NULL, *key = NULL;
  gboolean looks = FALSE;
  GStatBuf st;
  g_autoptr (GdkPixbuf) pixbuf = NULL;
  double dim = PLAIN_DIM;
  cairo_t *cr;

  if (window == NULL)
    return;
  if (p->settings.pad_background[0] != '\0' && g_file_test (p->settings.pad_background, G_FILE_TEST_IS_REGULAR))
    {
      path = g_strdup (p->settings.pad_background);
      looks = TRUE;
    }
  else
    {
      g_autofree char *wall = ln_pad_wallpaper ();

      path = ln_pad_blur_path (wall);
    }
  key = g_strdup_printf ("%s|%" G_GINT64_FORMAT "|%dx%d", path != NULL ? path : "",
                         path != NULL && g_stat (path, &st) == 0 ? (gint64) st.st_mtime : (gint64) 0, p->width,
                         p->height);
  if (p->background != NULL && g_strcmp0 (key, p->background_key) == 0)
    return;
  g_clear_pointer (&p->background, cairo_surface_destroy);
  g_free (p->background_key);
  p->background_key = g_steal_pointer (&key);
  g_clear_pointer (&p->background_path, g_free);

  if (path != NULL)
    pixbuf = cover (path, p->width, p->height);
  p->background = gdk_window_create_similar_surface (window, CAIRO_CONTENT_COLOR, p->width, p->height);
  cr = cairo_create (p->background);
  if (pixbuf != NULL)
    {
      dim = looks ? 0.0 : ln_pad_dim_for_lightness (mean_lightness (pixbuf));
      gdk_cairo_set_source_pixbuf (cr, pixbuf, (p->width - gdk_pixbuf_get_width (pixbuf)) / 2.0,
                                   (p->height - gdk_pixbuf_get_height (pixbuf)) / 2.0);
      p->background_path = g_steal_pointer (&path);
    }
  else
    cairo_set_source_rgb (cr, PLAIN_R, PLAIN_G, PLAIN_B);
  cairo_paint (cr);
  if (dim > 0)
    {
      cairo_set_source_rgba (cr, 0, 0, 0, dim);
      cairo_paint (cr);
    }
  cairo_destroy (cr);
  p->background_dim = dim;
}

static gboolean
on_draw (GtkWidget *widget, cairo_t *cr, gpointer user_data)
{
  LnPad *p = user_data;

  if (p->background != NULL)
    cairo_set_source_surface (cr, p->background, 0, 0);
  else
    cairo_set_source_rgb (cr, PLAIN_R * (1 - PLAIN_DIM), PLAIN_G * (1 - PLAIN_DIM), PLAIN_B * (1 - PLAIN_DIM));
  cairo_set_operator (cr, CAIRO_OPERATOR_SOURCE);
  cairo_paint (cr);
  cairo_set_operator (cr, CAIRO_OPERATOR_OVER);
  return FALSE;
}

static gboolean
on_drawn (GtkWidget *widget, cairo_t *cr, gpointer user_data)
{
  LnPad *p = user_data;

  if (p->open && p->open_ms < 0 && p->show_time != 0)
    {
      p->open_ms = (int) ((g_get_monotonic_time () - p->show_time) / 1000);
      if (g_getenv ("CARAMOS_LN_TIMING") != NULL)
        g_printerr ("launchpad: first frame %d ms after the click\n", p->open_ms);
    }
  return FALSE;
}

/* ---- the fade ---- */

static void
set_alpha (LnPad *p, double alpha)
{
  GdkWindow *window = gtk_widget_get_window (p->window);

  if (window != NULL && alpha != p->shown_alpha)
    {
      gdk_window_set_opacity (window, alpha);
      p->shown_alpha = alpha;
    }
}

static void
stop_anim (LnPad *p)
{
  if (p->anim_id != 0)
    gtk_widget_remove_tick_callback (p->window, p->anim_id);
  p->anim_id = 0;
}

static void gone (LnPad *p);

static gboolean
anim_tick (GtkWidget *widget, GdkFrameClock *clock, gpointer data)
{
  LnPad *p = data;
  gint64 now = gdk_frame_clock_get_frame_time (clock);
  double t;

  if (p->anim_start == 0)
    p->anim_start = now;
  t = (now - p->anim_start) / (1000.0 * (p->anim_closing ? FADE_OUT_MS : FADE_IN_MS));
  t = CLAMP (t, 0.0, 1.0);
  if (p->anim_closing)
    set_alpha (p, t >= 1.0 ? 0.0 : 1.0 - t * t);
  else
    set_alpha (p, t >= 1.0 ? 1.0 : 1.0 - (1.0 - t) * (1.0 - t));
  if (t < 1.0)
    return G_SOURCE_CONTINUE;
  p->anim_id = 0;
  if (p->anim_closing)
    gone (p);
  return G_SOURCE_REMOVE;
}

static void
start_anim (LnPad *p, gboolean closing)
{
  stop_anim (p);
  p->anim_closing = closing;
  p->anim_start = 0;
  p->anim_id = gtk_widget_add_tick_callback (p->window, anim_tick, p, NULL);
}

/* ---- search ---- */

static void
update_hint (LnPad *p)
{
  gtk_widget_set_visible (p->hint, gtk_entry_get_text (GTK_ENTRY (p->entry))[0] == '\0'
                                     && (p->preedit == NULL || p->preedit[0] == '\0'));
}

static char *
query_now (LnPad *p)
{
  g_autofree char *text = g_strconcat (gtk_entry_get_text (GTK_ENTRY (p->entry)), p->preedit != NULL ? p->preedit : "",
                                       NULL);

  return g_strstrip (g_strdup (text));
}

/* The search's view: the apps found, the App Center's, then the files of the home folder found so far (ln-files.h:
 * none until typing pauses), as Launchpad on Cinnamon shows them. SELECT: the item chosen. */
static void
search_view (LnPad *p, const char *query, int select)
{
  gboolean strong = FALSE;
  g_autoptr (GPtrArray) found = ln_model_search (p->model, query);
  g_autoptr (GPtrArray) suggested = ln_appcenter_suggest (p->model, query, &strong);

  /* Then the apps to get from the App Center, as Launchpad does on Cinnamon (CaramOS Looks). */
  if (strong)
    ln_appcenter_drop_weak (found, query);
  g_ptr_array_extend (found, suggested, NULL, NULL);
  ln_files_search (p->files, query);
  g_free (p->searched);
  p->searched = g_strdup (query);

  /* The search looks through every app: an open folder closes. */
  p->folder = NULL;
  gtk_widget_hide (p->title_row);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->other.stack, p->geometry.grid_x, p->geometry.grid_y);
  view_fill (p, &p->other, found, FALSE, ln_files_get_found (p->files));
  show_view (p, &p->other);
  if (p->other.items->len > 0)
    select_item (p, MIN (select, (int) p->other.items->len - 1));
}

void
ln_pad_flush_search (LnPad *p)
{
  g_autofree char *query = query_now (p);

  g_clear_handle_id (&p->search_id, g_source_remove);
  /* Lotus gives the word it held (preedit) to the box: the same search. Drawn again, its list would lose the row the
   * first arrow key chose, and the menu that the Menu key opened. */
  if (p->open && p->view == &p->other && p->folder == NULL && g_strcmp0 (query, p->searched) == 0)
    return;
  p->picked = FALSE;
  if (p->model == NULL || p->width == 0)
    return;
  if (query[0] == '\0')
    {
      ln_files_stop (p->files);
      if (p->folder != NULL)
        open_folder (p, p->folder);
      else if (p->view != &p->root)
        show_root (p);
      return;
    }
  search_view (p, query, 0);
}

/* Files found for the search shown: the view drawn again with them, the chosen item kept (files come last). A file
 * chosen with the keys stays chosen where the newer list puts it (the files are sorted again as the walk goes), else
 * the same place: the first item chosen by the search itself stays the first, the best match. */
static void
on_files_found (GPtrArray *items, gboolean done, gpointer data)
{
  LnPad *p = data;
  g_autofree char *query = NULL;
  g_autofree char *chosen = NULL;
  GPtrArray *shown = p->other.items;

  if (!p->open || p->view != &p->other || p->folder != NULL || p->model == NULL || p->width == 0)
    return;
  query = query_now (p);
  if (!ln_files_is_for (p->files, query))
    return;
  if (p->picked && p->selected >= 0 && p->selected < (int) shown->len)
    chosen = g_strdup (g_object_get_data (G_OBJECT (shown->pdata[p->selected]), "ln-uri"));
  search_view (p, query, MAX (p->selected, 0));
  for (guint i = 0; chosen != NULL && i < shown->len; i++)
    if (g_strcmp0 (g_object_get_data (G_OBJECT (shown->pdata[i]), "ln-uri"), chosen) == 0)
      {
        select_item (p, (int) i);
        break;
      }
}

static gboolean
search_idle (gpointer data)
{
  LnPad *p = data;

  p->search_id = 0;
  ln_pad_flush_search (p);
  return G_SOURCE_REMOVE;
}

static void
queue_search (LnPad *p)
{
  update_hint (p);
  if (p->search_id == 0)
    p->search_id = g_idle_add (search_idle, p);
}

static void
on_changed (GtkEditable *editable, gpointer user_data)
{
  queue_search (user_data);
}

/* Lotus holds the word being typed as preedit: it is searched for already. */
static void
on_preedit (GtkEntry *entry, const char *preedit, gpointer user_data)
{
  LnPad *p = user_data;

  if (g_strcmp0 (preedit, p->preedit) == 0)
    return;
  g_free (p->preedit);
  p->preedit = g_strdup (preedit);
  queue_search (p);
}

static gboolean
has_query (LnPad *p)
{
  return gtk_entry_get_text (GTK_ENTRY (p->entry))[0] != '\0' || (p->preedit != NULL && p->preedit[0] != '\0');
}

static void
clear_search (LnPad *p)
{
  gtk_entry_reset_im_context (GTK_ENTRY (p->entry));
  g_clear_pointer (&p->preedit, g_free);
  g_signal_handlers_block_by_func (p->entry, on_changed, p);
  gtk_entry_set_text (GTK_ENTRY (p->entry), "");
  g_signal_handlers_unblock_by_func (p->entry, on_changed, p);
  update_hint (p);
  ln_pad_flush_search (p);
}

/* ---- clicks, wheel, keys ---- */

static void
activate (LnPad *p, GtkWidget *item)
{
  LnApp *app = g_object_get_data (G_OBJECT (item), "ln-app");
  LnFolder *folder = g_object_get_data (G_OBJECT (item), "ln-folder");
  const char *uri = g_object_get_data (G_OBJECT (item), "ln-uri");

  if (folder != NULL)
    open_folder (p, folder);
  else if (app != NULL)
    {
      ln_pad_hide (p);
      p->launch (app, p->data);
    }
  else if (uri != NULL)
    {
      g_autofree char *keep = g_strdup (uri);

      ln_pad_hide (p);
      ln_files_open (p->window, keep);
    }
}

static void
on_item_clicked (GtkButton *button, gpointer user_data)
{
  activate (user_data, GTK_WIDGET (button));
}

/* ---- a right click on an app ---- */

static void
close_menu (LnPad *p)
{
  if (p->menu != NULL)
    gtk_widget_destroy (p->menu);
  p->menu = NULL;
  p->menu_chosen = -1;
  g_ptr_array_set_size (p->menu_items, 0);
  ln_files_hold (p->files, FALSE);
}

static void
menu_add (LnPad *p, GtkWidget *box, const char *text, const char *path, GCallback clicked)
{
  GtkWidget *button = styled (gtk_button_new (), "caramos-lp-menu-item");
  GtkWidget *label = gtk_label_new (text);

  gtk_label_set_xalign (GTK_LABEL (label), 0);
  gtk_container_add (GTK_CONTAINER (button), label);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  gtk_widget_set_can_focus (button, FALSE);
  g_object_set_data_full (G_OBJECT (button), "ln-path", g_strdup (path), g_free);
  ln_button_first_click (button);
  g_signal_connect (button, "clicked", clicked, p);
  gtk_box_pack_start (GTK_BOX (box), button, FALSE, FALSE, 0);
  g_ptr_array_add (p->menu_items, button);
}

/* Launchpad closes, then ARGV runs. */
static void
run (LnPad *p, const char *const *argv)
{
  g_autoptr (GError) error = NULL;

  ln_pad_hide (p);
  if (p->command_hook != NULL && p->command_hook (argv, p->command_hook_data))
    return;
  if (!g_spawn_async (NULL, (char **) argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, &error))
    g_warning ("launcher: %s: %s", argv[0], error->message);
}

/* Launchpad stays open, for the next app. An icon that could not be written is told in a notification, which it would
 * cover: it closes then (as appmenu.js). */
static void
on_menu_desktop (GtkButton *button, gpointer user_data)
{
  g_autofree char *path = g_strdup (g_object_get_data (G_OBJECT (button), "ln-path"));
  g_autoptr (GError) error = NULL;

  close_menu (user_data);
  if (!ln_desktop_add (path, &error))
    {
      const char *argv[] = { LN_DESKTOP_FAILED, ln_desktop_failed_reason (error), NULL };

      g_message ("launcher: %s", error->message);
      run (user_data, argv);
    }
}

static void
on_menu_remove (GtkButton *button, gpointer user_data)
{
  g_autofree char *path = g_strdup (g_object_get_data (G_OBJECT (button), "ln-path"));
  const char *argv[] = { LN_REMOVE_APPLICATION, path, NULL };

  run (user_data, argv);
}

/* A right click on ITEM's app at X, Y of it: "Add to the desktop" unless its icon is there, and "Uninstall" (as
 * appmenu.js); nothing for an app still in the App Center. */
static void
open_app_menu (LnPad *p, GtkWidget *item, int x, int y)
{
  LnApp *app = g_object_get_data (G_OBJECT (item), "ln-app");
  g_autofree char *icon = NULL, *remove = g_find_program_in_path (LN_REMOVE_APPLICATION);
  GtkWidget *box;
  int width, height;

  close_menu (p);
  if (app == NULL || app->path == NULL || ln_model_lookup (p->model, app->id) == NULL)
    return;
  icon = ln_desktop_icon (app->path);
  if (icon == NULL && remove == NULL)
    return;
  ln_entry_take_word (GTK_ENTRY (p->entry), &p->preedit);
  /* A window of its own, or a press between the entries would be on the item below. */
  p->menu = gtk_event_box_new ();
  gtk_event_box_set_visible_window (GTK_EVENT_BOX (p->menu), FALSE);
  box = styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), "caramos-lp-menu");
  gtk_container_add (GTK_CONTAINER (p->menu), box);
  if (icon != NULL)
    menu_add (p, box, _("Add to the desktop"), app->path, G_CALLBACK (on_menu_desktop));
  if (remove != NULL)
    menu_add (p, box, _("Uninstall"), app->path, G_CALLBACK (on_menu_remove));
  gtk_fixed_put (GTK_FIXED (p->fixed), p->menu, 0, 0);
  gtk_widget_show_all (p->menu);
  gtk_widget_get_preferred_width (p->menu, NULL, &width);
  gtk_widget_get_preferred_height (p->menu, NULL, &height);
  gtk_widget_translate_coordinates (item, p->fixed, x, y, &x, &y);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->menu, MAX (MENU_EDGE, MIN (x, p->width - MENU_EDGE - width)),
                  MAX (MENU_EDGE, MIN (y, p->height - MENU_EDGE - height)));
  ln_files_hold (p->files, TRUE);
}

static gboolean
on_app_press (GtkWidget *item, GdkEventButton *event, gpointer user_data)
{
  if (event->type != GDK_BUTTON_PRESS || event->button != GDK_BUTTON_SECONDARY)
    return FALSE;
  open_app_menu (user_data, item, (int) event->x, (int) event->y);
  return TRUE;
}

/* An app's menu is open: a press anywhere else only closes it, before what is under it gets the press (as
 * launchpad.js). */
static void
on_press_first (GtkGestureMultiPress *gesture, int n_press, double x, double y, gpointer user_data)
{
  LnPad *p = user_data;
  g_autoptr (GdkEvent) event = gtk_get_current_event ();
  GtkWidget *on = event != NULL ? gtk_get_event_widget (event) : NULL;

  if (p->menu == NULL || (on != NULL && (on == p->menu || gtk_widget_is_ancestor (on, p->menu))))
    return;
  gtk_gesture_set_state (GTK_GESTURE (gesture), GTK_EVENT_SEQUENCE_CLAIMED);
  close_menu (p);
}

void
ln_pad_click_empty (LnPad *p)
{
  if (p->folder != NULL && !has_query (p))
    open_folder (p, NULL);
  else
    ln_pad_hide (p);
}

void
ln_pad_scroll (LnPad *p, int direction)
{
  gint64 now = g_get_monotonic_time ();

  if (direction == 0 || (p->last_scroll != 0 && now - p->last_scroll < SCROLL_GAP_US))
    return;
  p->last_scroll = now;
  go_to (p, p->page + (direction > 0 ? 1 : -1));
}

static gboolean
on_scroll (GtkWidget *widget, GdkEventScroll *event, gpointer user_data)
{
  LnPad *p = user_data;
  double dx = 0, dy = 0;

  if (p->menu != NULL)
    {
      close_menu (p);
      return TRUE;
    }
  if (ln_zoom_scroll (p->zoom, event))
    return TRUE;
  switch (event->direction)
    {
    case GDK_SCROLL_UP:
    case GDK_SCROLL_LEFT:
      ln_pad_scroll (p, -1);
      break;
    case GDK_SCROLL_DOWN:
    case GDK_SCROLL_RIGHT:
      ln_pad_scroll (p, 1);
      break;
    case GDK_SCROLL_SMOOTH:
      gdk_event_get_scroll_deltas ((GdkEvent *) event, &dx, &dy);
      {
        double d = fabs (dx) > fabs (dy) ? dx : dy;

        if (fabs (d) >= 0.3)
          ln_pad_scroll (p, d > 0 ? 1 : -1);
      }
      break;
    default:
      break;
    }
  return TRUE;
}

/* Empty space is the window itself (the items, the dots and the search box have windows of their own), or a click
 * outside it (another monitor) while it holds the pointer. A full click only: the release of the click that opened it
 * lands here too. */
static gboolean
on_button_press (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  LnPad *p = user_data;

  p->pressed_empty = event->type == GDK_BUTTON_PRESS && event->window == gtk_widget_get_window (p->window);
  return p->pressed_empty;
}

static gboolean
on_button_release (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  LnPad *p = user_data;
  gboolean empty = p->pressed_empty && event->window == gtk_widget_get_window (p->window);

  p->pressed_empty = FALSE;
  if (empty && (event->button == 1 || event->button == 3))
    {
      ln_pad_click_empty (p);
      return TRUE;
    }
  return FALSE;
}

static gboolean
on_key_press (GtkWidget *widget, GdkEventKey *event, gpointer user_data)
{
  LnPad *p = user_data;
  guint mods = event->state & gtk_accelerator_get_default_mod_mask ();
  int n, move = 0;

  /* An app's menu takes the keys (as the launcher's small menu): Up, Down and Enter choose in it, another key closes it. */
  if (p->menu != NULL)
    switch (ln_menu_key (p->menu_items, &p->menu_chosen, event->keyval))
      {
      case LN_MENU_KEY_DONE:
        return TRUE;
      case LN_MENU_KEY_CLOSE:
        close_menu (p);
        return TRUE;
      case LN_MENU_KEY_NONE:
        if (event->keyval != GDK_KEY_Escape)
          return FALSE;
        break;
      }
  if (ln_zoom_key (p->zoom, event))
    return TRUE;
  if (p->search_id != 0 && ln_files_key_chooses (event->keyval))
    ln_pad_flush_search (p);
  n = p->view != NULL ? (int) p->view->items->len : 0;
  switch (event->keyval)
    {
    case GDK_KEY_Menu:
      if (p->selected >= 0 && p->selected < n)
        {
          GtkWidget *item = p->view->items->pdata[p->selected];

          open_app_menu (p, item, gtk_widget_get_allocated_width (item) / 2,
                         gtk_widget_get_allocated_height (item) / 2);
        }
      return TRUE;
    case GDK_KEY_Escape:
      if (p->menu != NULL)
        close_menu (p);
      else if (has_query (p))
        clear_search (p);
      else if (p->folder != NULL)
        open_folder (p, NULL);
      else
        ln_pad_hide (p);
      return TRUE;
    case GDK_KEY_F1:
      /* Super alone sends Alt+F1 (caramos-super-key): the session does not see it while the keyboard is held. */
      if (mods == GDK_MOD1_MASK)
        {
          ln_pad_hide (p);
          return TRUE;
        }
      return FALSE;
    case GDK_KEY_Super_L:
    case GDK_KEY_Super_R:
      return TRUE;
    case GDK_KEY_Page_Down:
    case GDK_KEY_KP_Page_Down:
      go_to (p, p->page + 1);
      return TRUE;
    case GDK_KEY_Page_Up:
    case GDK_KEY_KP_Page_Up:
      go_to (p, p->page - 1);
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
      move = p->geometry.columns;
      break;
    case GDK_KEY_Up:
    case GDK_KEY_KP_Up:
      move = -p->geometry.columns;
      break;
    case GDK_KEY_Return:
    case GDK_KEY_KP_Enter:
    case GDK_KEY_ISO_Enter:
      if (n > 0)
        {
          activate (p, p->view->items->pdata[p->selected >= 0 ? p->selected : 0]);
          return TRUE;
        }
      return FALSE;
    case GDK_KEY_BackSpace:
      if (p->folder != NULL && !has_query (p))
        {
          open_folder (p, NULL);
          return TRUE;
        }
      return FALSE;
    default:
      return FALSE;
    }
  /* Left and right move the caret while there is text and no item is chosen. */
  if (n == 0 || ((move == 1 || move == -1) && p->selected < 0 && has_query (p)))
    return FALSE;
  {
    int from = p->selected >= 0 ? p->selected : p->page * per_page (p) - (move > 0 ? 1 : 0);

    select_item (p, CLAMP (from + move, 0, n - 1));
    p->picked = TRUE;
  }
  return TRUE;
}

/* ---- opening and closing ---- */

static void grab (LnPad *p);

static gboolean
retry_grab (gpointer data)
{
  LnPad *p = data;

  p->grab_retry = 0;
  if (p->open && !p->grabbed)
    grab (p);
  return G_SOURCE_REMOVE;
}

static void
grab (LnPad *p)
{
  GdkWindow *window = gtk_widget_get_window (p->window);
  GdkSeat *seat = gdk_display_get_default_seat (gtk_widget_get_display (p->window));

  if (!p->open || window == NULL || seat == NULL || !gdk_window_is_visible (window))
    return;
  p->grabbed = gdk_seat_grab (seat, window, GDK_SEAT_CAPABILITY_ALL, TRUE, NULL, NULL, NULL, NULL) == GDK_GRAB_SUCCESS;
  if (!p->grabbed && p->grab_retry == 0)
    p->grab_retry = g_timeout_add (50, retry_grab, p);
}

static void
ungrab (LnPad *p)
{
  g_clear_handle_id (&p->grab_retry, g_source_remove);
  if (p->grabbed)
    {
      GdkSeat *seat = gdk_display_get_default_seat (gtk_widget_get_display (p->window));

      if (seat != NULL)
        gdk_seat_ungrab (seat);
      p->grabbed = FALSE;
    }
}

/* As ln-window.c: a popup gets the focus given to it, so the search box draws its caret and Lotus serves it. */
static void
send_focus (LnPad *p, gboolean in)
{
  GdkWindow *window = gtk_widget_get_window (p->window);
  GdkEvent *event;

  if (window == NULL)
    return;
  event = gdk_event_new (GDK_FOCUS_CHANGE);
  event->focus_change.type = GDK_FOCUS_CHANGE;
  event->focus_change.window = g_object_ref (window);
  event->focus_change.in = in;
  gdk_event_set_device (event, gdk_seat_get_keyboard (gdk_display_get_default_seat (gdk_window_get_display (window))));
  gtk_widget_send_focus_change (p->window, event);
  gdk_event_free (event);
}

static gboolean
on_map (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  LnPad *p = user_data;

  grab (p);
  gtk_window_set_focus (GTK_WINDOW (p->window), p->entry);
  send_focus (p, TRUE);
  return FALSE;
}

static gboolean
on_grab_broken (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  LnPad *p = user_data;

  if (((GdkEventGrabBroken *) event)->grab_window != NULL
      && gdk_window_get_toplevel (((GdkEventGrabBroken *) event)->grab_window) == gtk_widget_get_window (p->window))
    return FALSE;
  p->grabbed = FALSE;
  ln_pad_hide (p);
  return FALSE;
}

/* ---- bigger and smaller icons (ln-zoom.h) ---- */

static int
icons_shown (const LnZoomRange **range, gpointer data)
{
  LnPad *p = data;
  LnPadGeometry usual;

  *range = &ln_zoom_grid;
  ln_pad_geometry (p->width, p->height, (int) p->settings.pad_columns, (int) p->settings.pad_rows, &usual);
  return usual.icon;
}

static void
resize_icon (GtkWidget *image, gpointer data)
{
  gtk_image_set_pixel_size (GTK_IMAGE (image), GPOINTER_TO_INT (data));
}

static void
resize_line (GtkWidget *line, gpointer data)
{
  int icon = GPOINTER_TO_INT (data);

  gtk_box_set_spacing (GTK_BOX (line), (int) lround (icon * 0.08));
  gtk_container_foreach (GTK_CONTAINER (line), resize_icon, GINT_TO_POINTER ((int) lround (icon * 0.36)));
}

static void
resize_view (LnPad *p, PadView *v)
{
  gpointer icon = GINT_TO_POINTER (p->geometry.icon);

  for (guint i = 0; i < v->items->len; i++)
    {
      GtkWidget *item = v->items->pdata[i], *top = g_object_get_data (G_OBJECT (item), "ln-icon");

      gtk_widget_set_size_request (item, p->geometry.cell_width, p->geometry.cell_height);
      gtk_widget_set_size_request (g_object_get_data (G_OBJECT (item), "ln-label"),
                                   MAX (p->geometry.cell_width - 16, 1), -1);
      if (GTK_IS_IMAGE (top))
        {
          resize_icon (top, icon);
          continue;
        }
      gtk_widget_set_size_request (top, p->geometry.icon, p->geometry.icon);
      gtk_box_set_spacing (GTK_BOX (top), (int) lround (p->geometry.icon * 0.08));
      gtk_container_foreach (GTK_CONTAINER (top), resize_line, icon);
    }
  view_lay (p, v);
}

/* The same items at the size chosen now, on the page that has the first one seen before. */
static void
on_zoom (gpointer data)
{
  LnPad *p = data;
  int first = p->picked && p->selected >= 0 ? p->selected : p->page * per_page (p);
  char name[16];

  if (p->width == 0)
    return;
  close_menu (p);
  measure (p);
  update_sizes (p);
  resize_view (p, &p->root);
  resize_view (p, &p->other);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->root.stack, p->geometry.grid_x, p->geometry.grid_y);
  gtk_fixed_move (GTK_FIXED (p->fixed), p->other.stack, p->geometry.grid_x,
                  p->geometry.grid_y + (p->folder != NULL ? p->geometry.folder_dy : 0));
  p->page = MIN (first / per_page (p), p->view->pages - 1);
  gtk_stack_set_transition_type (GTK_STACK (p->view->stack), GTK_STACK_TRANSITION_TYPE_NONE);
  g_snprintf (name, sizeof name, "%d", p->page);
  gtk_stack_set_visible_child_name (GTK_STACK (p->view->stack), name);
  build_dots (p);
}

/* What it shows when it opens again: the groups, an empty box. */
static void
reset_content (LnPad *p)
{
  if (has_query (p))
    {
      gtk_entry_reset_im_context (GTK_ENTRY (p->entry));
      g_clear_pointer (&p->preedit, g_free);
      g_signal_handlers_block_by_func (p->entry, on_changed, p);
      gtk_entry_set_text (GTK_ENTRY (p->entry), "");
      g_signal_handlers_unblock_by_func (p->entry, on_changed, p);
      update_hint (p);
    }
  g_clear_handle_id (&p->search_id, g_source_remove);
  p->picked = FALSE;
  if (p->width != 0 && (p->view != &p->root || p->folder != NULL || p->page != 0 || p->selected >= 0))
    show_root (p);
}

static void
gone (LnPad *p)
{
  gtk_widget_hide (p->window);
  set_alpha (p, 1.0);
  reset_content (p);
}

void
ln_pad_show (LnPad *p, const GdkRectangle *geometry, guint32 time)
{
  gboolean resized;

  if (p->open || geometry == NULL)
    return;
  p->show_time = g_get_monotonic_time ();
  p->open_ms = -1;
  p->open = TRUE;
  if (p->anim_id != 0)
    {
      stop_anim (p);
      reset_content (p);
    }
  resized = ln_zoom_read (p->zoom); /* another menu may have changed it */
  if (resized && p->width == geometry->width && p->height == geometry->height)
    on_zoom (p);
  build (p, geometry->width, geometry->height);
  reset_content (p);
  gtk_widget_realize (p->window);
  prepare_background (p);
  gtk_window_resize (GTK_WINDOW (p->window), geometry->width, geometry->height);
  gtk_window_move (GTK_WINDOW (p->window), geometry->x, geometry->y);
  if (animates (p))
    set_alpha (p, 0.0);
  if (gtk_widget_get_mapped (p->window))
    on_map (p->window, NULL, p);
  else
    gtk_widget_show (p->window);
  if (animates (p))
    start_anim (p, FALSE);
  else
    set_alpha (p, 1.0);
  if (p->open_changed != NULL)
    p->open_changed (TRUE, p->data);
}

void
ln_pad_hide (LnPad *p)
{
  ln_files_stop (p->files);
  if (!p->open)
    return;
  ln_zoom_rest (p->zoom);
  p->open = FALSE;
  close_menu (p);
  ungrab (p);
  send_focus (p, FALSE);
  p->hidden_at = g_get_monotonic_time ();
  g_clear_handle_id (&p->search_id, g_source_remove);
  stop_anim (p);
  if (animates (p) && gtk_widget_get_mapped (p->window))
    start_anim (p, TRUE);
  else
    gone (p);
  if (p->open_changed != NULL)
    p->open_changed (FALSE, p->data);
}

/* Closed at once, no fade: nothing is built again while it is on the screen. */
static void
close_now (LnPad *p)
{
  ln_pad_hide (p);
  if (p->anim_id != 0)
    {
      stop_anim (p);
      gone (p);
    }
}

gboolean
ln_pad_is_open (LnPad *p)
{
  return p->open;
}

gboolean
ln_pad_closed_just_now (LnPad *p)
{
  return p->hidden_at != 0 && g_get_monotonic_time () - p->hidden_at < 300 * 1000;
}

/* ---- the window ---- */

static GtkWidget *
row_new (GtkWidget *child)
{
  GtkWidget *row = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);

  gtk_widget_set_halign (child, GTK_ALIGN_CENTER);
  gtk_box_set_center_widget (GTK_BOX (row), child);
  return row;
}

static void
view_init (PadView *v)
{
  v->stack = gtk_stack_new ();
  gtk_stack_set_transition_duration (GTK_STACK (v->stack), SLIDE_MS);
  gtk_stack_set_vhomogeneous (GTK_STACK (v->stack), TRUE);
  gtk_stack_set_hhomogeneous (GTK_STACK (v->stack), TRUE);
  v->items = g_ptr_array_new ();
}

LnPad *
ln_pad_new (void (*launch) (const LnApp *app, gpointer data), void (*open_changed) (gboolean open, gpointer data),
            gpointer data)
{
  LnPad *p = g_new0 (LnPad, 1);
  GtkWidget *icon, *overlay, *empty;

  p->launch = launch;
  p->open_changed = open_changed;
  p->data = data;
  p->selected = -1;
  p->open_ms = -1;
  p->shown_alpha = 1.0;
  p->files = ln_files_new (on_files_found, p);
  p->menu_items = g_ptr_array_new ();
  ln_settings_init (&p->settings);
  p->zoom = ln_zoom_new (icons_shown, on_zoom, p);

  /* An opaque window: the picture covers it all, and the compositor blends nothing but the fade. */
  p->window = gtk_window_new (GTK_WINDOW_POPUP);
  gtk_window_set_title (GTK_WINDOW (p->window), "CaramOS Launchpad");
  styled (styled (p->window, "caramos-ln-window"), "caramos-lp");
  gtk_widget_set_app_paintable (p->window, TRUE);
  gtk_window_set_type_hint (GTK_WINDOW (p->window), GDK_WINDOW_TYPE_HINT_POPUP_MENU);
  gtk_window_set_resizable (GTK_WINDOW (p->window), FALSE);
  gtk_widget_add_events (p->window,
                         GDK_BUTTON_PRESS_MASK | GDK_BUTTON_RELEASE_MASK | GDK_KEY_PRESS_MASK | GDK_SCROLL_MASK);
  g_signal_connect (p->window, "draw", G_CALLBACK (on_draw), p);
  g_signal_connect_after (p->window, "draw", G_CALLBACK (on_drawn), p);
  g_signal_connect (p->window, "map-event", G_CALLBACK (on_map), p);
  g_signal_connect (p->window, "button-press-event", G_CALLBACK (on_button_press), p);
  g_signal_connect (p->window, "button-release-event", G_CALLBACK (on_button_release), p);
  g_signal_connect (p->window, "scroll-event", G_CALLBACK (on_scroll), p);
  g_signal_connect (p->window, "key-press-event", G_CALLBACK (on_key_press), p);
  g_signal_connect (p->window, "grab-broken-event", G_CALLBACK (on_grab_broken), p);
  p->press_first = gtk_gesture_multi_press_new (p->window);
  gtk_gesture_single_set_button (GTK_GESTURE_SINGLE (p->press_first), 0);
  gtk_event_controller_set_propagation_phase (GTK_EVENT_CONTROLLER (p->press_first), GTK_PHASE_CAPTURE);
  g_signal_connect (p->press_first, "pressed", G_CALLBACK (on_press_first), p);

  p->fixed = gtk_fixed_new ();
  gtk_container_add (GTK_CONTAINER (p->window), p->fixed);

  /* The search box, in the middle at the top. */
  p->field = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-lp-search");
  icon = styled (gtk_image_new_from_icon_name ("edit-find-symbolic", GTK_ICON_SIZE_MENU), "caramos-lp-search-icon");
  gtk_image_set_pixel_size (GTK_IMAGE (icon), 14);
  p->entry = styled (gtk_entry_new (), "caramos-lp-entry");
  gtk_entry_set_has_frame (GTK_ENTRY (p->entry), FALSE);
  gtk_entry_set_width_chars (GTK_ENTRY (p->entry), 1);
  p->hint = styled (gtk_label_new (_("Search")), "caramos-lp-hint");
  gtk_label_set_xalign (GTK_LABEL (p->hint), 0);
  gtk_label_set_ellipsize (GTK_LABEL (p->hint), PANGO_ELLIPSIZE_END);
  overlay = gtk_overlay_new ();
  gtk_container_add (GTK_CONTAINER (overlay), p->entry);
  gtk_overlay_add_overlay (GTK_OVERLAY (overlay), p->hint);
  gtk_overlay_set_overlay_pass_through (GTK_OVERLAY (overlay), p->hint, TRUE);
  gtk_box_pack_start (GTK_BOX (p->field), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (p->field), overlay, TRUE, TRUE, 0);
  p->search_row = row_new (p->field);
  gtk_fixed_put (GTK_FIXED (p->fixed), p->search_row, 0, 0);
  g_signal_connect (p->entry, "changed", G_CALLBACK (on_changed), p);
  ln_entry_replaces_selection (GTK_ENTRY (p->entry));
  g_signal_connect (p->entry, "preedit-changed", G_CALLBACK (on_preedit), p);

  p->title = styled (gtk_label_new (NULL), "caramos-lp-folder-title");
  gtk_label_set_ellipsize (GTK_LABEL (p->title), PANGO_ELLIPSIZE_END);
  p->title_row = row_new (p->title);
  gtk_fixed_put (GTK_FIXED (p->fixed), p->title_row, 0, 0);

  view_init (&p->root);
  view_init (&p->other);
  gtk_fixed_put (GTK_FIXED (p->fixed), p->root.stack, 0, 0);
  gtk_fixed_put (GTK_FIXED (p->fixed), p->other.stack, 0, 0);

  empty = styled (gtk_label_new (_("No apps found.")), "caramos-lp-empty");
  p->empty_row = row_new (empty);
  gtk_fixed_put (GTK_FIXED (p->fixed), p->empty_row, 0, 0);

  p->dots = styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 10), "caramos-lp-dots");
  p->dots_row = row_new (p->dots);
  gtk_fixed_put (GTK_FIXED (p->fixed), p->dots_row, 0, 0);

  gtk_widget_show_all (p->fixed);
  gtk_widget_hide (p->title_row);
  gtk_widget_hide (p->empty_row);
  gtk_widget_hide (p->other.stack);
  return p;
}

void
ln_pad_free (LnPad *p)
{
  if (p == NULL)
    return;
  close_now (p);
  stop_anim (p);
  g_clear_handle_id (&p->search_id, g_source_remove);
  g_clear_handle_id (&p->grab_retry, g_source_remove);
  ln_files_free (p->files);
  ln_zoom_free (p->zoom);
  g_clear_object (&p->press_first);
  if (p->sizes != NULL)
    gtk_style_context_remove_provider_for_screen (gtk_widget_get_screen (p->window), GTK_STYLE_PROVIDER (p->sizes));
  g_clear_object (&p->sizes);
  gtk_widget_destroy (p->window);
  g_ptr_array_unref (p->root.items);
  g_ptr_array_unref (p->other.items);
  g_ptr_array_unref (p->menu_items);
  g_clear_pointer (&p->groups, g_ptr_array_unref);
  ln_model_unref (p->model);
  g_clear_pointer (&p->background, cairo_surface_destroy);
  g_free (p->background_key);
  g_free (p->background_path);
  g_free (p->preedit);
  g_free (p->searched);
  g_free (p);
}

void
ln_pad_set_model (LnPad *p, LnModel *model)
{
  close_now (p);
  ln_model_unref (p->model);
  p->model = model != NULL ? ln_model_ref (model) : NULL;
  invalidate (p);
}

void
ln_pad_set_settings (LnPad *p, const LnSettings *settings)
{
  gboolean grid = settings->pad_columns != p->settings.pad_columns || settings->pad_rows != p->settings.pad_rows
                  || (settings->groups == LN_GROUPS_FLAT) != (p->settings.groups == LN_GROUPS_FLAT);
  gboolean background = strcmp (settings->pad_background, p->settings.pad_background) != 0;
  gboolean mode = settings->mode != p->settings.mode;

  if (!grid && !background && !mode)
    {
      p->settings = *settings;
      return;
    }
  close_now (p);
  p->settings = *settings;
  if (background)
    {
      g_clear_pointer (&p->background, cairo_surface_destroy);
      g_clear_pointer (&p->background_key, g_free);
    }
  if (grid || (mode && p->width == 0))
    invalidate (p);
}

void
ln_pad_set_opaque (LnPad *p, gboolean opaque)
{
  p->opaque = opaque;
}

void
ln_pad_set_command_hook (LnPad *p, gboolean (*hook) (const char *const *argv, gpointer data), gpointer data)
{
  p->command_hook = hook;
  p->command_hook_data = data;
}

/* ---- for the tests ---- */

GPtrArray *
ln_pad_get_menu (LnPad *p)
{
  return p->menu != NULL ? p->menu_items : NULL;
}

GtkWidget *
ln_pad_get_widget (LnPad *p)
{
  return p->window;
}

GtkWidget *
ln_pad_get_entry (LnPad *p)
{
  return p->entry;
}

GPtrArray *
ln_pad_get_items (LnPad *p)
{
  return p->view != NULL ? p->view->items : p->root.items;
}

int
ln_pad_get_selected (LnPad *p)
{
  return p->selected;
}

int
ln_pad_get_page (LnPad *p)
{
  return p->page;
}

int
ln_pad_get_pages (LnPad *p)
{
  return p->view != NULL ? p->view->pages : 0;
}

const char *
ln_pad_get_folder (LnPad *p)
{
  return p->folder != NULL ? p->folder->name : NULL;
}

const char *
ln_pad_get_background (LnPad *p, double *dim)
{
  if (dim != NULL)
    *dim = p->background_dim;
  return p->background_path;
}

const LnPadGeometry *
ln_pad_get_geometry (LnPad *p)
{
  return &p->geometry;
}

int
ln_pad_get_open_ms (LnPad *p)
{
  return p->open_ms;
}
