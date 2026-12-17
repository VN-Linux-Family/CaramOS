/* Apps to get from the App Center for what is typed in the launcher's search ("zalo", "any desk", a Windows program
 * people know: "word"), as the CaramOS Start Menu on Cinnamon offers them (caramos-ota's start_menu_search
 * caramosSearch.js, and CaramOS Looks's copy of it): the same catalog files, the same matching, the same install
 * link. A suggestion is an LnApp with no .desktop file (path NULL) whose id is the link, caramos-app://install/<id>;
 * opening it opens the App Center on the app. */
#pragma once

#include <glib.h>

#include "ln-model.h"

G_BEGIN_DECLS

#define LN_APPCENTER_MAX 3

/* At most LN_APPCENTER_MAX apps for QUERY that are not on this computer (by the App Center's own checks, or an app
 * of the same name in MODEL's menu), the best first. A new array of borrowed LnApp, which stay valid for the life of
 * the process; empty when the App Center's catalog is not there. STRONG (may be NULL) tells whether the first was
 * asked for by its name, or as the Windows program typed. */
GPtrArray *ln_appcenter_suggest (LnModel *model, const char *query, gboolean *strong);

/* After a strong suggestion (ln_appcenter_suggest), FOUND (the menu's apps for
 * QUERY, ln_model_search) loses those that matched only inside a word or by a keyword ("zalo", a keyword of
 * Chuyển dữ liệu từ Windows): Enter opens the first result, so it opens the app typed. caramosSearch.js's WEAK_APP and
 * STRONG_SUGGESTION. */
void ln_appcenter_drop_weak (GPtrArray *found, const char *query);

/* TRUE for an LnApp of ln_appcenter_suggest. */
gboolean ln_app_is_suggestion (const LnApp *app);

/* Opens the App Center on a suggestion (caramos-app-center caramos-app://install/<id>). */
void ln_appcenter_open (const LnApp *app);

/* How well QUERY matches TEXT, the Start Menu's fieldScore of an app's name: 0 not at all, 1 a word typed whole,
 * about 0.95 a name of one word typed in two ("any desk" for AnyDesk). For the tests. */
double ln_appcenter_name_score (const char *query, const char *text);

/* Forgets the catalog read, so the next search reads it again (the tests change it). */
void ln_appcenter_reset (void);

G_END_DECLS
