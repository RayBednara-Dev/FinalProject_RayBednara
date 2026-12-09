"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from games import handicap as h

# Stroke indexes for holes 1-18 (the same layout the course tests use).
SI = dict(zip(range(1, 19), [10, 6, 8, 2, 16, 14, 18, 12, 4, 9, 3, 17, 11, 13, 7, 1, 15, 5]))


class RoundingTests(SimpleTestCase):
    def test_half_rounds_up(self):
        self.assertEqual(h.round_half_up(Decimal('12.5')), 13)
        self.assertEqual(h.round_half_up(Decimal('12.49')), 12)
        self.assertEqual(h.round_half_up(Decimal('-2.5')), -2)   # upward, toward +infinity
        self.assertEqual(h.round_half_up(Decimal('-2.6')), -3)


class CourseHandicapTests(SimpleTestCase):
    def test_worked_example(self):
        # 14.2 × 131/113 + (72.4 − 72) = 16.46 + 0.4 = 16.86 → 17
        self.assertEqual(h.course_handicap(Decimal('14.2'), slope=131, course_rating=Decimal('72.4'), par=72), 17)

    def test_scratch_on_hard_course(self):
        # 0 × ... + (74.1 − 72) = 2.1 → 2
        self.assertEqual(h.course_handicap(Decimal('0'), slope=140, course_rating=Decimal('74.1'), par=72), 2)

    def test_plus_handicap(self):
        # −2.3 × 125/113 + (70.1 − 72) = −2.544 − 1.9 = −4.44 → −4
        self.assertEqual(h.course_handicap(Decimal('-2.3'), slope=125, course_rating=Decimal('70.1'), par=72), -4)

    def test_nine_holes_halves_index(self):
        # 14.2/2 = 7.1 × 130/113 + (36.0 − 36) = 8.17 → 8
        self.assertEqual(
            h.course_handicap(Decimal('14.2'), slope=130, course_rating=Decimal('36.0'), par=36, nine_holes=True), 8
        )

    def test_no_index_or_missing_ratings(self):
        self.assertIsNone(h.course_handicap(None, slope=131, course_rating=Decimal('72.4'), par=72))
        self.assertEqual(h.course_handicap(Decimal('10.0'), slope=None, course_rating=None, par=72), 10)


class TeeRatingTests(SimpleTestCase):
    def tee(self, **kwargs):
        defaults = dict(number_of_holes=18, slope_rating=131, course_rating=Decimal('72.4'),
                        front_slope_rating=130, front_course_rating=Decimal('36.0'),
                        back_slope_rating=None, back_course_rating=None)
        defaults.update(kwargs)
        return SimpleNamespace(**defaults)

    def test_all_holes(self):
        self.assertEqual(h.tee_ratings_for_holes(self.tee(), 'all'), (131, Decimal('72.4')))

    def test_front_uses_front_ratings(self):
        self.assertEqual(h.tee_ratings_for_holes(self.tee(), 'front'), (130, Decimal('36.0')))

    def test_back_without_ratings_halves(self):
        self.assertEqual(h.tee_ratings_for_holes(self.tee(), 'back'), (131, Decimal('36.2')))

    def test_nine_hole_tee(self):
        tee = self.tee(number_of_holes=9, course_rating=Decimal('35.2'), slope_rating=118)
        self.assertEqual(h.tee_ratings_for_holes(tee, 'all'), (118, Decimal('35.2')))


class PlayingHandicapTests(SimpleTestCase):
    def test_allowance(self):
        self.assertEqual(h.playing_handicap(17, 100), 17)
        self.assertEqual(h.playing_handicap(17, 85), 14)    # 14.45
        self.assertEqual(h.playing_handicap(13, 90), 12)    # 11.7
        self.assertEqual(h.playing_handicap(None, 85), 0)


class AllocateStrokesTests(SimpleTestCase):
    def test_zero(self):
        self.assertEqual(set(h.allocate_strokes(0, SI).values()), {0})

    def test_five_strokes_on_hardest_five(self):
        strokes = h.allocate_strokes(5, SI)
        # SI 1-5 are holes 16, 4, 11, 9 and 18
        self.assertEqual(sorted(n for n, s in strokes.items() if s == 1), [4, 9, 11, 16, 18])
        self.assertEqual(sum(strokes.values()), 5)

    def test_over_eighteen(self):
        strokes = h.allocate_strokes(20, SI)
        self.assertEqual(strokes[16], 2)   # SI 1
        self.assertEqual(strokes[4], 2)    # SI 2
        self.assertEqual(strokes[11], 1)   # SI 3
        self.assertEqual(sum(strokes.values()), 20)

    def test_plus_handicap_gives_back_on_easiest(self):
        strokes = h.allocate_strokes(-2, SI)
        self.assertEqual(strokes[7], -1)   # SI 18
        self.assertEqual(strokes[12], -1)  # SI 17
        self.assertEqual(sum(strokes.values()), -2)

    def test_nine_holes_ranked_by_index(self):
        front = {n: SI[n] for n in range(1, 10)}   # SIs 10,6,8,2,16,14,18,12,4
        strokes = h.allocate_strokes(3, front)
        self.assertEqual(sorted(n for n, s in strokes.items() if s), [2, 4, 9])  # SI 2, 4, 6
        self.assertEqual(sum(h.allocate_strokes(11, front).values()), 11)
        self.assertEqual(h.allocate_strokes(11, front)[4], 2)   # hardest gets the 10th stroke

    def test_missing_stroke_index_goes_last(self):
        strokes = h.allocate_strokes(1, {1: None, 2: 5, 3: None})
        self.assertEqual(strokes, {1: 0, 2: 1, 3: 0})

    def test_no_holes(self):
        self.assertEqual(h.allocate_strokes(10, {}), {})


class RelativeToLowestTests(SimpleTestCase):
    def test_off_the_low(self):
        self.assertEqual(h.relative_to_lowest({'a': 12, 'b': 5, 'c': 18}), {'a': 7, 'b': 0, 'c': 13})
        self.assertEqual(h.relative_to_lowest({}), {})
