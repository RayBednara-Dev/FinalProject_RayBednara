"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Stableford, skins, match play and Nassau, each checked against scorecards
worked out by hand (the arithmetic is in the comments).
"""
from django.test import SimpleTestCase, TestCase

from games.formats.common import MatchState
from games.formats.stableford import MODIFIED, points_for
from games.services import GameError

from .helpers import make_context, make_game, make_user

# Four holes: par 4 (SI 1), par 3 (SI 2), par 5 (SI 3), par 4 (SI 4).
FOUR = [(4, 1), (3, 2), (5, 3), (4, 4)]


class StablefordTests(SimpleTestCase):
    def compute(self, scores, players=(('A', 0), ('B', 2)), **options):
        fmt, ctx = make_context('stableford', FOUR, list(players), scores, options)
        return fmt.compute(ctx)

    def test_points_table(self):
        self.assertEqual([points_for(d) for d in (-3, -2, -1, 0, 1, 2, 5)], [5, 4, 3, 2, 1, 0, 0])
        self.assertEqual([points_for(d, MODIFIED) for d in (-3, -2, -1, 0, 1, 2, 4)], [8, 5, 2, 0, -1, -3, -3])

    def test_net(self):
        # A (0): 3,3,6,6 → birdie 3, par 2, bogey 1, double 0 = 6
        # B (2 strokes, on SI 1 and 2): 5,4,5,4 → net 4,3,5,4 → all pars = 8
        result = self.compute({'A': [3, 3, 6, 6], 'B': [5, 4, 5, 4]})
        self.assertTrue(result.complete)
        self.assertEqual(result.winners, ['B'])
        self.assertEqual(result.summary, 'B wins with 8 points.')
        self.assertEqual([r.cells for r in result.rows], [['F', 8], ['F', 6]])

    def test_gross_tie(self):
        # B gross: bogey 1, bogey 1, par 2, par 2 = 6, same as A
        result = self.compute({'A': [3, 3, 6, 6], 'B': [5, 4, 5, 4]}, scoring='gross')
        self.assertEqual(result.winners, ['A', 'B'])
        self.assertEqual(result.summary, 'A and B tie on 6 points.')

    def test_modified(self):
        # A: +2 −0 −1 −3 = −2 ; B: four net pars = 0
        result = self.compute({'A': [3, 3, 6, 6], 'B': [5, 4, 5, 4]}, system=MODIFIED)
        self.assertEqual([r.cells[1] for r in result.rows], [0, -2])

    def test_in_progress(self):
        result = self.compute({'A': [3, 3], 'B': [5]})
        self.assertFalse(result.complete)
        self.assertEqual(result.summary, 'A leads with 5 points.')


class SkinsTests(SimpleTestCase):
    PLAYERS = [('A', 0), ('B', 0), ('C', 0)]
    CARD = {'A': [4, 3, 5, 4], 'B': [4, 3, 4, 5], 'C': [3, 3, 5, 4]}

    def compute(self, scores=None, players=None, **options):
        fmt, ctx = make_context('skins', FOUR, players or self.PLAYERS, scores or self.CARD, options)
        return fmt.compute(ctx)

    def test_carryovers(self):
        # 1: C alone with 3 → 1 skin. 2: all 3s → carries. 3: B alone with 4 → 2 skins.
        # 4: A and C tie at 4 → carries, but it's the last hole → 1 unclaimed.
        result = self.compute()
        self.assertTrue(result.complete)
        self.assertEqual([(r.name, r.cells[0]) for r in result.rows], [('B', 2), ('C', 1), ('A', 0)])
        self.assertEqual(result.winners, ['B'])
        self.assertEqual(result.hole_notes[2], (3, 'B wins 2 skins with 4.'))
        self.assertIn('1 skin left unclaimed', result.notes[0])

    def test_without_carryovers_and_value(self):
        result = self.compute(carryover=False, value=5)
        # Ties are listed in player order.
        self.assertEqual([(r.name, r.cells) for r in result.rows][:2], [('B', [1, 5]), ('C', [1, 5])])
        self.assertEqual([r.position for r in result.rows], ['T1', 'T1', '3'])
        self.assertEqual(result.winners, ['B', 'C'])
        self.assertEqual(result.hole_notes[1], (2, 'Tied at 3; no skin.'))

    def test_stops_at_first_incomplete_hole(self):
        card = {'A': [4, 3, 5, 4], 'B': [4, 3, 4, 5], 'C': [3, 3, None, 4]}
        result = self.compute(card)
        self.assertFalse(result.complete)
        self.assertEqual(len(result.hole_notes), 2)
        self.assertEqual(result.summary, 'C leads with 1 thru 2; 1 riding.')

    def test_net_strokes_change_the_result(self):
        # B gets a stroke on hole 1 (SI 1): net 3 ties C's 3 → the hole carries.
        result = self.compute(players=[('A', 0), ('B', 1), ('C', 0)])
        self.assertEqual(result.hole_notes[0], (1, 'Tied at 3, carries over (1 skin riding).'))
        # Hole 3 is then worth 3 skins to B.
        self.assertEqual(result.hole_notes[2], (3, 'B wins 3 skins with 4.'))


class MatchStateTests(SimpleTestCase):
    def test_statuses(self):
        state = MatchState(total=18, margin=2, played=16)
        self.assertEqual(state.summary(['Ray', 'Mike']), 'Ray is dormie 2 thru 16.')
        self.assertEqual((state.status_for(0), state.status_for(1)), ('2 UP', '2 DN'))
        closed = MatchState(total=18, margin=-3, played=16)
        self.assertEqual(closed.summary(['Ray', 'Mike']), 'Mike wins 3 & 2.')
        self.assertEqual((closed.status_for(0), closed.status_for(1)), ('Lost 3 & 2', 'Won 3 & 2'))
        self.assertEqual((closed.points(0), closed.points(1)), (0.0, 1.0))
        halved = MatchState(total=18, margin=0, played=18)
        self.assertEqual((halved.summary(['A', 'B']), halved.points(0)), ('Match halved.', 0.5))
        self.assertIsNone(MatchState(total=18, margin=1, played=10).points(0))


FIVE_PAR_FOURS = [(4, 1), (4, 2), (4, 3), (4, 4), (4, 5)]


class MatchPlayTests(SimpleTestCase):
    def compute(self, scores, players=(('Ray', 0), ('Mike', 2)), teams=None, holes=FIVE_PAR_FOURS, **options):
        fmt, ctx = make_context('match', holes, list(players), scores, options, teams=teams)
        return fmt.compute(ctx)

    def test_net_closed_out_early(self):
        # Mike gets 2 strokes (SI 1, 2). Net: Mike 4,4,3,3 vs Ray 4,4,4,4
        # → halve, halve, Mike, Mike → 2 up with 1 to play = 2 & 1. Hole 5 never needed.
        result = self.compute({'Ray': [4, 4, 4, 4], 'Mike': [5, 5, 3, 3]})
        self.assertTrue(result.complete)
        self.assertEqual(result.summary, 'Mike wins 2 & 1.')
        self.assertEqual(result.winners, ['Mike'])
        self.assertEqual([r.cells for r in result.rows], [[0, 'Lost 2 & 1'], [2, 'Won 2 & 1']])

    def test_gross_halved(self):
        # Gross: Ray wins 1 and 2, Mike wins 3 and 4, hole 5 halved → all square.
        result = self.compute({'Ray': [4, 4, 4, 4, 4], 'Mike': [5, 5, 3, 3, 4]}, scoring='gross')
        self.assertEqual(result.summary, 'Match halved.')
        self.assertEqual(result.winners, [])
        self.assertTrue(result.complete)

    def test_in_progress_and_dormie(self):
        result = self.compute({'Ray': [3, 3, 4], 'Mike': [4, 4, 4]}, scoring='gross')
        self.assertFalse(result.complete)
        self.assertEqual(result.summary, 'Ray is dormie 2 thru 3.')

    def test_off_the_low(self):
        # Both have handicaps: 10 and 12 → only the difference (2) is given, to the 12.
        result = self.compute({'Ray': [4, 4], 'Mike': [5, 5]}, players=(('Ray', 10), ('Mike', 12)))
        self.assertEqual(result.summary, 'All square thru 2.')

    def test_better_ball(self):
        # Off the low (Ray 0): Sam 4, Mike 2, Bob 6 over 3 holes.
        # Sam 4 → 2,1,1 strokes; Mike 2 → 1,1,0; Bob 6 → 2,2,2.
        # Ray 4,4,4 / Sam 6,5,5 → net 4,4,4 → side A best 4,4,4
        # Mike 5,4,5 → 4,3,5 / Bob 7,6,5 → 5,4,3 → side B best 4,3,3
        # Halve, B, B → B wins 2 UP.
        holes = [(4, 1), (4, 2), (4, 3)]
        players = [('Ray', 0, 1), ('Sam', 4, 1), ('Mike', 2, 2), ('Bob', 6, 2)]
        teams = [(1, 'Ray & Sam', ['Ray', 'Sam']), (2, 'Mike & Bob', ['Mike', 'Bob'])]
        result = self.compute(
            {'Ray': [4, 4, 4], 'Sam': [6, 5, 5], 'Mike': [5, 4, 5], 'Bob': [7, 6, 5]},
            players=players, teams=teams, holes=holes,
        )
        self.assertEqual(result.summary, 'Mike & Bob wins 2 UP.')
        self.assertEqual(result.winners, ['Mike & Bob'])

    def test_bad_lineup(self):
        result = self.compute({}, players=(('A', 0), ('B', 0), ('C', 0)))
        self.assertIn('Needs two players', result.summary)


NASSAU_HOLES = [(4, si) for si in [10, 6, 8, 2, 16, 14, 18, 12, 4, 9, 3, 17, 11, 13, 7, 1, 15, 5]]


class NassauTests(SimpleTestCase):
    def test_three_matches(self):
        # Front: Ray wins 1-3, then halves → 3 up with 2 left after 7 = 3 & 2.
        # Back: Mike wins 10-13, halves 14-15 → 4 up with 3 left after 15 = 4 & 3.
        # Overall: Ray 3 up after 9, Mike wins 10-13 → Mike 1 up, then halves = Mike 1 UP.
        ray = [3, 3, 3] + [4] * 15
        mike = [4] * 9 + [3, 3, 3, 3] + [4] * 5
        fmt, ctx = make_context('nassau', NASSAU_HOLES, [('Ray', 0), ('Mike', 0)],
                                {'Ray': ray, 'Mike': mike}, {'scoring': 'gross'})
        result = fmt.compute(ctx)
        self.assertTrue(result.complete)
        self.assertEqual(result.rows[0].cells, ['Won 3 & 2', 'Lost 4 & 3', 'Lost 1 UP', '1'])
        self.assertEqual(result.rows[1].cells, ['Lost 3 & 2', 'Won 4 & 3', 'Won 1 UP', '2'])
        self.assertEqual(result.winners, ['Mike'])
        self.assertTrue(result.summary.startswith('Mike wins the Nassau 2–1.'))

    def test_in_progress_front_only(self):
        fmt, ctx = make_context('nassau', NASSAU_HOLES, [('Ray', 0), ('Mike', 0)],
                                {'Ray': [3, 4], 'Mike': [4, 4]}, {'scoring': 'gross'})
        result = fmt.compute(ctx)
        self.assertFalse(result.complete)
        self.assertEqual(result.rows[0].cells, ['1 UP', '–', '1 UP', '0'])
        self.assertEqual(result.summary, 'Front: Ray is 1 up thru 2 · Overall: Ray is 1 up thru 2.')


class SetupRulesTests(TestCase):
    def setUp(self):
        self.ray, self.mike = make_user('ray'), make_user('mike')

    def test_nassau_needs_eighteen(self):
        with self.assertRaisesMessage(GameError, 'Nassau needs a 18-hole round.'):
            make_game(self.ray, [self.ray, self.mike], formats=('nassau',), holes='front')

    def test_match_lineups(self):
        make_game(self.ray, [self.ray, self.mike], formats=('match', 'skins'))   # singles is fine
        with self.assertRaisesMessage(GameError, '1 against 1'):
            make_game(self.ray, [self.ray, self.mike, 'Bob'], formats=('match',))

    def test_skins_needs_two(self):
        with self.assertRaisesMessage(GameError, 'Skins needs at least 2 players'):
            make_game(self.ray, [self.ray], formats=('skins',))
