/*
 * CaramOS Feedback & Help for the Xfce panel (feedback-1): its menu, as the Cinnamon applet's (caramos-ota's
 * applets/caramos-help@caramos/applet.js): a title, the actions that open Feedback & Help (caramos-help) and Driver
 * Check, then the requests VNLF accepted, each opening its page.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include "fb-menu.h"
#include "fb-requests.h"

guint
fb_icon_size (guint asked)
{
  return asked == 0 ? FB_PANEL_ICON : CLAMP (asked, 8, 64);
}

/* St's opacity of the applet, of 255. */
#define DIM (175.0 / 255.0)
#define FINISHED_DIM (150.0 / 255.0)

static GtkWidget *
themed (const gchar *name)
{
  GtkWidget *image = gtk_image_new_from_icon_name (name, GTK_ICON_SIZE_MENU);

  gtk_image_set_pixel_size (GTK_IMAGE (image), 16);
  return image;
}

static GtkWidget *
symbolic_file (const gchar *file, const gchar *fallback)
{
  gchar     *path = g_build_filename (FB_APPLET_ICONS, file, NULL);
  GtkWidget *image;

  if (g_file_test (path, G_FILE_TEST_IS_REGULAR))
    {
      GFile *gfile = g_file_new_for_path (path);
      GIcon *icon = g_file_icon_new (gfile);

      image = gtk_image_new_from_gicon (icon, GTK_ICON_SIZE_MENU);
      gtk_image_set_pixel_size (GTK_IMAGE (image), 16);
      g_object_unref (icon);
      g_object_unref (gfile);
    }
  else
    image = themed (fallback);
  g_free (path);
  return image;
}

static GtkWidget *
label (const gchar *text, const gchar *style, gdouble opacity)
{
  GtkWidget *widget = gtk_label_new (text);

  gtk_label_set_xalign (GTK_LABEL (widget), 0.0);
  gtk_style_context_add_class (gtk_widget_get_style_context (widget), style);
  if (opacity < 1.0)
    gtk_widget_set_opacity (widget, opacity);
  return widget;
}

/* An icon, a title and a dim line under it (and a note under that), as one row. */
static GtkWidget *
two_lines (GtkWidget *icon, const gchar *title, const gchar *detail, GtkWidget *note)
{
  GtkWidget *row = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 12);
  GtkWidget *texts = gtk_box_new (GTK_ORIENTATION_VERTICAL, 1);

  gtk_style_context_add_class (gtk_widget_get_style_context (row), "caramos-help-row");
  gtk_style_context_add_class (gtk_widget_get_style_context (texts), "caramos-help-texts");
  gtk_widget_set_valign (icon, GTK_ALIGN_CENTER);  /* in the middle of the two lines, as St puts it */
  gtk_box_pack_start (GTK_BOX (row), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (texts), label (title, "caramos-help-title", 1.0), FALSE, FALSE, 0);
  if (detail != NULL && *detail != '\0')
    gtk_box_pack_start (GTK_BOX (texts), label (detail, "caramos-help-detail", DIM), FALSE, FALSE, 0);
  if (note != NULL)
    gtk_box_pack_start (GTK_BOX (texts), note, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (row), texts, TRUE, TRUE, 0);
  return row;
}

static GtkWidget *
chip (const gchar *icon_name, const gchar *text, gboolean strong)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 4);
  GtkWidget *icon = gtk_image_new_from_icon_name (icon_name, GTK_ICON_SIZE_MENU);

  gtk_image_set_pixel_size (GTK_IMAGE (icon), 12);
  gtk_style_context_add_class (gtk_widget_get_style_context (box), "caramos-help-chip");
  gtk_style_context_add_class (gtk_widget_get_style_context (icon), "caramos-help-note-icon");
  if (!strong)
    gtk_widget_set_opacity (box, DIM);
  gtk_box_pack_start (GTK_BOX (box), icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), gtk_label_new (text), FALSE, FALSE, 0);
  return box;
}

/* Under a request: what VNLF says about it and what the community does with it. Answers to a request that is not
 * finished stand out. */
static GtkWidget *
note_for (const FbRequest *request)
{
  const gchar *icon, *text;
  gboolean     status = fb_request_status (request, &icon, &text);
  GtkWidget   *note;

  if (!status && request->answers == 0 && !request->shared)
    return NULL;
  note = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 12);
  gtk_style_context_add_class (gtk_widget_get_style_context (note), "caramos-help-note");
  if (status)
    gtk_box_pack_start (GTK_BOX (note), chip (icon, text, request->replied && !fb_request_finished (request)),
                        FALSE, FALSE, 0);
  if (request->answers > 0)
    {
      gchar *answers = g_strdup_printf (fb_ntext ("%d answer from the community", "%d answers from the community",
                                                  request->answers), request->answers);

      gtk_box_pack_start (GTK_BOX (note), chip ("system-users-symbolic", answers, !fb_request_finished (request)),
                          FALSE, FALSE, 0);
      g_free (answers);
    }
  else if (request->shared)
    gtk_box_pack_start (GTK_BOX (note), chip ("system-users-symbolic", fb_text ("Shared with the community"), TRUE),
                        FALSE, FALSE, 0);
  return note;
}

