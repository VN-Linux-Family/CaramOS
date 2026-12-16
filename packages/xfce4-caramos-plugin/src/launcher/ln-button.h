/*
 * CaramOS launcher for the Xfce panel: what the Start button shows (launcher-2).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * CaramOS Looks' "Bắt đầu" / "Ứng dụng" button, as Cinnamenu's menu-label: xfconf properties button-style
 * (icon | text | icon-text; icon, the khế alone, by default) and button-title (the words; empty by default) under the
 * plugin's base. A text needs words: with an empty title the button keeps its icon alone. The words are a label of
 * class caramos-launcher-label (and that name), for CaramOS Looks' CSS.
 */

#ifndef LN_BUTTON_H
#define LN_BUTTON_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

typedef enum
{
  LN_BUTTON_ICON,      /* the icon alone (the button of before) */
  LN_BUTTON_TEXT,      /* the title alone */
  LN_BUTTON_ICON_TEXT, /* the icon, then the title */
} LnButtonStyle;

/* "icon", "text", "icon-text"; NULL-terminated. */
extern const char *const ln_button_style_words[];

/* WORD's style; NULL or another word: LN_BUTTON_ICON. */
LnButtonStyle ln_button_style_parse (const char *word);

/* A box for the button: IMAGE, then LABEL (hidden). */
GtkWidget *ln_button_box_new (GtkWidget **image, GtkWidget **label);

/* Shows the icon, TITLE or both as STYLE says (an empty or NULL title: the icon alone). TRUE when the title shows. */
gboolean ln_button_show (GtkWidget *image, GtkWidget *label, LnButtonStyle style, const char *title);

G_END_DECLS

#endif
