"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Tests for the format framework and the stroke play engine.
"""
from django.test import SimpleTestCase

from games.formats import GameFormat, Option, get_format
from games.formats.base import join_names, positions, to_par

from .helpers import make_context

# A three-hole course: par 4 (SI 2), par 3 (SI 3), par 5 (SI 1).
HOLES = [(4, 2), (3, 3), (5, 1)]


class HelperTests(SimpleTestCase):
    def test_to_par(self):
        self.assertEqual([to_par(0), to_par(3), to_par(-2)], ['E', '+3', '−2'])

    def test_positions_with_ties(self):
        self.assertEqual(positions([-2, -1, -1, 3]), ['1', 'T2', 'T2', '4'])
        self.assertEqual(positions([]), [])

    def test_join_names(self):
        self.assertEqual(join_names(['Ray']), 'Ray')
        self.assertEqual(join_names(['Ray', 'Mike']), 'Ray and Mike')
        self.assertEqual(join_names(['A', 'B', 'C']), 'A, B and C')


class OptionTests(SimpleTestCase):
    def setUp(self):
        class Demo(GameFormat):
            key = 'demo'
            name = 'Demo'
            options = (
                Option('mode', 'Mode', 'choice', 'net', choices=(('net', 'Net'), ('gross', 'Gross'))),
                Option('pct', 'Allowance', 'int', 100, min_value=0, max_value=100),
                Option('carry', 'Carry over', 'bool', True),
            )
        self.fmt = Demo()

    def test_defaults(self):
        self.assertEqual(self.fmt.resolve_options(), {'mode': 'net', 'pct': 100, 'carry': True})

    def test_coercion_and_clamping(self):
        resolved = self.fmt.resolve_options({'mode': 'bogus', 'pct': '150', 'carry': 'on'})
        self.assertEqual(resolved, {'mode': 'net', 'pct': 100, 'carry': True})
        self.assertEqual(self.fmt.resolve_options({'pct': 'abc', 'carry': False})['pct'], 100)
        self.assertFalse(self.fmt.resolve_options({'carry': False})['carry'])


class ValidateSetupTests(SimpleTestCase):
    def setUp(self):
        class TeamDemo(GameFormat):
            key = 'teamdemo'
            name = 'Team demo'
            min_players = 4
            max_players = 4
            team_size = 2
            team_count = 2
        self.fmt = TeamDemo()

    def test_good_lineup(self):
        self.assertEqual(self.fmt.validate_setup(4, [2, 2], 0), [])

    def test_problems(self):
        errors = self.fmt.validate_setup(3, [2, 1], 0)
        self.assertTrue(any('at least 4' in e for e in errors))
        self.assertTrue(any('teams of exactly 2' in e for e in errors))
        self.assertTrue(any('every player on a team' in e for e in self.fmt.validate_setup(4, [2], 2)))
        self.assertTrue(any('exactly 2 teams' in e for e in self.fmt.validate_setup(4, [2], 2)))


class StrokePlayTests(SimpleTestCase):
    def compute(self, players, scores, **options):
        fmt, ctx = make_context('stroke', HOLES, players, scores, options)
        return fmt.compute(ctx)

    def test_registered(self):
        self.assertEqual(get_format('stroke').name, 'Stroke play')

    def test_net_tie(self):
        # Ray (0) shoots 4-3-5 = 12 (E). Mike (3) gets a stroke a hole: 5-4-6 = 15 gross, 12 net.
        result = self.compute([('Ray', 0), ('Mike', 3)], {'Ray': [4, 3, 5], 'Mike': [5, 4, 6]})
        self.assertTrue(result.complete)
        self.assertEqual(result.winners, ['Ray', 'Mike'])
        self.assertEqual(result.summary, 'Ray and Mike tie at 12 net (E).')
        self.assertEqual([r.position for r in result.rows], ['T1', 'T1'])
        self.assertEqual(result.rows[1].cells, ['F', 15, 12, 'E'])

    def test_gross(self):
        result = self.compute([('Ray', 0), ('Mike', 3)], {'Ray': [4, 3, 5], 'Mike': [5, 4, 6]}, rank_by='gross')
        self.assertEqual(result.winners, ['Ray'])
        self.assertEqual(result.summary, 'Ray wins with 12 gross (E).')
        self.assertEqual(result.rows[1].cells[-1], '+3')

    def test_allowance(self):
        # At 0% nobody gets strokes, so Ray wins outright.
        result = self.compute([('Ray', 0), ('Mike', 3)], {'Ray': [4, 3, 5], 'Mike': [5, 4, 6]}, allowance=0)
        self.assertEqual(result.winners, ['Ray'])

    def test_partial_round_ranks_by_to_par(self):
        # Mike has played 2 holes at E net; Ray 3 holes at +1.
        result = self.compute([('Ray', 0), ('Mike', 3)], {'Ray': [4, 3, 6], 'Mike': [5, 4, None]})
        self.assertFalse(result.complete)
        self.assertEqual(result.winners, [])
        self.assertEqual(result.rows[0].name, 'Mike')
        self.assertEqual(result.rows[0].cells[0], '2')
        self.assertEqual(result.summary, 'Mike leads at E net.')

    def test_no_scores_and_waiting_players(self):
        result = self.compute([('Ray', 0), ('Mike', 3)], {})
        self.assertEqual(result.summary, 'No scores yet.')
        self.assertEqual([r.cells[0] for r in result.rows], ['–', '–'])

        result = self.compute([('Ray', 0), ('Mike', 3)], {'Ray': [4]})
        self.assertEqual(result.rows[-1].name, 'Mike')
        self.assertEqual(result.rows[-1].position, '')

    def test_missing_handicap_note(self):
        result = self.compute([('Ray', 0), ('Guest', None)], {'Ray': [4, 3, 5], 'Guest': [6, 5, 7]})
        self.assertIn('Guest has no handicap index', result.notes[0])
