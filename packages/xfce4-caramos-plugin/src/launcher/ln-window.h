/*
 * CaramOS launcher for the Xfce panel: the launcher itself.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The launcher of the CaramOS look, as CaramOS Looks draws it on Cinnamon (look/launcher.js): a bubble 624 x 656,
 * radius 24, 8 px from the screen's edge and from the shelf. Search across the top, "Mở gần đây", then the system
 * menu's folders (CaramOS's first) in five columns; a folder opens inside the bubble under its name and a back
 * arrow. Typing searches every app. Made once, kept hidden while closed.
 */

#ifndef LN_WINDOW_H
#define LN_WINDOW_H

#include <gtk/gtk.h>

#include "ln-model.h"
#include "ln-settings.h"

G_BEGIN_DECLS

#define LN_WIDTH 624
#define LN_HEIGHT 656
#define LN_GAP 8   /* from the screen's edge and from the shelf */
#define LN_COLS 5
#define LN_RECENT 5
#define LN_CELL_W 117 /* (624 - 2 * 12 - 12) / 5: the grid's inset and room for the scroll bar, as on Cinnamon */
#define LN_CELL_H 112
#define LN_ICON 48
#define LN_FOLDER_ICON 20
/* The rise and the fall (launcher.js): only with a compositor. */
#define LN_OPEN_MS 200
#define LN_CLOSE_MS 120
#define LN_OPEN_FROM (96.0 / 255.0)
#define LN_RISE 16

typedef struct _LnWindow LnWindow;

typedef enum
{
  LN_VIEW_NONE,
  LN_VIEW_HOME,
  LN_VIEW_FOLDER,
  LN_VIEW_SEARCH,
} LnView;

LnWindow *ln_window_new (void);
void ln_window_free (LnWindow *window);

/* The apps to show (a new reference is taken). The home view is built at once when the launcher is closed. */
void ln_window_set_model (LnWindow *window, LnModel *model);

/* "Mở gần đây" for an account that has opened nothing from the launcher yet (Whisker's list of the same plugin). */
void ln_window_set_recent_seed (LnWindow *window, const char *const *ids);

/* SHELF: the panel's rectangle on the screen; the bubble goes above it, or below it when the panel is at the top of
 * its monitor. TIME: the event's time. */
void ln_window_show (LnWindow *window, const GdkRectangle *shelf, guint32 time);
/* The same, the Start button's left edge at BUTTON_X on the screen (-1: unknown): in the corner the bubble starts
 * there (ln_layout_compute). */
void ln_window_show_at (LnWindow *window, const GdkRectangle *shelf, int button_x, guint32 time);
/* Whether the panel is at a side of the screen (its mode is not horizontal): the Windows 11 Start then opens above the
 * bottom of the monitor's work area, not above the panel. */
void ln_window_set_side_bar (LnWindow *window, gboolean side);
void ln_window_hide (LnWindow *window);
gboolean ln_window_is_open (LnWindow *window);
/* TRUE in the 300 ms after it closed: the click that closed it (a click outside, on its own button) must not open it
 * again. */
gboolean ln_window_closed_just_now (LnWindow *window);

/* Called with TRUE when the launcher opens and FALSE when it closes (the panel button's state). */
void ln_window_on_open_changed (LnWindow *window, void (*func) (gboolean open, gpointer data), gpointer data);

/* CaramOS Looks' settings (ln-settings.h). A change closes an open launcher and builds its views again. */
void ln_window_set_settings (LnWindow *window, const LnSettings *settings);
const LnSettings *ln_window_get_settings (LnWindow *window);

/* The look: DARK or light colours; OPAQUE when no compositor can show the translucent background. */
void ln_window_set_look (LnWindow *window, gboolean dark, gboolean opaque);

/* The stylesheet of every launcher in this process, loaded once (DATADIR/launcher.css). */
void ln_style_load (void);

/* For the tests: the columns of the view's grids, the groups' column (groups = sidebar; NULL otherwise) and its
 * buttons, the card (.caramos-ln). */
int ln_window_get_columns (LnWindow *window);
GtkWidget *ln_window_get_sidebar (LnWindow *window);

/* "Đã ghim" (pins, launcher-6): whether the app ID is in it, and ID put at its end or taken out, as its right-click menu
 * does. The account's list from then on (ln_pins_read). */
gboolean ln_window_is_pinned (LnWindow *window, const char *id);
void ln_window_toggle_pin (LnWindow *window, const char *id);
/* The small menu of a right click on an app or of the power button, while it is open: the GtkBox of its entries
 * (GtkButton); and the power button, NULL while it is hidden (power-buttons, frame = square). */
GtkWidget *ln_window_get_menu (LnWindow *window);
GtkWidget *ln_window_get_power_button (LnWindow *window);
GtkWidget *ln_window_get_card (LnWindow *window);

/* The CSS of the bubble's glass (owner, 20/12): a blurred picture (URI, WIDTH x HEIGHT; NULL for none) over MONITOR as a
 * zoomed wallpaper, the part under the bubble standing at X, Y, with the launcher's colour over it at OPACITY %; the
 * colour solid with no picture or at OPACITY 100. For .caramos-ln, light and dark. The colour is CaramOS's light or
 * dark one, or GROUND when given (frame = square: the look's own ground). A new string. */
char *ln_window_glass_css (const char *uri, int width, int height, const GdkRectangle *monitor, int x, int y,
                           int opacity, const char *ground);
/* The bubble's background as GTK read it (ln_window_glass_css of the last opening): a new string, NULL before any. */
char *ln_window_get_glass_css (LnWindow *window);
/* power-buttons (launcher-3): the row's GtkStack ("buttons": Shut down, Log out, Lock; "question": the question, Cancel
 * and the answer), NULL while the row is hidden; and a stand-in for running their commands (TRUE: it ran it). */
GtkWidget *ln_window_get_power (LnWindow *window);
/* Milliseconds from the last show of the bubble to its first frame drawn; -1 before that. */
int ln_window_get_open_ms (LnWindow *window);
void ln_window_set_command_hook (LnWindow *window, gboolean (*hook) (const char *const *argv, gpointer data),
                                 gpointer data);
/* Launchpad (layout = launchpad), which the window opens instead of the bubble. */
typedef struct _LnPad LnPad;
LnPad *ln_window_get_pad (LnWindow *window);
typedef struct _LnWinStart LnWinStart;
LnWinStart *ln_window_get_winstart (LnWindow *window);

/* For the tests: the window, what it shows, its tiles (GtkButton) in keyboard order, the chosen one (-1: none), the
 * search box, and a stand-in for starting apps (NULL: the real one). */
GtkWidget *ln_window_get_widget (LnWindow *window);
/* The opacity the window is shown with now (the rise and the fall set it on the X window). */
double ln_window_get_shown_opacity (LnWindow *window);
LnView ln_window_get_view (LnWindow *window);
GPtrArray *ln_window_get_tiles (LnWindow *window);
int ln_window_get_selected (LnWindow *window);
GtkWidget *ln_window_get_entry (LnWindow *window);
const char *ln_window_get_title (LnWindow *window);
void ln_window_set_launch_hook (LnWindow *window, gboolean (*hook) (const LnApp *app, gpointer data), gpointer data);
/* The search runs when the main loop is idle; this runs it now. */
void ln_window_flush_search (LnWindow *window);

G_END_DECLS

#endif
