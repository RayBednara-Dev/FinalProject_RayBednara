"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Best ball, scramble and Wolf against hand-worked cards, plus recording the
Wolf's per-hole call through the service layer and the hole entry page.
"""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from games import services
from games.formats.team import scramble_handicap
from games.models import HoleDecision, HoleScore
from games.services import GameError, GamePermissionError, PlayerSpec

from .helpers import make_context, make_game, make_user

# Four holes: par 4 (SI 1), par 3 (SI 2), par 5 (SI 3), par 4 (SI 4). Par 16.
FOUR = [(4, 1), (3, 2), (5, 3), (4, 4)]
TEAMS = [(1, 'Ray & Sam', ['Ray', 'Sam']), (2, 'Mike & Bob', ['Mike', 'Bob'])]


class BestBallTests(SimpleTestCase):
    PLAYERS = [('Ray', 0, 1), ('Sam', 4, 1), ('Mike', 2, 2), ('Bob', 6, 2)]
    # 85% allowance: Ray 0, Sam 3 (holes 1-3), Mike 2 (holes 1-2), Bob 5 (2 on hole 1, 1 on the rest).
    # Net:  Ray 5,3,5,5   Sam 4,3,5,4   Mike 3,3,5,–   Bob 4,3,6,4
    CARD = {'Ray': [5, 3, 5, 5], 'Sam': [5, 4, 6, 4], 'Mike': [4, 4, 5, None], 'Bob': [6, 4, 7, 5]}

    def compute(self, scores=None, **options):
        fmt, ctx = make_context('best_ball', FOUR, self.PLAYERS, scores or self.CARD, options, teams=TEAMS)
        return fmt.compute(ctx)

    def test_net_with_a_pick_up(self):
        # Ray & Sam: 4,3,5,4 = 16 (E).  Mike & Bob: 3,3,5,4 = 15 (−1); Mike picked up on 4.
        result = self.compute()
        self.assertTrue(result.complete)
        self.assertEqual(result.summary, 'Mike & Bob win with 15 net (−1).')
        self.assertEqual(result.winners, ['Mike & Bob'])
        self.assertEqual(result.name_column, 'Team')
        self.assertEqual([(r.name, r.cells) for r in result.rows],
                         [('Mike & Bob', ['F', 15, '−1']), ('Ray & Sam', ['F', 16, 'E'])])

    def test_gross(self):
        # Ray & Sam: 5,3,5,4 = 17 (+1).  Mike & Bob: 4,4,5,5 = 18 (+2).
        result = self.compute(scoring='gross')
        self.assertEqual(result.summary, 'Ray & Sam win with 17 gross (+1).')

    def test_in_progress(self):
        result = self.compute({'Ray': [5]})
        self.assertFalse(result.complete)
        self.assertEqual(result.summary, 'Ray & Sam lead at +1 net.')
        self.assertEqual(result.rows[1].cells, ['–', '–', '–'])


class ScrambleTests(SimpleTestCase):
    PLAYERS = [('Ray', 10, 1), ('Sam', 20, 1), ('Mike', 2, 2), ('Bob', 4, 2)]

    def compute(self, team_scores, teams=TEAMS, players=None, **options):
        fmt, ctx = make_context('scramble', FOUR, players or self.PLAYERS, {}, options,
                                teams=teams, team_scores=team_scores)
        return fmt.compute(ctx)

    def test_team_handicaps(self):
        self.assertEqual(scramble_handicap([10, 20]), 7)          # 3.5 + 3.0 = 6.5 → 7
        self.assertEqual(scramble_handicap([20, 10]), 7)          # order doesn't matter
        self.assertEqual(scramble_handicap([4, 8, 12, 20]), 6)    # 1 + 1.6 + 1.8 + 2.0 = 6.4
        self.assertEqual(scramble_handicap([0, 0, 30]), 3)        # 30% / 20% / 10%
        self.assertEqual(scramble_handicap([-2, 10]), 1)          # plus 2: −0.7 + 1.5 = 0.8
        self.assertEqual(scramble_handicap([None, 9]), 1)         # no handicap = scratch
        self.assertEqual(scramble_handicap([1, 2, 3, 4, 5]), 0)   # no allowance for 5

    def test_net(self):
        # Ray & Sam hcp 7 → 2,2,2,1 strokes; 15 gross − 7 = 8 net (−8).
        # Mike & Bob hcp 1 (0.7 + 0.6) → 1 stroke on hole 1; 13 − 1 = 12 (−4).
        result = self.compute({1: [4, 3, 4, 4], 2: [3, 2, 4, 4]})
        self.assertEqual(result.summary, 'Ray & Sam win with 8 net (−8).')
        self.assertEqual(result.columns, ['Hcp', 'Thru', 'Gross', 'Net', 'To par'])
        self.assertEqual(result.rows[0].cells, ['7', 'F', 15, 8, '−8'])
        self.assertEqual(result.rows[1].cells, ['1', 'F', 13, 12, '−4'])

    def test_gross(self):
        result = self.compute({1: [4, 3, 4, 4], 2: [3, 2, 4, 4]}, scoring='gross')
        self.assertEqual(result.summary, 'Mike & Bob win with 13 gross (−3).')
        self.assertEqual(result.rows[0].cells, ['F', 13, '−3'])

    def test_one_team_against_the_course(self):
        teams = [(1, 'Ray & Sam', ['Ray', 'Sam'])]
        players = [('Ray', 10, 1), ('Sam', 20, 1)]
        # Two strokes on each of holes 1 and 2: 4 + 3 − 4 = 3 net on par 7.
        result = self.compute({1: [4, 3]}, teams=teams, players=players)
        self.assertEqual(result.summary, 'Ray & Sam are at −4 net thru 2.')
        result = self.compute({1: [4, 3, 4, 4]}, teams=teams, players=players)
        self.assertEqual(result.summary, 'Ray & Sam shot 8 net (−8).')
        self.assertEqual(result.winners, [])

    def test_team_that_has_not_started_shows_handicap(self):
        result = self.compute({1: [4]})
        self.assertEqual(result.rows[1].cells, ['1', '–', '–', '–', '–'])


class WolfTests(SimpleTestCase):
    # Rotation: Ray wolf on 1, Mike on 2, Sam on 3, Bob on 4. Ids: Ray 1, Mike 2, Sam 3, Bob 4.
    PLAYERS = [('Ray', 0), ('Mike', 0), ('Sam', 0), ('Bob', 0)]
    CARD = {'Ray': [3, 3, 5, 5], 'Mike': [5, 2, 5, 4], 'Sam': [5, 3, 6, 5], 'Bob': [4, 4, 6, 5]}
    CALLS = {1: {'call': '2'}, 2: {'call': 'lone'}, 3: {'call': 'blind'}, 4: {'call': '1'}}

    def compute(self, scores=None, decisions=None, players=None, **options):
        options.setdefault('scoring', 'gross')
        fmt, ctx = make_context('wolf', FOUR, players or self.PLAYERS, scores or self.CARD, options,
                                decisions=self.CALLS if decisions is None else decisions)
        return fmt, ctx, fmt.compute(ctx)

    def test_every_kind_of_hole(self):
        _, _, result = self.compute()
        self.assertTrue(result.complete)
        self.assertEqual(result.hole_notes, [
            (1, 'Ray (Wolf) & Mike win with 3: 2 points each.'),
            (2, 'Mike goes lone and wins with 2: 4 points.'),
            (3, 'Sam goes blind and loses, 6 to 5: 1 point each to Ray, Mike and Bob.'),
            (4, 'Mike and Sam beat the Wolf with 4: 3 points each.'),
        ])
        # Ray 2+1, Mike 2+4+1+3, Sam 3, Bob 1.
        self.assertEqual([(r.position, r.name, r.cells) for r in result.rows],
                         [('1', 'Mike', [10]), ('T2', 'Ray', [3]), ('T2', 'Sam', [3]), ('4', 'Bob', [1])])
        self.assertEqual(result.summary, 'Mike wins with 10 points.')

    def test_bonus_options(self):
        _, _, result = self.compute(lone_points=5, blind_points=8)
        self.assertEqual(result.hole_notes[1], (2, 'Mike goes lone and wins with 2: 5 points.'))

    def test_net_strokes_off_the_low(self):
        # Bob gets 2 strokes (holes 1 and 2): his 4 on hole 1 nets 3 and halves the hole.
        players = [('Ray', 0), ('Mike', 0), ('Sam', 0), ('Bob', 2)]
        _, _, result = self.compute(players=players, scoring='net')
        self.assertEqual(result.hole_notes[0], (1, 'Halved at 3: no points.'))

    def test_waiting_for_a_call(self):
        calls = {1: {'call': '2'}, 2: {'call': 'lone'}, 4: {'call': '1'}}
        _, _, result = self.compute(decisions=calls)
        self.assertFalse(result.complete)
        self.assertEqual(result.notes, ['Waiting for the Wolf\'s call on hole 3.'])
        self.assertEqual(result.summary, 'Mike leads with 9 points after 3 holes.')

    def test_bad_calls_are_ignored(self):
        _, _, result = self.compute(decisions={**self.CALLS, 2: {'call': '2'}, 3: {'call': '99'}})
        self.assertEqual(result.notes, ['Waiting for the Wolf\'s call on holes 2, 3.'])

    def test_decision_fields(self):
        fmt, ctx, _ = self.compute()
        [field] = fmt.decision_fields(ctx, 2)
        self.assertEqual(field.label, 'Mike is the Wolf')
        self.assertEqual(field.choices, (('1', 'Ray'), ('3', 'Sam'), ('4', 'Bob'),
                                         ('lone', 'Lone wolf'), ('blind', 'Blind wolf')))
        self.assertEqual(fmt.decision_fields(ctx, 5), [])   # not a hole in this game

    def test_needs_four(self):
        fmt, ctx, result = self.compute(scores={'A': [4]}, decisions={}, players=[('A', 0), ('B', 0), ('C', 0)])
        self.assertEqual(result.summary, 'Wolf needs exactly 4 players.')
        self.assertEqual(fmt.decision_fields(ctx, 1), [])


class TeamSetupTests(TestCase):
    def setUp(self):
        self.ray, self.mike = make_user('ray'), make_user('mike')

    def foursome(self, *teams):
        names = [self.ray, self.mike, 'Sam', 'Bob']
        return [
            PlayerSpec(user=p, team=t) if not isinstance(p, str) else PlayerSpec(guest_name=p, team=t)
            for p, t in zip(names, teams)
        ]

    def test_best_ball_needs_teams_of_two(self):
        make_game(self.ray, self.foursome('A', 'A', 'B', 'B'), formats=('best_ball', 'stroke'))
        with self.assertRaisesMessage(GameError, 'put every player on a team'):
            make_game(self.ray, self.foursome('A', 'A', 'B', ''), formats=('best_ball',))

    def test_scramble_rules(self):
        make_game(self.ray, self.foursome('A', 'A', 'A', 'A'), formats=('scramble',))
        with self.assertRaisesMessage(GameError, 'keeps one score per team'):
            make_game(self.ray, self.foursome('A', 'A', 'B', 'B'), formats=('scramble', 'stroke'))
        with self.assertRaisesMessage(GameError, '2 to 4 players'):
            make_game(self.ray, self.foursome('A', 'A', 'A', 'B'), formats=('scramble',))

    def test_wolf_needs_four(self):
        with self.assertRaisesMessage(GameError, 'Wolf needs at least 4 players'):
            make_game(self.ray, [self.ray, self.mike, 'Sam'], formats=('wolf',))

    def test_scramble_scores_by_team_with_team_handicap(self):
        specs = self.foursome('A', 'A', 'B', 'B')
        specs[0].handicap_index, specs[1].handicap_index = 10, 20   # course hcps ~ 12 and 23 on Blue
        game = make_game(self.ray, specs, formats=('scramble',))
        team_a = game.teams.get(name='A')
        services.record_scores(game, self.mike, {(team_a.pk, 1): 4})
        data = services.load_game_data(game)
        a_hcp = data.team_handicaps[team_a.pk]
        self.assertGreater(a_hcp, 0)
        row = next(r for r in services.build_scorecard(data)['rows'] if r['id'] == team_a.pk)
        self.assertEqual(row['course_handicap'], a_hcp)
        self.assertEqual(row['cells'][0]['strokes'], 4)

    def test_cant_switch_to_scramble_once_player_scores_are_in(self):
        game = make_game(self.ray, self.foursome('A', 'A', 'B', 'B'), formats=('best_ball',))
        player = game.players.first()
        services.record_scores(game, self.ray, {(player.pk, 1): 5})
        with self.assertRaisesMessage(GameError, 'Scores are already in'):
            services.update_game(
                game, self.ray, tee=game.tee, date=game.date, holes=game.holes,
                players=[PlayerSpec(user=p.user, guest_name=p.guest_name, team=p.team.name, existing_id=p.pk)
                         for p in game.players.select_related('user', 'team')],
                formats=[services.FormatChoice('scramble')],
            )


class WolfCallServiceTests(TestCase):
    def setUp(self):
        self.ray, self.mike, self.stranger = make_user('ray'), make_user('mike'), make_user('stranger')
        self.game = make_game(self.ray, [self.ray, self.mike, 'Sam', 'Bob'], formats=('wolf', 'skins'))
        self.ray_p, self.mike_p, self.sam_p, self.bob_p = self.game.players.all()

    def test_hole_decisions(self):
        [panel] = services.hole_decisions(self.game, 2)
        self.assertEqual(panel['format'].key, 'wolf')
        self.assertTrue(panel['fields'][0].label.endswith('is the Wolf'))
        self.assertEqual(panel['values'], {})

    def test_record_by_value_or_label(self):
        services.record_decisions(self.game, self.mike, 1, {'wolf': {'call': 'Lone wolf'}})
        self.assertEqual(HoleDecision.objects.get().data, {'call': 'lone'})
        services.record_decisions(self.game, self.mike, 1, {'wolf': {'call': 'sam'}})
        self.assertEqual(HoleDecision.objects.get().data, {'call': str(self.sam_p.pk)})
        services.record_decisions(self.game, self.mike, 1, {'wolf': {'call': ''}})
        self.assertFalse(HoleDecision.objects.exists())

    def test_bad_calls(self):
        with self.assertRaisesMessage(GameError, '"Nobody" isn\'t a choice'):
            services.record_decisions(self.game, self.ray, 1, {'wolf': {'call': 'Nobody'}})
        with self.assertRaisesMessage(GameError, 'Nothing to decide for "skins"'):
            services.record_decisions(self.game, self.ray, 1, {'skins': {'call': 'lone'}})
        with self.assertRaisesMessage(GameError, 'Hole 19 isn\'t part of this game'):
            services.record_decisions(self.game, self.ray, 19, {'wolf': {'call': 'lone'}})
        with self.assertRaises(GamePermissionError):
            services.record_decisions(self.game, self.stranger, 1, {'wolf': {'call': 'lone'}})
        services.finish_game(self.game, self.ray)
        with self.assertRaisesMessage(GameError, 'finished'):
            services.record_decisions(self.game, self.ray, 1, {'wolf': {'call': 'lone'}})
        self.assertFalse(HoleDecision.objects.exists())

    def test_hole_page_saves_call_with_scores(self):
        self.client.force_login(self.mike)
        url = reverse('hole_entry', args=[self.game.pk, 1])
        page = self.client.get(url)
        self.assertContains(page, 'is the Wolf')
        self.assertContains(page, 'Blind wolf')
        scores = {f'score-{p.pk}': '4' for p in (self.ray_p, self.mike_p, self.sam_p, self.bob_p)}
        response = self.client.post(url, {**scores, 'd-wolf-call': str(self.bob_p.pk), 'go': 'next'})
        self.assertRedirects(response, reverse('hole_entry', args=[self.game.pk, 2]))
        self.assertEqual(HoleDecision.objects.get(hole_number=1).data, {'call': str(self.bob_p.pk)})
        self.assertEqual(HoleScore.objects.count(), 4)
        # The saved call is ticked when the page comes back.
        [decision] = self.client.get(url).context['decisions']
        ticked = [label for value, label, checked in decision['choices'] if checked]
        self.assertEqual(ticked, ['Bob'])
        self.assertFalse(decision['undecided'])

    def test_bad_call_saves_nothing(self):
        self.client.force_login(self.mike)
        url = reverse('hole_entry', args=[self.game.pk, 1])
        response = self.client.post(url, {f'score-{self.ray_p.pk}': '4', 'd-wolf-call': 'everyone', 'go': 'next'},
                                    follow=True)
        self.assertContains(response, 'isn&#x27;t a choice')
        self.assertFalse(HoleScore.objects.exists())
        self.assertFalse(HoleDecision.objects.exists())
