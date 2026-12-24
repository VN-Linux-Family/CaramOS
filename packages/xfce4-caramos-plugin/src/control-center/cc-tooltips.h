/*
 * CaramOS Control Center for the Xfce panel: the panel's tooltips, drawn and placed as Cinnamon's.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Cinnamon draws a panel's tooltips as a dark box with 2 px corners (#Tooltip of the Cinnamon theme), just past the
 * panel. GTK 3 places a tooltip by the pointer when the item is taller than 48 px, which every floating bar of CaramOS
 * Looks is: the tooltip then covers the bar's edge. Every plugin of the panel runs in the panel's process, so a
 * screen-wide style sheet and a signal emission hook reach every tooltip of the panel, and nothing outside it.
 *
 * CaramOS Looks sets, in its GTK style sheets, from the look's Cinnamon #Tooltip:
 *   @define-color caramos_tooltip_bg, caramos_tooltip_fg  its colours
 *   #caramos-panel-tooltip { border-radius: N }          its corners
 * and may set how far from the panel window the tooltip goes, as Cinnamon puts it:
 *   #caramos-panel-tooltip { margin-bottom: N }          above a panel at the bottom (N < 0: over the window's
 *                                                       see-through edge, down to the bar)
 *   #caramos-panel-tooltip { margin-top: N }             below a panel at the top
 */

#ifndef CC_TOOLTIPS_H
#define CC_TOOLTIPS_H

#include <gtk/gtk.h>

/* Where a tooltip HEIGHT px tall goes for a horizontal panel whose window is PANEL, on MONITOR: ABOVE px above the
 * window when the panel is in the lower half of the monitor, BELOW px under it otherwise, and always on the monitor.
 * FALSE, and *TOP untouched, for a vertical panel, whose tooltips GTK already puts beside it. */
gboolean cc_tooltip_top (const GdkRectangle *panel, const GdkRectangle *monitor, int height, int above, int below,
                         int *top);

/* Once per process: the panel's tooltips get the style of CSS_PATH (data/tooltips.css) and Cinnamon's place. */
void cc_tooltips_install (const char *css_path);

#endif
