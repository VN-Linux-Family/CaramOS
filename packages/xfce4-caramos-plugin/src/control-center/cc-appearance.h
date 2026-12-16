/*
 * CaramOS Control Center for the Xfce panel: dark mode and the accent colour.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Cinnamon switches its theme set from Cinnamon's styles.d; the Xfce edition reads the same CaramOS style (light and
 * dark GTK theme, icons, cursor) and writes it where Xfce keeps it: xsettings for GTK, icons and cursor, xfwm4 for the
 * window borders. It also tells applications through org.x.apps.portal (GTK4, Chrome, Electron), and the default
 * wallpaper follows the mode. The accent colour and the volume step are GSettings of
 * net.vietnamlinuxfamily.caramos.control-center. The object emits "changed" when the theme, the icons or one of those
 * settings change.
 */

#ifndef CC_APPEARANCE_H
#define CC_APPEARANCE_H

#include <glib-object.h>

#include "cc-look.h"

#define CC_TYPE_APPEARANCE (cc_appearance_get_type ())
G_DECLARE_FINAL_TYPE (CcAppearance, cc_appearance, CC, APPEARANCE, GObject)

typedef struct
{
  const char *name;
  const char *color; /* "#rrggbb" */
} CcAccent;

/* The accents of the colour choices, in the order of the picker. */
extern const CcAccent CC_ACCENTS[8];

CcAppearance *cc_appearance_new (void);

/* The same with other places for the three files and folders it reads: STYLES_FILE (CaramOS's styles.d file),
 * THEMES_DIRS (NULL-terminated; where an xfwm4 theme may be) and WALLPAPERS_DIR (the folder of the CaramOS
 * wallpapers). For tests. */
CcAppearance *cc_appearance_new_with_paths (const char *styles_file, const char *const *themes_dirs,
                                            const char *wallpapers_dir);

/* The look of CaramOS Looks in use (cc-look.h): while one is, dark mode is its half and "Follow the theme" its
 * accent. The appearance keeps a reference and emits "changed" when the look changes. NULL drops it. */
void cc_appearance_set_look (CcAppearance *self, CcLook *look);

gboolean cc_appearance_available (CcAppearance *self);

/* The look's engine is switching to the other half: the dark mode tile waits for it. */
gboolean cc_appearance_dark_pending (CcAppearance *self);

/* The GTK theme in use ("" when unknown). Free with g_free. */
char *cc_appearance_gtk_theme (CcAppearance *self);
gboolean cc_appearance_is_dark (CcAppearance *self);

/* Writes the other mode's theme set, the portal's colour scheme and the wallpaper of the mode, in that order: portal,
 * xsettings (theme, icons, cursor), xfwm4, xfce4-desktop. Does nothing while not available. Under a look of CaramOS
 * Looks it writes none of these: it asks the look's engine for its other half (cc_look_set_dark). */
void cc_appearance_set_dark (CcAppearance *self, gboolean dark);

/* The volume step in percent, 1 to 20 (5 when the schema has no such key). */
gboolean cc_appearance_has_volume_step (CcAppearance *self);
int cc_appearance_volume_step (CcAppearance *self);
void cc_appearance_set_volume_step (CcAppearance *self, int step);

/* The accent choice: "auto", a name of CC_ACCENTS or "custom" ("orange" without the schema). Free with g_free. */
char *cc_appearance_accent_choice (CcAppearance *self);
/* The accent as "#rrggbb". Free with g_free. */
char *cc_appearance_accent_color (CcAppearance *self);
/* The accent of the CaramOS theme set in use ("Follow the theme"), or the one a look's Control Center brings.
 * Static string. */
const char *cc_appearance_accent_for_mode (CcAppearance *self);
void cc_appearance_set_accent (CcAppearance *self, const char *choice);

/* The schema's custom-accent, the colour "Other colour…" picked ("" without the schema). Free with g_free. */
char *cc_appearance_custom_accent (CcAppearance *self);

#endif