static void
run (GtkMenuItem *item, gpointer data)
{
  const gchar *command = g_object_get_data (G_OBJECT (item), "caramos-fb-command");
  const gchar *url = g_object_get_data (G_OBJECT (item), "caramos-fb-url");
  GError      *error = NULL;

  if (command != NULL)
    g_spawn_command_line_async (command, &error);
  else if (url != NULL)
    {
      GdkAppLaunchContext *context = gdk_display_get_app_launch_context (gtk_widget_get_display (GTK_WIDGET (item)));

      g_app_info_launch_default_for_uri (url, G_APP_LAUNCH_CONTEXT (context), &error);
      g_object_unref (context);
    }
  if (error != NULL)
    {
      g_warning ("caramos-feedback: %s", error->message);
      g_error_free (error);
    }
}

static GtkWidget *
item (GtkWidget *menu, GtkWidget *row, const gchar *command, const gchar *url)
{
  GtkWidget *widget = gtk_menu_item_new ();

  gtk_container_add (GTK_CONTAINER (widget), row);
  if (command != NULL)
    g_object_set_data_full (G_OBJECT (widget), "caramos-fb-command", g_strdup (command), g_free);
  if (url != NULL)
    g_object_set_data_full (G_OBJECT (widget), "caramos-fb-url", g_strdup (url), g_free);
  if (command != NULL || url != NULL)
    g_signal_connect (widget, "activate", G_CALLBACK (run), NULL);
  else  /* a title: Cinnamon's are not menu items, so they neither light up nor look disabled */
    gtk_style_context_add_class (gtk_widget_get_style_context (widget), "caramos-help-heading");
  gtk_menu_shell_append (GTK_MENU_SHELL (menu), widget);
  return widget;
}

static void
separator (GtkWidget *menu)
{
  gtk_menu_shell_append (GTK_MENU_SHELL (menu), gtk_separator_menu_item_new ());
}

GtkWidget *
fb_menu_new (GPtrArray *requests, gint64 now)
{
  GtkWidget *menu = gtk_menu_new ();
  guint      shown = 0;

  gtk_style_context_add_class (gtk_widget_get_style_context (menu), "caramos-help-popup");
  /* No room for check marks before the icons: the icons sit 18 px from the edge, as on Cinnamon (it was 41). */
  gtk_menu_set_reserve_toggle_size (GTK_MENU (menu), FALSE);
  item (menu, two_lines (themed (FB_ICON), fb_text ("Feedback & Help"),
                         fb_text ("Write to the Vietnam Linux Family community"), NULL), NULL, NULL);
  separator (menu);
  item (menu, two_lines (themed ("help-browser-symbolic"), fb_text ("Ask for help"),
                         fb_text ("Something does not work and you need advice"), NULL), "caramos-help --type os", NULL);
  item (menu, two_lines (symbolic_file ("caramos-bug-symbolic.svg", "dialog-warning-symbolic"), fb_text ("Report a bug"),
                         fb_text ("CaramOS or one of its apps does something wrong"), NULL), "caramos-help --type bug",
        NULL);
  item (menu, two_lines (themed ("chat-symbolic"), fb_text ("Send feedback"), fb_text ("An idea or a wish for CaramOS"),
                         NULL), "caramos-help --type feedback", NULL);
  item (menu, two_lines (themed ("computer-symbolic"), fb_text ("Driver Check"),
                         fb_text ("See which drivers this computer is missing"), NULL), "caramos-driver-check", NULL);
  if (requests == NULL || requests->len == 0)
    {
      gtk_widget_show_all (menu);
      return menu;
    }

  separator (menu);
  item (menu, label (fb_text ("Your requests"), "caramos-help-section", DIM), NULL, NULL);
  for (guint i = 0; i < requests->len && shown < FB_REQUESTS_SHOWN; i++)
    {
      const FbRequest *request = requests->pdata[i];
      gchar           *title, *detail;
      GtkWidget       *row;

      if (!fb_request_listed (request, now))
        continue;
      title = fb_request_title (request);
      detail = fb_shorten (request->message);
      row = two_lines (themed ("web-browser-symbolic"), title, detail, note_for (request));
      if (fb_request_finished (request))
        gtk_widget_set_opacity (row, FINISHED_DIM);
      item (menu, row, NULL, request->url);
      g_free (title);
      g_free (detail);
      shown++;
    }
  /* The others, and the ones finished long ago, are in the window. */
  if (shown < requests->len)
    {
      gchar  *all = g_strdup_printf ("%u", requests->len);
      gchar **parts = g_strsplit (fb_text ("See all %d requests"), "%d", 2);
      gchar  *text = g_strjoinv (all, parts);

      item (menu, two_lines (themed ("view-list-symbolic"), text, NULL, NULL), "caramos-help --requests", NULL);
      g_free (text);
      g_strfreev (parts);
      g_free (all);
    }
  gtk_widget_show_all (menu);
  return menu;
}
