/*
 * CaramOS Control Center for the Xfce panel: the test of the whole Control Center that needs xfconfd.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The same program as test-plugin.c, with only the xfconfd test. It is a binary of its own because libxfconf needs
 * leak suppressions broad enough to hide a leak in any signal handler: test-plugin runs without them.
 */

#define CC_TEST_PLUGIN_XFCONF 1
#include "test-plugin.c"
