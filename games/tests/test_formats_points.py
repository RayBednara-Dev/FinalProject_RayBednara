"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Vegas and Bingo Bango Bongo against hand-worked cards, plus Bingo Bango
Bongo's three per-hole calls through the hole entry page and the MCP tool.
"""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from games import services
from games.formats import get_format
from games.formats.vegas import vegas_number
from games.models import HoleDecision
from games.services import GameError, PlayerSpec
from golfmcp import tools

from .helpers import make_context, make_game, make_user

# Four holes: par 4 (SI 1), par 3 (SI 2), par 5 (SI 3), par 4 (SI 4). Par 16.
FOUR = [(4, 1), (3, 2), (5, 3), (4, 4)]
TEAMS = [(1, 'Ray & Sam', ['Ray', 'Sam']), (2, 'Mike & Bob', ['Mike', 'Bob'])]


class VegasNumberTests(SimpleTestCase):
    def test_numbers(self):
        self.assertEqual(vegas_number((5, 4)), 45)
        self.assertEqual(vegas_number((5, 4), flip=True), 54)
        self.assertEqual(vegas_number((4, 10)), 104)          # 10 or more goes first
        self.assertEqual(vegas_number((3, 0)), 13)            # a net 0 counts as 1


class VegasTests(SimpleTestCase):
    PLAYERS = [('Ray', 0, 1), ('Sam', 0, 1), ('Mike', 0, 2), ('Bob', 0, 2)]
    # Hole 1: 45 v 56 → Ray & Sam +11.
    # Hole 2: Ray birdies (2): 23 v 34 flipped to 43 → Ray & Sam +20.
    # Hole 3: 56 v 55 → Mike & Bob +1.   Hole 4: 46 v 44 → Mike & Bob +2.   Ray & Sam +28.
    CARD = {'Ray': [4, 2, 5, 6], 'Sam': [5, 3, 6, 4], 'Mike': [5, 4, 5, 4], 'Bob': [6, 3, 5, 4]}

    def compute(self, scores=None, players=None, teams=TEAMS, **options):
        options.setdefault('scoring', 'gross')
        fmt, ctx = make_context('vegas', FOUR, players or self.PLAYERS, scores or self.CARD, options, teams=teams)
        return fmt.compute(ctx)

    def test_hand_worked_card(self):
        result = self.compute()
        self.assertEqual(result.hole_notes, [
            (1, 'Ray & Sam 45, Mike & Bob 56: Ray & Sam +11.'),
            (2, 'Ray & Sam 23 (birdie), Mike & Bob 43 (flipped): Ray & Sam +20.'),
            (3, 'Ray & Sam 56, Mike & Bob 55: Mike & Bob +1.'),
            (4, 'Ray & Sam 46, Mike & Bob 44: Mike & Bob +2.'),
        ])
        self.assertTrue(result.complete)
        self.assertEqual(result.summary, 'Ray & Sam win by 28 points.')
        self.assertEqual(result.winners, ['Ray & Sam'])
        self.assertEqual(result.name_column, 'Team')
        self.assertEqual([(r.position, r.name, r.cells) for r in result.rows],
                         [('1', 'Ray & Sam', ['F', '+28']), ('2', 'Mike & Bob', ['F', '−28'])])

    def test_birdie_flip_off(self):
        # Hole 2 is 23 v 34: +11 instead of +20.
        result = self.compute(birdie_flip=False)
        self.assertEqual(result.hole_notes[1], (2, 'Ray & Sam 23, Mike & Bob 34: Ray & Sam +11.'))
        self.assertEqual(result.summary, 'Ray & Sam win by 19 points.')

    def test_both_teams_birdie_nothing_flips(self):
        card = {**self.CARD, 'Bob': [6, 2, 5, 4]}       # hole 2: 23 v 24
        result = self.compute(card)
        self.assertEqual(result.hole_notes[1],
                         (2, 'Ray & Sam 23 (birdie), Mike & Bob 24 (birdie): Ray & Sam +1.'))

    def test_net_strokes_off_the_low(self):
        # Bob gets a stroke on hole 1 (SI 1): his 6 nets 5, so 45 v 55 → +10.
        players = [('Ray', 0, 1), ('Sam', 0, 1), ('Mike', 0, 2), ('Bob', 1, 2)]
        result = self.compute(players=players, scoring='net')
        self.assertEqual(result.hole_notes[0], (1, 'Ray & Sam 45, Mike & Bob 55: Ray & Sam +10.'))
        self.assertEqual(result.summary, 'Ray & Sam win by 27 points.')

    def test_a_pick_up_leaves_the_hole_out(self):
        card = {**self.CARD, 'Bob': [6, 3, None, 4]}
        result = self.compute(card)
        self.assertFalse(result.complete)
        self.assertEqual(result.winners, [])
        self.assertEqual(result.summary, 'Ray & Sam lead by 29 points after 3 holes.')
        self.assertEqual(result.rows[0].cells, ['3', '+29'])

    def test_all_square(self):
        level = {'Ray': [4], 'Sam': [5], 'Mike': [5], 'Bob': [4]}
        self.assertEqual(self.compute(level).summary, 'All square after 1 hole.')
        full = {name: [4, 3, 5, 4] for name in ('Ray', 'Sam', 'Mike', 'Bob')}
        result = self.compute(full)
        self.assertEqual(result.summary, 'The teams finish all square.')
        self.assertEqual(result.winners, [])
        self.assertEqual([r.position for r in result.rows], ['T1', 'T1'])

    def test_no_scores_yet(self):
        result = self.compute({'Ray': [None]})
        self.assertEqual(result.summary, 'No holes complete yet.')
        self.assertEqual(result.rows[0].cells, ['–', '–'])

    def test_needs_two_teams_of_two(self):
        result = self.compute(teams=[(1, 'All', ['Ray', 'Sam', 'Mike', 'Bob'])])
        self.assertEqual(result.summary, 'Vegas needs two teams of two.')

    def test_line_up(self):
        vegas = get_format('vegas')
        self.assertEqual(vegas.validate_setup(4, [2, 2], 0), [])
        self.assertIn('Vegas needs exactly 2 teams.', vegas.validate_setup(6, [2, 2, 2], 0))
        self.assertIn('Vegas needs teams of exactly 2.', vegas.validate_setup(4, [3, 1], 0))


class BingoBangoBongoTests(SimpleTestCase):
    # Ids: Ray 1, Mike 2, Sam 3.
    PLAYERS = [('Ray', 18), ('Mike', 2), ('Sam', 10)]
    CALLS = {
        1: {'bingo': '1', 'bango': '2', 'bongo': '1'},
        2: {'bingo': '2', 'bango': '2', 'bongo': '2'},
        3: {'bingo': '3', 'bango': '1', 'bongo': '3'},
        4: {'bingo': '1', 'bango': '3', 'bongo': '2'},
    }

    def compute(self, decisions=None, scores=None, players=None):
        fmt, ctx = make_context('bingo_bango_bongo', FOUR, players or self.PLAYERS, scores or {}, {},
                                decisions=self.CALLS if decisions is None else decisions)
        return fmt, ctx, fmt.compute(ctx)

    def test_hand_worked_points(self):
        _, _, result = self.compute()
        self.assertTrue(result.complete)
        self.assertEqual(result.columns, ['Bingo', 'Bango', 'Bongo', 'Points'])
        # Ray: Bingo on 1 and 4, Bango on 3, Bongo on 1 → 4.  Mike: Bingo 2, Bango 1 and 2,
        # Bongo 2 and 4 → 5.  Sam: one of each on 3 and 4 → 3.
        self.assertEqual([(r.position, r.name, r.cells) for r in result.rows], [
            ('1', 'Mike', [1, 2, 2, 5]), ('2', 'Ray', [2, 1, 1, 4]), ('3', 'Sam', [1, 1, 1, 3]),
        ])
        self.assertEqual(result.summary, 'Mike wins with 5 points.')
        self.assertEqual(result.winners, ['Mike'])
        self.assertEqual(result.hole_notes[0], (1, 'Bingo Ray, Bango Mike, Bongo Ray.'))

    def test_points_still_to_give_out(self):
        calls = {1: self.CALLS[1], 2: {'bingo': '2'}}
        scores = {'Ray': [5, 4, 6], 'Mike': [4, 3, 5], 'Sam': [5, 3, 5]}     # hole 3 played, no calls
        _, _, result = self.compute(calls, scores)
        self.assertFalse(result.complete)
        self.assertEqual(result.notes, ['Points still to give out on holes 2, 3.'])
        self.assertEqual(result.summary, 'Ray and Mike lead with 2 points after 2 holes.')

    def test_tie_and_nothing_yet(self):
        calls = {n: {'bingo': '1', 'bango': '2', 'bongo': str(1 + n % 2)} for n in range(1, 5)}
        _, _, result = self.compute(calls)
        self.assertEqual(result.summary, 'Ray and Mike tie on 6 points.')
        self.assertEqual(result.winners, ['Ray', 'Mike'])
        _, _, result = self.compute({})
        self.assertEqual(result.summary, 'No points yet.')
        self.assertEqual([r.position for r in result.rows], ['', '', ''])

    def test_unknown_players_are_ignored(self):
        _, _, result = self.compute({**self.CALLS, 4: {'bingo': '99', 'bango': '3', 'bongo': '2'}})
        self.assertFalse(result.complete)
        self.assertEqual(result.notes, ['Points still to give out on hole 4.'])

    def test_decision_fields(self):
        fmt, ctx, _ = self.compute()
        fields = fmt.decision_fields(ctx, 1)
        self.assertEqual([(f.name, f.label) for f in fields], [
            ('bingo', 'Bingo: first on the green'),
            ('bango', 'Bango: closest to the pin once everyone is on'),
            ('bongo', 'Bongo: first to hole out'),
        ])
        self.assertEqual(fields[0].choices, (('1', 'Ray'), ('2', 'Mike'), ('3', 'Sam')))
        self.assertEqual(fmt.decision_fields(ctx, 5), [])


class PointsGameTests(TestCase):
    def setUp(self):
        self.ray, self.mike = make_user('ray', first_name='Ray'), make_user('mike', first_name='Mike')

    def test_vegas_game_end_to_end(self):
        specs = [PlayerSpec(user=self.ray, team='A'), PlayerSpec(guest_name='Sam', team='A'),
                 PlayerSpec(user=self.mike, team='B'), PlayerSpec(guest_name='Bob', team='B')]
        game = make_game(self.ray, specs, formats=('vegas',), holes='front')
        ids = {p.name: p.pk for p in game.players.all()}
        card = {'Ray': 4, 'Sam': 5, 'Mike': 5, 'Bob': 6}
        services.record_scores(game, self.ray, {(ids[name], 1): strokes for name, strokes in card.items()})
        [result] = services.game_results(game)
        self.assertEqual(result.key, 'vegas')
        self.assertTrue(result.summary.endswith('after 1 hole.'))
        with self.assertRaisesMessage(GameError, 'Vegas needs exactly 2 teams'):
            make_game(self.ray, [PlayerSpec(user=self.ray, team='A'), PlayerSpec(guest_name='Sam', team='A')],
                      formats=('vegas',))

    def test_bingo_bango_bongo_on_the_hole_page(self):
        game = make_game(self.ray, [self.ray, self.mike, 'Sam'], formats=('bingo_bango_bongo', 'stroke'))
        ray_p, mike_p, sam_p = game.players.all()
        self.client.force_login(self.mike)
        url = reverse('hole_entry', args=[game.pk, 1])
        page = self.client.get(url)
        self.assertContains(page, 'Bingo: first on the green')
        self.assertContains(page, 'Bongo: first to hole out')
        scores = {f'score-{p.pk}': '4' for p in (ray_p, mike_p, sam_p)}
        calls = {'d-bingo_bango_bongo-bingo': str(sam_p.pk), 'd-bingo_bango_bongo-bango': str(ray_p.pk),
                 'd-bingo_bango_bongo-bongo': str(sam_p.pk)}
        response = self.client.post(url, {**scores, **calls, 'go': 'next'})
        self.assertRedirects(response, reverse('hole_entry', args=[game.pk, 2]))
        self.assertEqual(HoleDecision.objects.get().data,
                         {'bingo': str(sam_p.pk), 'bango': str(ray_p.pk), 'bongo': str(sam_p.pk)})
        result = next(r for r in services.game_results(game) if r.key == 'bingo_bango_bongo')
        self.assertEqual(result.summary, 'Sam leads with 2 points after 1 hole.')

    def test_bingo_bango_bongo_through_mcp(self):
        game = make_game(self.ray, [self.ray, self.mike, 'Sam'], formats=('bingo_bango_bongo',))
        with self.assertRaisesMessage(GameError, 'Give call: one of bingo, bango, bongo.'):
            tools.record_hole_decision(self.ray, game.pk, 1, 'Mike')
        answer = tools.record_hole_decision(self.ray, game.pk, 1, 'Mike', call='Bingo')
        self.assertEqual((answer['question'], answer['answer']), ('Bingo: first on the green', 'Mike'))
        calls = {c['call']: c for c in tools.get_hole(self.ray, game.pk, 1)['calls_to_make']}
        self.assertEqual(list(calls), ['bingo', 'bango', 'bongo'])
        self.assertEqual(calls['bingo']['current'], 'Mike')
