/* The hot corner of Xfce (src/hotcorner): names, when the pointer sets it off, the command it runs. */
#include <glib.h>

#include "hc-corner.h"

static void
test_names (void)
{
  HcPlace place;
  HcAction action;

  g_assert_true (hc_place_parse ("top-left", &place) && place == HC_TOP_LEFT);
  g_assert_true (hc_place_parse ("top-right", &place) && place == HC_TOP_RIGHT);
  g_assert_true (hc_place_parse ("bottom-left", &place) && place == HC_BOTTOM_LEFT);
  g_assert_true (hc_place_parse ("bottom-right", &place) && place == HC_BOTTOM_RIGHT);
  g_assert_false (hc_place_parse ("middle", &place));
  g_assert_false (hc_place_parse (NULL, &place));
  g_assert_true (hc_action_parse ("desktop", &action) && action == HC_DESKTOP);
  g_assert_true (hc_action_parse ("scale", &action) && action == HC_SCALE);
  g_assert_true (hc_action_parse ("expo", &action) && action == HC_EXPO);
  /* "system" and "none" are no corner at all: CaramOS Looks starts nothing for them. */
  g_assert_false (hc_action_parse ("none", &action));
  g_assert_false (hc_action_parse ("system", &action));
}

static void
test_once_until_it_leaves (void)
{
  HcCorner corner;

  hc_corner_init (&corner, HC_TOP_LEFT);
  g_assert_false (hc_corner_update (&corner, 300, 200, 1280, 800));
  g_assert_false (hc_corner_update (&corner, 1, 0, 1280, 800));  /* the corner is its one pixel */
  g_assert_true (hc_corner_update (&corner, 0, 0, 1280, 800));
  g_assert_false (hc_corner_update (&corner, 0, 0, 1280, 800));  /* still there: once */
  g_assert_false (hc_corner_update (&corner, 2, 3, 1280, 800));  /* a little away: not left yet */
  g_assert_false (hc_corner_update (&corner, 0, 0, 1280, 800));
  g_assert_false (hc_corner_update (&corner, HC_REARM, 0, 1280, 800));  /* along the top edge: still near */
  g_assert_false (hc_corner_update (&corner, HC_REARM, HC_REARM, 1280, 800));
  g_assert_true (hc_corner_update (&corner, 0, 0, 1280, 800));  /* left, then back */
}

static void
test_each_corner (void)
{
  HcCorner corner;

  hc_corner_init (&corner, HC_TOP_RIGHT);
  g_assert_false (hc_corner_update (&corner, 0, 0, 1280, 800));
  g_assert_true (hc_corner_update (&corner, 1279, 0, 1280, 800));
  hc_corner_init (&corner, HC_BOTTOM_LEFT);
  g_assert_false (hc_corner_update (&corner, 0, 798, 1280, 800));
  g_assert_true (hc_corner_update (&corner, 0, 799, 1280, 800));
  hc_corner_init (&corner, HC_BOTTOM_RIGHT);
  g_assert_true (hc_corner_update (&corner, 1279, 799, 1280, 800));
  /* The screen grew (a second monitor): its new corner. */
  g_assert_false (hc_corner_update (&corner, 1279, 799, 3200, 1080));
  g_assert_true (hc_corner_update (&corner, 3199, 1079, 3200, 1080));
}

static void
test_commands (void)
{
  const gchar *const *scale = hc_action_argv (HC_SCALE);
  const gchar *const *expo = hc_action_argv (HC_EXPO);

  g_assert_null (hc_action_argv (HC_DESKTOP));
  /* xfdashboard only while a corner opens it: never --daemonize, it ends when it closes. */
  g_assert_cmpstr (scale[0], ==, "xfdashboard");
  g_assert_cmpstr (expo[0], ==, "xfdashboard");
  for (const gchar *const *a = scale; *a != NULL; a++)
    g_assert_false (g_str_has_prefix (*a, "-d") || g_str_has_prefix (*a, "--daemon"));
  for (const gchar *const *a = expo; *a != NULL; a++)
    g_assert_false (g_str_has_prefix (*a, "-d") || g_str_has_prefix (*a, "--daemon"));
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/hotcorner/names", test_names);
  g_test_add_func ("/hotcorner/once-until-it-leaves", test_once_until_it_leaves);
  g_test_add_func ("/hotcorner/each-corner", test_each_corner);
  g_test_add_func ("/hotcorner/commands", test_commands);
  return g_test_run ();
}
