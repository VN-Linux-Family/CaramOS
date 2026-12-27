/*
 * CaramOS Control Center for the Xfce panel: the popup's building blocks.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of widgets.py: round buttons, the battery pill, slider rows, simple and split tiles, list rows and the inline
 * card. The widget trees, CSS classes and sizes are the Python ones, because data/style.css targets them. Every
 * callback has the signature of a GTK "clicked" handler, void (GtkWidget *widget, gpointer data), and is connected
 * with the DATA given to the constructor.
 */

#ifndef CC_WIDGETS_H
#define CC_WIDGETS_H

#include <gtk/gtk.h>

#define CC_TILE_WIDTH 130
#define CC_TILE_HEIGHT 44

/* ---- small helpers ---- */

/* A NULL-terminated list with the single name NAME, for the functions that take icon name lists. */
#define CC_ICON(name) ((const char *const[]){ (name), NULL })

/* An icon of the first of NAMES that the icon theme has (the first one when none), PIXEL_SIZE pixels, with the CSS
 * class CSS_CLASS. */
GtkWidget *cc_icon_new (const char *const *names, int pixel_size, const char *css_class);
void cc_icon_set (GtkWidget *image, const char *const *names);
/* gtk_label_set_text and gtk_label_set_markup, but only when the text changes: GTK lays out and redraws the label
 * even for the same text, and the panel's items are set again on every minute or backend change. */
void cc_label_set_text (GtkWidget *label, const char *text);
void cc_label_set_markup (GtkWidget *label, const char *markup);

/* A label with CSS_CLASS, left aligned. An ellipsized one asks for no width of its own, so long text is cut and the
 * popup keeps its width (the label must be packed to expand). */
GtkWidget *cc_label_new (const char *text, const char *css_class, gboolean ellipsize);

/* Adds the CSS classes (NULL-terminated) to WIDGET and returns it. */
GtkWidget *cc_styled (GtkWidget *widget, ...) G_GNUC_NULL_TERMINATED;
void cc_set_class (GtkWidget *widget, const char *css_class, gboolean on);

/* ---- round button and battery pill ---- */

GtkWidget *cc_round_button (const char *icon_name, const char *tooltip, GCallback on_click, gpointer data);
/* The round button's icon size: 15, or a layout's (cc-icons-1, as cc_tile_set_icon_size). */
void cc_round_button_set_icon_size (GtkWidget *button, int pixel_size);

GtkWidget *cc_pill_new (GCallback on_click, gpointer data);
void cc_pill_set (GtkWidget *pill, const char *icon, const char *text);

/* ---- slider row ---- */

/* Icon button, slider, value text and (with ON_MORE) an arrow. ON_CHANGE gets the value 0..1. The icon button stays
 * insensitive until cc_slider_row_set_icon_handler gives it a click handler (the mute button). */
GtkWidget *cc_slider_row_new (const char *icon, const char *name, void (*on_change) (double value, gpointer data),
                              gpointer data, GCallback on_more);
void cc_slider_row_set_icon_handler (GtkWidget *row, GCallback on_icon, gpointer data);
/* Does not call ON_CHANGE, and is ignored while the user drags the slider (and 250 ms after). */
void cc_slider_row_set_value (GtkWidget *row, double value);
void cc_slider_row_set_icon_name (GtkWidget *row, const char *icon);
void cc_slider_row_set_enabled (GtkWidget *row, gboolean enabled);
GtkWidget *cc_slider_row_scale (GtkWidget *row);
/* The Tahoe layout's row (CaramOS Looks' "Kính kiểu macOS"): the icon again after the track, no number. */
void cc_slider_row_set_tahoe (GtkWidget *row, gboolean tahoe);
gboolean cc_slider_row_get_tahoe (GtkWidget *row);

/* ---- tile ---- */

