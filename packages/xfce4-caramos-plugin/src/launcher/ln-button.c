/*
 * CaramOS launcher for the Xfce panel: what the Start button shows (launcher-2).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-button.h. The panel plugin (ln-plugin.c) puts the box in its button; the tests use it alone.
 */

#include "ln-button.h"

const char *const ln_button_style_words[] = { "icon", "text", "icon-text", NULL };

LnButtonStyle
ln_button_style_parse (const char *word)
{
  for (int i = 0; word != NULL && ln_button_style_words[i] != NULL; i++)
    if (g_str_equal (word, ln_button_style_words[i]))
      return i;
  return LN_BUTTON_ICON;
}

GtkWidget *
ln_button_box_new (GtkWidget **image, GtkWidget **label)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);

  *image = gtk_image_new ();
  *label = gtk_label_new (NULL);
  gtk_widget_set_name (*label, "caramos-launcher-label");
  gtk_style_context_add_class (gtk_widget_get_style_context (*label), "caramos-launcher-label");
  gtk_widget_set_no_show_all (*label, TRUE);
  gtk_widget_set_no_show_all (*image, TRUE);
  gtk_box_pack_start (GTK_BOX (box), *image, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), *label, FALSE, FALSE, 0);
  gtk_widget_set_halign (box, GTK_ALIGN_CENTER);
  gtk_widget_show (*image);
  gtk_widget_show (box);
  return box;
}

gboolean
ln_button_show (GtkWidget *image, GtkWidget *label, LnButtonStyle style, const char *title)
{
  gboolean words = style != LN_BUTTON_ICON && title != NULL && title[0] != '\0';

  gtk_label_set_text (GTK_LABEL (label), words ? title : "");
  gtk_widget_set_visible (label, words);
  gtk_widget_set_visible (image, !words || style == LN_BUTTON_ICON_TEXT);
  return words;
}
