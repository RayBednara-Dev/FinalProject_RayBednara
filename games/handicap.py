"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Handicap math, following the World Handicap System (WHS). Pure functions with
no database access, so they're easy to test and shared by every format.

* course_handicap(): how many strokes a handicap index is worth on a tee.
* playing_handicap(): a course handicap after a format's allowance (e.g. 85%).
* allocate_strokes(): which holes those strokes fall on, by stroke index.
"""
import math
from decimal import Decimal


def round_half_up(value):
    """WHS rounding: to the nearest whole number, with .5 rounded upward."""
    return int(math.floor(Decimal(str(value)) + Decimal('0.5')))


def course_handicap(index, *, slope, course_rating, par, nine_holes=False):
    """Course handicap = Index × Slope / 113 + (Course Rating − Par).

    For a 9-hole round the index is halved and the 9-hole rating and par are
    used. Returns None when the player has no index. Missing slope or rating
    fall back to a neutral 113 and par, which leaves just the index.
    """
    if index is None:
        return None
    index = Decimal(str(index))
    if nine_holes:
        index = index / 2
    slope = Decimal(slope or 113)
    rating = Decimal(str(course_rating)) if course_rating is not None else Decimal(par or 0)
    value = index * slope / Decimal(113) + (rating - Decimal(par or 0))
    return round_half_up(value)


def tee_ratings_for_holes(tee, holes):
    """(slope, course_rating) to use for a tee when playing `holes` ('all', 'front', 'back').

    A 9-hole round uses the API's front/back ratings when it has them, and
    otherwise half the 18-hole rating with the 18-hole slope.
    """
    if holes == 'all' or tee.number_of_holes <= 9:
        return tee.slope_rating, tee.course_rating
    if holes == 'front' and tee.front_course_rating:
        return tee.front_slope_rating or tee.slope_rating, tee.front_course_rating
    if holes == 'back' and tee.back_course_rating:
        return tee.back_slope_rating or tee.slope_rating, tee.back_course_rating
    rating = tee.course_rating / 2 if tee.course_rating is not None else None
    return tee.slope_rating, rating


def playing_handicap(course_hcp, allowance=100):
    """Apply a format's handicap allowance (percent). No handicap counts as scratch."""
    if course_hcp is None:
        return 0
    return round_half_up(Decimal(course_hcp) * Decimal(allowance) / Decimal(100))


def allocate_strokes(playing_hcp, stroke_indexes):
    """Spread a playing handicap over the holes being played.

    `stroke_indexes` maps hole number -> stroke index (1 = hardest), or None
    when the scorecard doesn't say. Holes are ranked by stroke index, so a
    9-hole round works the same way as 18. A 20 handicap over 18 holes gets
    two strokes on the two hardest holes and one everywhere else. A plus
    handicap gives strokes back, starting on the easiest holes.

    Returns {hole_number: strokes}, where strokes can be negative for plus
    handicaps.
    """
    holes = sorted(
        stroke_indexes,
        key=lambda number: (stroke_indexes[number] is None, stroke_indexes[number] or 0, number),
    )
    count = len(holes)
    if count == 0:
        return {}

    strokes = {}
    if playing_hcp >= 0:
        base, extra = divmod(playing_hcp, count)
        for rank, number in enumerate(holes, start=1):
            strokes[number] = base + (1 if rank <= extra else 0)
    else:
        base, extra = divmod(-playing_hcp, count)
        for rank, number in enumerate(holes, start=1):
            strokes[number] = -(base + (1 if rank > count - extra else 0))
    return strokes


def relative_to_lowest(handicaps):
    """Strokes 'off the low man': everyone plays off the difference to the lowest.

    `handicaps` maps any key -> playing handicap. Used by match play and other
    head-to-head formats.
    """
    if not handicaps:
        return {}
    low = min(handicaps.values())
    return {key: value - low for key, value in handicaps.items()}
