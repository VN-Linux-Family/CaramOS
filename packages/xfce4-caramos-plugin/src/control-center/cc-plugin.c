/*
 * CaramOS Control Center for the Xfce panel: the panel plugin.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The Control Center is drawn by this plugin inside the panel's process: no child process, no XEmbed. This is the
 * skeleton; the button, the popup and the services come in later steps.
 */

#include <gtk/gtk.h>
#include <libxfce4panel/libxfce4panel.h>

#include "cc-i18n.h"

static void
construct (XfcePanelPlugin *plugin)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);

  cc_i18n_init ();
  gtk_widget_set_name (box, "caramos-control-center");
  gtk_container_add (GTK_CONTAINER (plugin), box);
  gtk_widget_show_all (GTK_WIDGET (plugin));
}

XFCE_PANEL_PLUGIN_REGISTER (construct);
