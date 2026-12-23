# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Vietnam Linux Family
"""New moons found in a second way, only to test lunar_table.py.

lunar_table.py takes new moons from the direct series of Meeus, chapter 49.
Here the longitude of the Moon comes from chapter 47 (the main terms of the
lunar theory ELP-2000/82) and a new moon is where it equals that of the Sun.
A wrong digit in either series shows up as a difference between the two.
"""

import math

import lunar_table as gen

# Multiples of D, M, M', F, and the sine coefficient in 1e-6 degree (table 47.A).
LONGITUDE_TERMS = (
    (0, 0, 1, 0, 6288774), (2, 0, -1, 0, 1274027), (2, 0, 0, 0, 658314),
    (0, 0, 2, 0, 213618), (0, 1, 0, 0, -185116), (0, 0, 0, 2, -114332),
    (2, 0, -2, 0, 58793), (2, -1, -1, 0, 57066), (2, 0, 1, 0, 53322),
    (2, -1, 0, 0, 45758), (0, 1, -1, 0, -40923), (1, 0, 0, 0, -34720),
    (0, 1, 1, 0, -30383), (2, 0, 0, -2, 15327), (0, 0, 1, 2, -12528),
    (0, 0, 1, -2, 10980), (4, 0, -1, 0, 10675), (0, 0, 3, 0, 10034),
    (4, 0, -2, 0, 8548), (2, 1, -1, 0, -7888), (2, 1, 0, 0, -6766),
    (1, 0, -1, 0, -5163), (1, 1, 0, 0, 4987), (2, -1, 1, 0, 4036),
    (2, 0, 2, 0, 3994), (4, 0, 0, 0, 3861), (2, 0, -3, 0, 3665),
    (0, 1, -2, 0, -2689), (2, 0, -1, 2, -2602), (2, -1, -2, 0, 2390),
    (1, 0, 1, 0, -2348), (2, -2, 0, 0, 2236), (0, 1, 2, 0, -2120),
    (0, 2, 0, 0, -2069), (2, -2, -1, 0, 2048), (2, 0, 1, -2, -1773),
    (2, 0, 0, 2, -1595), (4, -1, -1, 0, 1215), (0, 0, 2, 2, -1110),
    (3, 0, -1, 0, -892), (2, 1, 1, 0, -810), (4, -1, -2, 0, 759),
    (0, 2, -1, 0, -713), (2, 2, -1, 0, -700), (2, 1, -2, 0, 691),
    (2, -1, 0, -2, 596), (4, 0, 1, 0, 549), (0, 0, 4, 0, 537),
    (4, -1, 0, 0, 520), (1, 0, -2, 0, -487), (2, 1, 0, -2, -399),
    (0, 0, 2, -2, -381), (1, 1, 1, 0, 351), (3, 0, -2, 0, -340),
    (4, 0, -3, 0, 330), (2, -1, 2, 0, 327), (0, 2, 1, 0, -323),
    (1, 1, -1, 0, 299), (2, 0, 3, 0, 294),
)


def moon_longitude(jd_tt):
    """Longitude of the Moon in degrees, mean equinox of date."""
    t = (jd_tt - 2451545.0) / 36525
    mean = 218.3164477 + t * (481267.88123421 + t * (-0.0015786 + t / 538841))
    elongation = 297.8501921 + t * (445267.1114034 + t * (-0.0018819 + t / 545868))
    sun = 357.5291092 + t * (35999.0502909 + t * (-0.0001536 + t / 24490000))
    moon = 134.9633964 + t * (477198.8675055 + t * (0.0087414 + t / 69699))
    node = 93.2720950 + t * (483202.0175233 + t * (-0.0036539 - t / 3526000))
    eccentricity = 1 - t * (0.002516 + t * 0.0000074)

    total = 0.0
    for d, m, mp, f, size in LONGITUDE_TERMS:
        angle = d * elongation + m * sun + mp * moon + f * node
        total += size * eccentricity ** abs(m) * math.sin(math.radians(angle))
    # Action of Venus, flattening of the Earth, action of Jupiter.
    total += 3958 * math.sin(math.radians(119.75 + 131.849 * t))
    total += 1962 * math.sin(math.radians(mean - node))
    total += 318 * math.sin(math.radians(53.09 + 479264.290 * t))
    return (mean + total / 1e6) % 360


def new_moon_tt_near(jd_tt):
    """The new moon nearest to a time, by position (Terrestrial Time)."""
    for _ in range(20):
        # Nutation shifts both bodies alike; the Moon has it left out.
        sun = gen.sun_apparent_longitude(jd_tt) - gen.nutation_in_longitude(jd_tt)
        ahead = (moon_longitude(jd_tt) - sun + 180) % 360 - 180
        jd_tt -= ahead * 29.530589 / 360
        if abs(ahead) < 1e-7:
            return jd_tt
    raise ArithmeticError("no convergence near JD %f" % jd_tt)
