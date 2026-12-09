"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

The stats page and linking guests to accounts.
"""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from courses.tests.fixtures import PARS
from games import services
from games.models import Game
from games.services import GameError, PlayerSpec
from games.stats import player_stats, signed, stats_dict
from golfmcp import tools

from .helpers import make_course, make_game, make_user


def play(creator, players, cards, *, holes='all', formats=('stroke',), date='2026-12-09', finish=True):
    """A game with these cards ({name: [strokes...]} in hole order), finished by default."""
    game = make_game(creator, players, formats=formats, holes=holes)
    Game.objects.filter(pk=game.pk).update(date=date)
    game.refresh_from_db()
    ids = {player.name: player.pk for player in game.players.all()}
    numbers = [hole.number for hole in game.played_holes()]
    entries = {(ids[name], number): strokes
               for name, card in cards.items() for number, strokes in zip(numbers, card)}
    services.record_scores(game, creator, entries)
    if finish:
        services.finish_game(game, creator)
    return game


def card(over_par=0, holes=18, first=1):
    """Pars for these holes, with `over_par` bogeys (or birdies when negative) on the first holes."""
    strokes = list(PARS[first - 1:first - 1 + holes])
    step = 1 if over_par >= 0 else -1
    for index in range(abs(over_par)):
        strokes[index] += step
    return strokes


class SignedTests(SimpleTestCase):
    def test_golf_notation(self):
        self.assertEqual([signed(0), signed(0.04), signed(2.34), signed(-1.5)], ['E', 'E', '+2.3', '−1.5'])


class StatsTests(TestCase):
    def setUp(self):
        self.ray = make_user('ray', first_name='Ray')
        self.mike = make_user('mike', first_name='Mike')

    def test_no_rounds(self):
        stats = player_stats(self.ray)
        self.assertEqual((stats.rounds, stats.games_finished, stats.trend), ([], 0, None))
        self.client.force_login(self.ray)
        self.assertContains(self.client.get(reverse('stats')), 'No rounds to count yet')

    def test_one_round(self):
        play(self.ray, [self.ray, self.mike], {'Ray': card(1), 'Mike': card(8)})
        stats = player_stats(self.ray)
        [group] = stats.groups
        self.assertEqual((group.holes, group.count, group.average, group.average_to_par), (18, 1, 73, '+1.0'))
        self.assertEqual((group.best.gross, group.best.to_par_text), (73, '+1'))
        self.assertEqual(stats.holes_played, 18)
        scoring = {key: count for key, _, count, _ in stats.scoring}
        self.assertEqual(scoring, {'eagle': 0, 'birdie': 0, 'par': 17, 'bogey': 1, 'double': 0})
        self.assertEqual([(par, round(average, 2), holes) for par, average, holes in stats.par_averages],
                         [(3, 3.0, 4), (4, 4.1, 10), (5, 5.0, 4)])
        self.assertEqual(stats.wins, [('Stroke play', 1)])
        self.assertEqual(player_stats(self.mike).wins, [])

    def test_only_finished_full_cards_count(self):
        play(self.ray, [self.ray], {'Ray': card()[:17]})                 # a hole missing
        play(self.ray, [self.ray], {'Ray': card()}, finish=False)         # not finished
        team_game = make_game(self.ray, [PlayerSpec(user=self.ray, team='A'), PlayerSpec(guest_name='Al', team='A')],
                              formats=('scramble',))
        services.finish_game(team_game, self.ray)
        stats = player_stats(self.ray)
        self.assertEqual((len(stats.rounds), stats.games_finished), (0, 2))

    def test_nine_hole_rounds_are_their_own_group(self):
        play(self.ray, [self.ray], {'Ray': card(2)})
        play(self.ray, [self.ray], {'Ray': card(3, holes=9, first=10)}, holes='back', date='2026-12-10')
        stats = player_stats(self.ray)
        self.assertEqual([(g.holes, g.count) for g in stats.groups], [(18, 1), (9, 1)])
        self.assertEqual(stats.rounds[0].holes, 9)                        # newest first
        self.assertEqual(stats.rounds[0].per_18, 6)

    def test_trend_compares_recent_rounds_with_the_ones_before(self):
        for day, over in ((1, 10), (2, 10), (3, 4), (4, 4)):
            play(self.ray, [self.ray], {'Ray': card(over)}, date=f'2026-12-0{day}')
        trend = player_stats(self.ray).trend
        self.assertEqual((trend.rounds, trend.recent, trend.before), (2, 4, 10))
        self.assertEqual(trend.summary,
                         'Your last 2 rounds average +4.0 per 18 holes, 6.0 strokes better than the 2 before.')

    def test_page_and_mcp_numbers(self):
        play(self.ray, [self.ray, self.mike], {'Ray': card(-2), 'Mike': card(5)})
        self.client.force_login(self.ray)
        response = self.client.get(reverse('stats'))
        self.assertContains(response, 'Average 18-hole score')
        self.assertContains(response, '70.0')
        self.assertContains(response, 'Stroke play 1')
        data = tools.get_my_stats(self.ray)
        self.assertEqual(stats_dict(player_stats(self.ray)), data)
        self.assertEqual(data['by_round_length'][0]['best']['to_par'], '−2')
        self.assertEqual(data['scoring']['Birdie'], {'holes': 2, 'percent': 11.1})

    def test_login_required(self):
        response = self.client.get(reverse('stats'))
        self.assertEqual(response.status_code, 302)


class GuestLinkTests(TestCase):
    def setUp(self):
        self.ray = make_user('ray', first_name='Ray')
        self.sam = make_user('sam', first_name='Sam')
        self.course, self.blue = make_course()

    def game(self, creator, players, **kwargs):
        return make_game(creator, players, course=self.course, tee=self.blue, **kwargs)

    def test_guest_names_are_per_creator_and_ignore_capitals(self):
        self.game(self.ray, [self.ray, 'Sam'])
        self.game(self.ray, [self.ray, 'sam', 'Bob'])
        mike = make_user('mike')
        self.game(mike, [mike, 'Zed'])
        names = {g['name'].lower(): g['games'] for g in services.guest_names(self.ray)}
        self.assertEqual(names, {'sam': 2, 'bob': 1})

    def test_link_guest_everywhere(self):
        played = play(self.ray, [self.ray, 'Sam'], {'Ray': card(), 'Sam': card(4)})
        later = self.game(self.ray, [self.ray, 'SAM'])
        already = self.game(self.ray, [self.ray, self.sam, PlayerSpec(guest_name='Sam')])
        mike = make_user('mike')
        others = self.game(mike, [mike, 'Sam'])

        linked, skipped = services.link_guest(self.ray, ' sam ', self.sam)
        self.assertEqual((linked, skipped), (2, [already]))
        self.assertEqual(set(Game.objects.visible_to(self.sam)), {played, later, already})
        self.assertTrue(others.players.filter(guest_name='Sam', user=None).exists())   # not Ray's game
        player = played.players.get(user=self.sam)
        self.assertEqual((player.guest_name, player.name), ('', 'Sam'))
        self.assertEqual(player_stats(self.sam).rounds[0].gross, 76)          # the round now counts for Sam

    def test_unknown_guest_or_user(self):
        with self.assertRaisesMessage(GameError, 'no guest called "Sam"'):
            services.link_guest(self.ray, 'Sam', self.sam)
        with self.assertRaisesMessage(GameError, 'No Golf Buddies user is called "@nobody"'):
            services.find_user('@nobody')
        self.assertEqual(services.find_user(' @SAM '), self.sam)

    def test_page(self):
        self.game(self.ray, [self.ray, 'Sam'])
        self.client.force_login(self.ray)
        url = reverse('guest_list')
        self.assertContains(self.client.get(url), '1 game · last played')

        response = self.client.post(url, {'guest_name': 'Sam', 'username': '@sam'}, follow=True)
        self.assertContains(response, 'Sam is now @sam in 1 game.')
        self.assertContains(response, 'No guests in the games you set up')

        response = self.client.post(url, {'guest_name': 'Sam', 'username': 'nobody'}, follow=True)
        self.assertContains(response, 'No Golf Buddies user is called &quot;@nobody&quot;')
        self.assertContains(response, 'alert-danger')

    def test_someone_elses_guests_cant_be_linked(self):
        self.game(self.ray, [self.ray, 'Sam'])
        mike = make_user('mike')
        self.client.force_login(mike)
        response = self.client.post(reverse('guest_list'), {'guest_name': 'Sam', 'username': '@mike'}, follow=True)
        self.assertContains(response, 'no guest called')
        self.assertFalse(Game.objects.visible_to(mike).exists())

    def test_mcp_tool(self):
        self.game(self.ray, [self.ray, 'Sam'])
        with self.assertRaisesMessage(GameError, 'Your guests: Sam.'):
            tools.link_guest(self.ray, 'Samuel', '@sam')
        result = tools.link_guest(self.ray, 'sam', 'sam')
        self.assertEqual((result['now'], result['games_linked']), ('@sam', 1))
