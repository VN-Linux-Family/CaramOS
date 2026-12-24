/*
 * CaramOS Control Center for the Xfce panel: the look of CaramOS Looks in use.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * CaramOS Looks (caramos-looks, in /usr/share/caramos-ota/customize) writes the look it applied to
 * ~/.config/caramos/look/active.json, as the Python Control Center's active_look() read it. A look is in use when
 * the look engine is installed, the file is readable and its "restore" is not true (CaramOS's classic look has
 * restore true: then everything stays as it was before looks). The Control Center takes from it:
 * - "variant" (light or dark): the dark mode tile; the tile asks the engine for the other half;
 * - modules["control-center"]["use"]: "quick" lays the popup out as the new CaramOS look's quick settings, and the
 *   module's module.json may bring an accent for "Follow the theme";
 * - modules["clock"]["format"]: "date-lunar" makes the clock a date and lunar date pill, the time going to the
 *   Control Center's button.
 * The object watches the file and emits "changed" when one of these changes.
 */

#ifndef CC_LOOK_H
#define CC_LOOK_H

#include <gio/gio.h>

G_BEGIN_DECLS

#define CC_TYPE_LOOK (cc_look_get_type ())
G_DECLARE_FINAL_TYPE (CcLook, cc_look, CC, LOOK, GObject)

#define CC_LOOK_DIR "/usr/share/caramos-ota/customize"

/* The popup's distance from the screen's edge and from the panel: 4 and 0 outside the quick settings, 8 and 8 in
 * them (the new look's mockups). */
#define CC_LOOK_QUICK_EDGE 8
#define CC_LOOK_QUICK_GAP 8

/* The lunar part of the date pill on mùng 1 and rằm: the pill's only orange. */
#define CC_LOOK_LUNAR_MARK "#e8930c"

/* The look of this account (~/.config/caramos/look/active.json, CC_LOOK_DIR or CARAMOS_CC_LOOKS_DIR for tests). */
CcLook *cc_look_new (void);

/* The same with another record (ACTIVE_FILE) and another CaramOS Looks folder (LOOKS_DIR: engine.py and modules/).
 * For tests. */
CcLook *cc_look_new_with_paths (const char *active_file, const char *looks_dir);

/* A look of CaramOS Looks is in use (not the classic one). */
gboolean cc_look_active (CcLook *self);

/* CaramOS Looks is installed (its engine is there): the Control Center's last tile opens it, as on Cinnamon. */
gboolean cc_look_installed (CcLook *self);

/* The look in use as CaramOS Looks' sidebar names it, in LANGUAGE ("vi", else English; Vietnamese when the preset has
 * no name in it), without its light or dark: "CaramOS", "Kiểu Windows". Its id without a preset file; NULL with no
 * look (CaramOS's classic one). Free it. */
char *cc_look_name (CcLook *self, const char *language);

/* Its dark half is on screen; FALSE without a look. */
gboolean cc_look_dark (CcLook *self);

/* The Control Center module of the look ("quick", "win11"...); NULL without a look or without one. */
const char *cc_look_control_center (CcLook *self);

/* The look's Control Center is the quick settings ("quick"). */
gboolean cc_look_quick (CcLook *self);

/* The look's Control Center is "Kính kiểu macOS" ("tahoe"): the Tahoe layout (cc-tahoe). */
gboolean cc_look_tahoe (CcLook *self);

/* The look's clock is the date pill with the lunar date ("date-lunar"). */
gboolean cc_look_date_lunar (CcLook *self);

/* The accent its Control Center module brings (a name of CC_ACCENTS: "green", "blue"...), NULL when none. */
const char *cc_look_accent (CcLook *self);

/* The popup's distance from the screen's edge and from the panel, in pixels. */
int cc_look_popup_edge (CcLook *self);
int cc_look_popup_gap (CcLook *self);

/* The command that switches the look to its dark or light half: python3 -I <engine.py> variant dark|light. Free with
 * g_strfreev. */
char **cc_look_variant_argv (CcLook *self, gboolean dark);

/* The command that makes the strip of the look's bars again at the screen's width, when the screen has another one now:
 * python3 -I <session.py> strip-width (CaramOS Looks' xfce.strips_to_screen). NULL without a look in use. Free with
 * g_strfreev. */
char **cc_look_strip_width_argv (CcLook *self);

/* Runs that command in a session of its own (a look that moves the bars restarts xfce4-panel, and this plugin with
 * it). While it runs, cc_look_pending is TRUE and cc_look_dark answers the half asked for; when it ends the record is
 * read again and "changed" is emitted. FALSE, and nothing changes, when it could not start or one already runs. */
gboolean cc_look_set_dark (CcLook *self, gboolean dark);
gboolean cc_look_pending (CcLook *self);

/* Reads the record again now (the file monitor does it by itself). */
void cc_look_reload (CcLook *self);

/* The date pill's text for NOW, as Pango markup: "16/12  <span weight="normal" alpha="62%">8/11 âm</span>" ("âm" only in
 * Vietnamese, LANGUAGE as in cc_lunar_is_vietnamese); on mùng 1 and rằm the lunar part is CC_LOOK_LUNAR_MARK. VERTICAL
 * (a taskbar down the side of the screen): the lunar date under the date, without "âm", so no line is wider than the
 * bar. The date alone for a day without a lunar date (cc_lunar_date). Free with g_free. */
char *cc_look_date_pill_markup (GDateTime *now, const char *language, gboolean vertical);

G_END_DECLS

#endif