/* A pill tile: icon, title and subtitle. With ON_MORE it is a split tile, with an arrow on its right end. */
GtkWidget *cc_tile_new (const char *const *icon_names, const char *title, const char *subtitle, GCallback on_click,
                        GCallback on_more, gpointer data);
void cc_tile_set_subtitle (GtkWidget *tile, const char *text);
void cc_tile_set_active (GtkWidget *tile, gboolean active);
void cc_tile_set_loading (GtkWidget *tile, gboolean loading);
void cc_tile_set_enabled (GtkWidget *tile, gboolean enabled);
void cc_tile_set_icon_names (GtkWidget *tile, const char *const *names);
/* The icon's size: 16, or a layout's (cc-icons-1: drawn at the size of the Cinnamon copy's icon-size, not scaled by
 * the look's CSS; an icon theme may draw another picture at another size). */
void cc_tile_set_icon_size (GtkWidget *tile, int pixel_size);
/* The widget that carries the state classes: the tile itself when split, else its button. */
GtkWidget *cc_tile_target (GtkWidget *tile);
/* The Tahoe layout's tile: the icon a round badge that switches it (.caramos-cc-tile-toggle), the words open the
 * details, no arrow; the tile says .caramos-cc-tile-badge, and .caramos-cc-tile-on while on. */
void cc_tile_set_badge (GtkWidget *tile, gboolean badge);
/* The badge while there is one, else NULL. */
GtkWidget *cc_tile_toggle (GtkWidget *tile);

/* ---- list rows ---- */

/* A row of a list: LEAD and TRAIL icons are optional, ON_CLICK may be NULL. */
GtkWidget *cc_list_row (const char *lead, const char *text, const char *trail, GCallback on_click, gpointer data);

/* A label and one small button per step ("2%"), the CURRENT one marked: the volume step. */
GtkWidget *cc_step_chooser (const char *text, const int *steps, guint n_steps, int current,
                            void (*on_pick) (int step, gpointer data), gpointer data);
GtkWidget *cc_empty_text (const char *text);
GtkWidget *cc_separator (void);

/* ---- inline card ---- */

/* The card that opens under a row: a heading with a close button, then a body the caller fills. */
GtkWidget *cc_inline_card_new (GCallback on_close, gpointer data);
void cc_inline_card_set_heading (GtkWidget *card, const char *icon_name, const char *title);
void cc_inline_card_clear (GtkWidget *card);
void cc_inline_card_append (GtkWidget *card, GtkWidget *widget);
void cc_inline_card_set_room (GtkWidget *card, int height);
int cc_inline_card_body_height (GtkWidget *card);

/* ---- style sheet ---- */

/* Loads reset.css (below the application priority) and style.css, with the @define-color header, for the whole screen,
 * as App.load_style does, and panel.css (the panel items' default look) at the fallback priority, below the theme.
 * Calling it again reloads style.css into the same provider (reset.css and panel.css are read only once).
 * The files are in /usr/share/xfce4-caramos-plugin, or in $CARAMOS_CC_DATADIR. */
void cc_style_load (const char *accent, const char *trough);
/* The provider that holds style.css, NULL before the first cc_style_load. */
GtkCssProvider *cc_style_provider (void);
/* TRUE when the last cc_style_load had ACCENT and TROUGH (the Control Center's and the CaramOS clock's, in the same
 * panel, load it once between them). */
gboolean cc_style_loaded_with (const char *accent, const char *trough);

/* For a button on the taskbar: right-click does what left-click does (students in a lab must not find "Remove" one
 * right-click away), and Ctrl+right-click gives Xfce's plugin menu. Connect cc_button_press_filter to
 * "button-press-event": it stops the press, or lets it through to the panel menu and remembers that. The release of
 * the same click asks cc_button_release_is_menu, and must open nothing when it is TRUE (Ctrl is read on the press
 * only: it may change before the release). */
gboolean cc_button_press_filter (GtkWidget *widget, GdkEventButton *event, gpointer user_data);
gboolean cc_button_release_is_menu (GtkWidget *widget);

#endif
