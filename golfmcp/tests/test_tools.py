"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

The work behind each MCP tool (golfmcp/tools.py), called directly as a user.
GolfCourseAPI is faked, so no real requests are made.
"""
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from courses import services as course_services
from courses.models import Course
from courses.tests.fixtures import COURSE_ID, YARDS, FakeAPI, course_data
from games.models import Game, HoleDecision, HoleScore
from games.services import GameError, GamePermissionError, PlayerSpec
from games.tests.helpers import make_course, make_game, make_user
from golfmcp import tools


class FakeAPITestCase(TestCase):
    def setUp(self):
        self.api = FakeAPI()
        patcher = mock.patch('courses.services.get_client', side_effect=self.api.client)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ray = make_user('ray', '-2.3', first_name='Ray')


class WhoamiAndCourseTests(FakeAPITestCase):
    def test_whoami(self):
        make_game(self.ray, [self.ray, 'Mike'])
        me = tools.whoami(self.ray)
        self.assertEqual(me['username'], 'ray')
        self.assertEqual(me['handicap_index'], '+2.3')
        self.assertEqual((me['games_in_progress'], me['games_finished']), (1, 0))
        self.assertEqual(me['golfcourseapi_requests_left_today'], 35)

    def test_saved_course_found_without_using_the_api(self):
        course, _ = make_course()
        found = tools.search_courses(self.ray, '  smoky ')
        self.assertEqual([c['course_id'] for c in found['saved_courses']], [course.pk])
        self.assertNotIn('golfcourseapi_results', found)
        self.assertIn('search_golfcourseapi=true', found['note'])
        self.assertEqual(self.api.requests, [])

    def test_no_saved_match_searches_golfcourseapi(self):
        found = tools.search_courses(self.ray, 'smoky')
        self.assertEqual(found['saved_courses'], [])
        [result] = found['golfcourseapi_results']
        self.assertEqual((result['api_id'], result['saved_course_id']), (COURSE_ID, None))
        self.assertEqual(result['location'], 'Hays, KS, United States')
        self.assertEqual(len(self.api.requests), 1)

        course, _ = make_course()
        both = tools.search_courses(self.ray, 'smoky', search_golfcourseapi=True)
        self.assertEqual(both['golfcourseapi_results'][0]['saved_course_id'], course.pk)
        self.assertTrue(both['from_cache'])
        self.assertEqual(len(self.api.requests), 1)

    def test_api_problem_is_reported_not_raised(self):
        self.api.status = 401
        found = tools.search_courses(self.ray, 'smoky')
        self.assertIn('rejected the API key', found['golfcourseapi_error'])

    def test_short_query(self):
        with self.assertRaisesMessage(GameError, 'at least 3 characters'):
            tools.search_courses(self.ray, 'ab')

    def test_get_course_lists_tees(self):
        course, blue = make_course()
        detail = tools.get_course(self.ray, course_id=course.pk)
        self.assertEqual([(t['name'], t['gender']) for t in detail['tees']],
                         [('Blue', "Men's"), ('White', "Men's"), ('Red', "Women's")])
        self.assertEqual(detail['tees'][0], {
            'tee_id': blue.pk, 'name': 'Blue', 'gender': "Men's", 'holes': 18, 'par': 72, 'yards': sum(YARDS),
            'course_rating': 72.4, 'slope': 131, 'can_be_scored': True,
        })

    def test_get_course_by_api_id_imports_once(self):
        first = tools.get_course(self.ray, api_id=COURSE_ID.upper())
        self.assertTrue(first['imported_from_golfcourseapi'])
        self.assertEqual(first['golfcourseapi_requests_left_today'], 34)
        again = tools.get_course(self.ray, api_id=COURSE_ID)
        self.assertFalse(again['imported_from_golfcourseapi'])
        self.assertEqual(len(self.api.requests), 1)
        self.assertEqual(Course.objects.count(), 1)

    def test_get_course_needs_an_id(self):
        with self.assertRaisesMessage(GameError, 'Give a course_id'):
            tools.get_course(self.ray)
        with self.assertRaisesMessage(GameError, 'no saved course 999'):
            tools.get_course(self.ray, course_id=999)

    def test_favorites_and_random_pick(self):
        self.assertEqual(tools.list_favorite_courses(self.ray)['courses'], [])
        self.assertIsNone(tools.pick_random_course(self.ray)['course'])

        course, _ = make_course()
        self.ray.profile.favorite_courses.add(course)
        self.assertTrue(tools.list_favorite_courses(self.ray)['courses'][0]['favorite'])
        self.assertEqual(tools.pick_random_course(self.ray)['course']['course_id'], course.pk)

        make_game(self.ray, [self.ray], course=course, tee=course.tees.first())
        with mock.patch('games.services.timezone.localdate', return_value=Game.objects.get().date):
            pick = tools.pick_random_course(self.ray, skip_recently_played=True)
        self.assertEqual(pick['course']['course_id'], course.pk)
        self.assertIn('repeat', pick['note'])


class CreateGameTests(FakeAPITestCase):
    def setUp(self):
        super().setUp()
        self.mike = make_user('mike', '10.0', first_name='Mike')
        self.course, self.blue = make_course()

    def test_list_formats(self):
        formats = {fmt['key']: fmt for fmt in tools.list_formats(self.ray)['formats']}
        self.assertTrue({'stroke', 'stableford', 'skins', 'match', 'nassau', 'best_ball',
                         'scramble', 'wolf'} <= set(formats))
        self.assertEqual(formats['wolf']['players'], '4')
        self.assertTrue(formats['wolf']['per_hole_calls'])
        self.assertTrue(formats['scramble']['one_score_per_team'])
        self.assertTrue(formats['nassau']['needs_18_holes'])
        scoring = next(o for o in formats['skins']['options'] if o['name'] == 'scoring')
        self.assertEqual((scoring['default'], scoring['choices']), ('net', ['net', 'gross']))

    def test_create_game_with_users_guests_and_options(self):
        result = tools.create_game(
            self.ray, self.course.pk, self.blue.pk,
            players=[{'player': '@ray'}, {'player': '@Mike', 'handicap_index': 8.5},
                     {'player': 'Sam Snead', 'handicap_index': '+1.2'}, 'Bob'],
            formats=[{'key': 'stroke'}, {'key': 'Skins', 'options': {'scoring': 'gross', 'value': 5}}],
            date='2026-12-12', holes='front 9', name='Saturday',
        )
        game = Game.objects.get(pk=result['game_id'])
        self.assertTrue(result['created'])
        self.assertEqual((game.created_by, game.holes, str(game.date), game.name),
                         (self.ray, Game.FRONT_NINE, '2026-12-12', 'Saturday'))
        players = {p.name: p for p in game.players.all()}
        self.assertEqual(players['Ray'].handicap_index, Decimal('-2.3'))     # from the profile
        self.assertEqual(players['Mike'].handicap_index, Decimal('8.5'))     # given
        self.assertEqual(players['Sam Snead'].handicap_index, Decimal('-1.2'))
        self.assertIsNone(players['Bob'].handicap_index)
        skins = game.formats.get(format_key='skins')
        self.assertEqual((skins.options['scoring'], skins.options['value']), ('gross', 5))
        self.assertEqual(len(result['hole_list']), 9)

    def test_every_problem_is_listed(self):
        with self.assertRaises(GameError) as caught:
            tools.create_game(
                self.ray, self.course.pk, self.blue.pk,
                players=[{'player': '@nobody'}, {'player': 'Sam', 'handicap_index': '-3'},
                         {'player': 'Al', 'team': 'Z'}],
                formats=[{'key': 'bridge'}, {'key': 'skins', 'options': {'carry': True, 'scoring': 'both'}}],
            )
        text = ' '.join(caught.exception.errors)
        for expected in ('No Golf Buddies user is called "@nobody"', 'Sam: Write a plus handicap',
                         'Al: teams are A, B, C, D', '"bridge" isn\'t a game format',
                         'Skins has no option "carry"', 'option "scoring" must be one of: net, gross'):
            self.assertIn(expected, text)
        self.assertFalse(Game.objects.exists())

    def test_setup_rules_still_apply(self):
        with self.assertRaisesMessage(GameError, 'Wolf needs at least 4 players'):
            tools.create_game(self.ray, self.course.pk, self.blue.pk, players=['@ray', 'Mike'], formats=['wolf'])

    def test_bad_course_tee_or_holes(self):
        other = course_services.save_course(course_data(id='8m3n4p5q', club_name='Other Club'))
        with self.assertRaisesMessage(GameError, 'no saved course 999'):
            tools.create_game(self.ray, 999, self.blue.pk, players=['@ray'], formats=['stroke'])
        with self.assertRaisesMessage(GameError, f'Tee {self.blue.pk} isn\'t at Other Club'):
            tools.create_game(self.ray, other.pk, self.blue.pk, players=['@ray'], formats=['stroke'])
        with self.assertRaisesMessage(GameError, 'holes must be'):
            tools.create_game(self.ray, self.course.pk, self.blue.pk, players=['@ray'], formats=['stroke'],
                              holes='middle')


class PlayingTests(FakeAPITestCase):
    def setUp(self):
        super().setUp()
        self.mike = make_user('mike', '10.0', first_name='Mike')
        self.game = make_game(self.ray, [self.ray, self.mike, 'Sam Snead'], formats=('stroke', 'skins'))
        self.ids = {p.name: p.pk for p in self.game.players.all()}

    def test_list_and_get_game(self):
        [listed] = tools.list_my_games(self.mike)['games']
        self.assertEqual((listed['game_id'], listed['you_created_it']), (self.game.pk, False))
        self.assertEqual(listed['formats'], ['Stroke play', 'Skins'])
        self.assertEqual(tools.list_my_games(self.mike, status='finished')['games'], [])
        with self.assertRaisesMessage(GameError, 'status must be'):
            tools.list_my_games(self.mike, status='old')

        tools.enter_hole_scores(self.ray, self.game.pk, 1, {'Ray': 4})
        game = tools.get_game(self.ray, self.game.pk)
        self.assertEqual([p['name'] for p in game['players']], ['Ray', 'Mike', 'Sam Snead'])
        self.assertEqual(game['players'][0]['handicap_index'], '+2.3')
        self.assertEqual(game['scorecard'][0], {'player_id': self.ids['Ray'], 'name': 'Ray',
                                                'scores': {'1': 4}, 'total': 4})
        self.assertEqual((game['next_hole_to_score'], game['card_complete'], game['par']), (1, False, 72))
        self.assertEqual(len(game['standings']), 2)

    def test_outsiders_see_nothing(self):
        stranger = make_user('zed')
        for call in (lambda: tools.get_game(stranger, self.game.pk),
                     lambda: tools.enter_hole_scores(stranger, self.game.pk, 1, {'Ray': 4})):
            with self.assertRaisesMessage(GameError, f'no game {self.game.pk} that you\'re part of'):
                call()

    def test_enter_hole_scores_by_name(self):
        result = tools.enter_hole_scores(self.mike, self.game.pk, 1, {'@ray': 4, 'MIKE': 5, 'sam': 6})
        self.assertEqual((result['saved'], result['next_hole_to_score']), (3, 2))
        self.assertEqual(HoleScore.objects.get(player_id=self.ids['Sam Snead'], hole_number=1).strokes, 6)
        self.assertEqual(Game.objects.get().status, Game.IN_PROGRESS)
        # Entering again replaces it; null clears it.
        tools.enter_hole_scores(self.mike, self.game.pk, 1, {str(self.ids['Sam Snead']): 5, 'Ray': None})
        self.assertEqual(HoleScore.objects.get(player_id=self.ids['Sam Snead'], hole_number=1).strokes, 5)
        self.assertFalse(HoleScore.objects.filter(player_id=self.ids['Ray']).exists())

    def test_unknown_or_ambiguous_player(self):
        with self.assertRaisesMessage(GameError, '"Tiger" isn\'t a player in this game. The players are: Ray (id'):
            tools.enter_hole_scores(self.ray, self.game.pk, 1, {'Tiger': 4})
        game = make_game(self.ray, ['Sam Snead', 'Sam Jones'])
        with self.assertRaisesMessage(GameError, '"Sam" could be more than one player'):
            tools.enter_hole_scores(self.ray, game.pk, 1, {'Sam': 4})
        with self.assertRaisesMessage(GameError, 'Hole 19 isn\'t part of this game (holes 1-18)'):
            tools.enter_hole_scores(self.ray, self.game.pk, 19, {'Ray': 4})
        with self.assertRaisesMessage(GameError, 'between 1 and 20'):
            tools.enter_hole_scores(self.ray, self.game.pk, 1, {'Ray': 0})

    def test_enter_scorecard(self):
        result = tools.enter_scorecard(self.ray, self.game.pk, {
            'Ray': [4, 5, 4], 'Mike': [5, None, 5], 'Sam Snead': [],
        })
        self.assertEqual(result['saved'], 5)
        self.assertFalse(HoleScore.objects.filter(player_id=self.ids['Mike'], hole_number=2).exists())
        with self.assertRaisesMessage(GameError, '19 scores given, but this game has 18 holes'):
            tools.enter_scorecard(self.ray, self.game.pk, {'Ray': [4] * 19})

    def test_back_nine_card_starts_at_hole_10(self):
        game = make_game(self.ray, [self.ray], holes='back')
        tools.enter_scorecard(self.ray, game.pk, {'Ray': [4, 4]})
        self.assertEqual(sorted(HoleScore.objects.filter(player__game=game).values_list('hole_number', flat=True)),
                         [10, 11])

    def test_get_hole(self):
        hole = tools.get_hole(self.ray, self.game.pk, 4)        # stroke index 2
        self.assertEqual((hole['par'], hole['stroke_index'], hole['yards']), (4, 2, 420))
        strokes = {row['name']: row['handicap_strokes_here'] for row in hole['scores']}
        self.assertEqual(strokes['Mike'], 1)
        self.assertEqual(strokes['Sam Snead'], 0)               # a guest with no index
        self.assertEqual(hole['calls_to_make'], [])

    def test_finished_game_is_locked(self):
        Game.objects.filter(pk=self.game.pk).update(status=Game.FINISHED)
        with self.assertRaisesMessage(GameError, 'This game is finished'):
            tools.enter_hole_scores(self.ray, self.game.pk, 1, {'Ray': 4})


class TeamAndWolfTests(FakeAPITestCase):
    def test_scramble_scores_go_to_teams(self):
        game = make_game(self.ray, [PlayerSpec(user=self.ray, team='A'), PlayerSpec(guest_name='Mike', team='A'),
                                    PlayerSpec(guest_name='Sam', team='B'), PlayerSpec(guest_name='Bob', team='B')],
                         formats=('scramble',))
        result = tools.enter_hole_scores(self.ray, game.pk, 1, {'Team A': 4, 'sam': 5})
        self.assertEqual(result['saved'], 2)
        scores = dict(HoleScore.objects.filter(team__game=game).values_list('team__name', 'strokes'))
        self.assertEqual(scores, {'A': 4, 'B': 5})
        self.assertEqual(tools.get_game(self.ray, game.pk)['scores_are_kept'], 'per team')

    def test_wolf_calls(self):
        game = make_game(self.ray, [self.ray, 'Mike', 'Sam', 'Bob'], formats=('stroke', 'wolf'))
        [call] = tools.get_hole(self.ray, game.pk, 1)['calls_to_make']
        self.assertEqual(call['question'], 'Ray is the Wolf')
        self.assertEqual(call['choices'], ['Mike', 'Sam', 'Bob', 'Lone wolf', 'Blind wolf'])
        self.assertIsNone(call['current'])

        result = tools.record_hole_decision(self.ray, game.pk, 1, 'mike')
        self.assertEqual(result['answer'], 'Mike')
        mike = game.players.get(guest_name='Mike')
        self.assertEqual(HoleDecision.objects.get().data, {'call': str(mike.pk)})

        self.assertEqual(tools.record_hole_decision(self.ray, game.pk, 1, 'lone', format_key='Wolf')['answer'],
                         'Lone wolf')
        with self.assertRaisesMessage(GameError, '"Tiger" isn\'t a choice for "Ray is the Wolf"'):
            tools.record_hole_decision(self.ray, game.pk, 1, 'Tiger')
        self.assertIsNone(tools.record_hole_decision(self.ray, game.pk, 1, '')['answer'])
        self.assertFalse(HoleDecision.objects.exists())
        # Hole 2: Mike is the Wolf and Ray is a choice, by @username too.
        self.assertEqual(tools.record_hole_decision(self.ray, game.pk, 2, '@ray')['answer'], 'Ray')

    def test_no_call_needed(self):
        game = make_game(self.ray, [self.ray, 'Mike'])
        with self.assertRaisesMessage(GameError, 'No format in this game needs a call on hole 1'):
            tools.record_hole_decision(self.ray, game.pk, 1, 'Mike')


class ResultsTests(FakeAPITestCase):
    def setUp(self):
        super().setUp()
        self.mike = make_user('mike', '10.0', first_name='Mike')
        self.game = make_game(self.ray, [self.ray, self.mike], formats=('stroke', 'skins'), holes='front')

    def test_leaderboard(self):
        tools.enter_scorecard(self.ray, self.game.pk, {'Ray': [4] * 3, 'Mike': [5] * 3})
        board = tools.get_leaderboard(self.ray, self.game.pk)
        stroke, skins = board['leaderboards']
        self.assertEqual(stroke['format'], 'Stroke play')
        self.assertEqual(set(stroke['rows'][0]), {'position', 'player', 'thru', 'gross', 'net', 'to_par'})
        self.assertEqual({row['player'] for row in stroke['rows']}, {'Ray', 'Mike'})
        self.assertFalse(stroke['complete'])
        self.assertNotIn('hole_by_hole', skins)

        only = tools.get_leaderboard(self.ray, self.game.pk, format_key='skins', hole_by_hole=True)
        self.assertEqual([b['format_key'] for b in only['leaderboards']], ['skins'])
        self.assertTrue(only['leaderboards'][0]['hole_by_hole'])
        with self.assertRaisesMessage(GameError, 'This game isn\'t playing wolf'):
            tools.get_leaderboard(self.ray, self.game.pk, format_key='wolf')

    def test_finish_game(self):
        with self.assertRaisesMessage(GamePermissionError, 'Only the person who created this game'):
            tools.finish_game(self.mike, self.game.pk)
        with self.assertRaisesMessage(GameError, 'the first gap is on hole 1'):
            tools.finish_game(self.ray, self.game.pk)

        tools.enter_scorecard(self.ray, self.game.pk, {'Ray': [4] * 9, 'Mike': [6] * 9})
        result = tools.finish_game(self.ray, self.game.pk)
        self.assertEqual(result['status'], 'Finished')
        self.assertEqual(result['results'][0]['winners'], ['Ray'])
        self.assertTrue(Game.objects.get().is_finished)
        self.assertEqual(tools.finish_game(self.ray, self.game.pk)['status'], 'Finished')   # already done

    def test_finish_with_missing_scores_when_asked(self):
        tools.finish_game(self.ray, self.game.pk, even_if_incomplete=True)
        self.assertTrue(Game.objects.get().is_finished)
