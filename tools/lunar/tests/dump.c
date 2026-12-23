/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 Vietnam Linux Family
 *
 * Prints the result of cc-lunar-table.c for every day from 1799 to 2201, and for
 * some impossible dates.
 */
#include <limits.h>
#include <stdio.h>

#include "cc-lunar-table.h"

static void show(int y, int m, int d)
{
    struct cc_lunar_day r;

    if (cc_lunar_table_find(y, m, d, &r))
        printf("%d-%d-%d %d %d %d %d\n", y, m, d,
               r.day, r.month, r.year, r.leap ? 1 : 0);
    else
        printf("%d-%d-%d none\n", y, m, d);
}

int main(void)
{
    static const int length[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    static const int years[] = {1900, 2000, 2023, 2024};
    static const int odd[][2] = {{0, 1}, {13, 1}, {2, 0}, {2, 29}, {2, 30}, {4, 31}, {1, 32}};
    struct cc_lunar_day unused;

    for (int y = 1799; y <= 2201; y++)
        for (int m = 1; m <= 12; m++) {
            int last = length[m - 1];
            if (m == 2 && ((y % 4 == 0 && y % 100 != 0) || y % 400 == 0))
                last = 29;
            for (int d = 1; d <= last; d++)
                show(y, m, d);
        }
    for (int i = 0; i < 4; i++)
        for (int j = 0; j < 7; j++)
            show(years[i], odd[j][0], odd[j][1]);

    /* The ends of the integer range must not overflow. */
    if (cc_lunar_table_find(INT_MIN, INT_MIN, INT_MIN, &unused)
        || cc_lunar_table_find(INT_MAX, INT_MAX, INT_MAX, &unused))
        return 1;
    return 0;
}
