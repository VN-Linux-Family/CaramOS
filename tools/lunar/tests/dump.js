// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Vietnam Linux Family
//
// Prints the lunar date of every day from 1799 to 2201, and of some impossible
// dates. test_calendar.py puts it behind the lunar functions of the calendar
// applet. Runs under node and under gjs/cjs.

(function () {
    const write = typeof print === 'function' ? print : console.log;
    const lines = [];
    function show(y, m, d) {
        const r = caramosLunar(d, m, y);
        lines.push(`${y}-${m}-${d} ` + (r === null ? 'none'
            : [r.day, r.month, r.year, r.leap ? 1 : 0].join(' ')));
    }

    for (let t = Date.UTC(1799, 0, 1); t <= Date.UTC(2201, 11, 31); t += 86400000) {
        const date = new Date(t);
        show(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate());
    }
    for (const y of [1900, 2000, 2023, 2024])
        for (const [m, d] of [[0, 1], [13, 1], [2, 0], [2, 29], [2, 30], [4, 31], [1, 32]])
            show(y, m, d);
    write(lines.join('\n'));
})();
