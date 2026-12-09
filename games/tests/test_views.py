"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.test import TestCase
from django.urls import reverse

from games import services
from games.models import Game, HoleScore

from .helpers import make_course, make_game, make_user


def setup_post(tee, players, formats=('stroke',), holes='all', **extra):
    """POST data for the game setup form. players: list of dicts with player/handicap_index/team/player_id."""
    data = {
        'tee': tee.pk, 'holes': holes, 'date': '2026-12-09', 'name': '', 'notes': '',
        'formats': list(formats),
        'players-TOTAL_FORMS': str(len(players)), 'players-INITIAL_FORMS': '0',
        'players-MIN_NUM_FORMS': '0', 'players-MAX_NUM_FORMS': '12',
    }
    for index, player in enumerate(players):
        for key in ('player', 'handicap_index', 'team', 'player_id', 'DELETE'):
            if key in player:
                data[f'players-{index}-{key}'] = player[key]
    data.update(extra)
    return data


class LoginRequiredTests(TestCase):
    def test_game_pages_require_login(self):
        ray = make_user('ray')
        game = make_game(ray, [ray])
        for url in [reverse('game_list'), reverse('game_new_course'),
                    reverse('game_new', args=[game.course.pk]), game.get_absolute_url(),
                    reverse('hole_entry', args=[game.pk, 1])]:
            with self.subTest(url=url):
                self.assertIn(reverse('login'), self.client.get(url).url)


class NewGameViewTests(TestCase):
    def setUp(self):
        self.course, self.blue = make_course()
        self.ray = make_user('ray', '14.2')
        self.mike = make_user('mike', '8.0')
        self.client.force_login(self.ray)
        self.url = reverse('game_new', args=[self.course.pk])

    def test_get_prefills_creator(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'value="@ray"')
        self.assertContains(response, 'Stroke play')
        self.assertContains(response, 'player-suggestions')

    def test_choose_course_redirects(self):
        response = self.client.get(reverse('game_new_course'), {'course': self.course.pk})
        self.assertRedirects(response, self.url)

    def test_create_with_tagged_user_and_guest(self):
        response = self.client.post(self.url, setup_post(self.blue, [
            {'player': '@ray'}, {'player': '@MIKE'}, {'player': 'Uncle Bob', 'handicap_index': '+1.0'},
        ]))
        game = Game.objects.get()
        self.assertRedirects(response, game.get_absolute_url())
        names = [p.name for p in game.players.all()]
        self.assertEqual(names, ['ray', 'mike', 'Uncle Bob'])
        self.assertEqual(str(game.players.get(guest_name='Uncle Bob').handicap_index), '-1.0')
        self.assertEqual(game.created_by, self.ray)

    def test_blank_extra_rows_and_deleted_rows_are_ignored(self):
        self.client.post(self.url, setup_post(self.blue, [
            {'player': '@ray'}, {'player': ''}, {'player': 'Gone', 'DELETE': 'on'},
        ]))
        self.assertEqual([p.name for p in Game.objects.get().players.all()], ['ray'])

    def test_unknown_username_shows_error(self):
        response = self.client.post(self.url, setup_post(self.blue, [{'player': '@ghost'}]))
        self.assertContains(response, 'No Golf Buddies user is called')
        self.assertFalse(Game.objects.exists())

    def test_service_errors_are_listed(self):
        response = self.client.post(self.url, setup_post(self.blue, [
            {'player': 'Bob'}, {'player': 'bob'},
        ]))
        self.assertContains(response, 'Two guests have the same name')
        self.assertFalse(Game.objects.exists())

    def test_format_options_are_saved(self):
        self.client.post(self.url, setup_post(
            self.blue, [{'player': '@ray'}], opt_stroke_rank_by='gross', opt_stroke_allowance='90',
        ))
        self.assertEqual(Game.objects.get().formats.get().options, {'rank_by': 'gross', 'allowance': 90})


class GamePageTests(TestCase):
    def setUp(self):
        self.ray = make_user('ray')
        self.mike = make_user('mike')
        self.stranger = make_user('stranger')
        self.game = make_game(self.ray, [self.ray, self.mike, 'Bob'])
        self.ray_p, self.mike_p, self.bob_p = self.game.players.all()

    def test_participants_see_game_strangers_get_404(self):
        for user in (self.ray, self.mike):
            self.client.force_login(user)
            self.assertContains(self.client.get(self.game.get_absolute_url()), 'Leaderboards')
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(self.game.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(reverse('hole_entry', args=[self.game.pk, 1])).status_code, 404)

    def test_tagged_player_sees_game_in_history(self):
        self.client.force_login(self.mike)
        self.assertContains(self.client.get(reverse('game_list')), self.game.display_name)
        self.assertContains(self.client.get(reverse('home')), self.game.display_name)

    def test_manage_menu_only_for_creator(self):
        self.client.force_login(self.mike)
        response = self.client.get(self.game.get_absolute_url())
        self.assertNotContains(response, 'Edit setup')
        self.assertContains(response, 'Start scoring')
        self.assertEqual(self.client.get(reverse('game_edit', args=[self.game.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('game_finish', args=[self.game.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('game_delete', args=[self.game.pk])).status_code, 403)

    def test_full_card_offers_finish_to_creator(self):
        services.record_scores(self.game, self.ray, {
            (player.pk, number): 4
            for player in (self.ray_p, self.mike_p, self.bob_p) for number in range(1, 19)
        })
        self.client.force_login(self.ray)
        response = self.client.get(self.game.get_absolute_url())
        self.assertContains(response, '🏁 Finish game')
        self.assertNotContains(response, 'Enter scores')
        # A tagged player can't finish, so they get no big button, just the card editor.
        self.client.force_login(self.mike)
        response = self.client.get(self.game.get_absolute_url())
        self.assertNotContains(response, 'Finish game')
        self.assertContains(response, 'Edit card')

    def test_new_hole_starts_everyone_at_par(self):
        self.client.force_login(self.mike)
        url = reverse('hole_entry', args=[self.game.pk, 1])
        rows = self.client.get(url).context['rows']
        par = self.game.played_holes()[0].par
        self.assertEqual([(r['strokes'], r['is_default']) for r in rows], [(par, True)] * 3)

    def test_partly_scored_hole_keeps_skips_empty(self):
        # Bob picked up on hole 1: once anyone has a score there, his box stays empty.
        services.record_scores(self.game, self.ray, {(self.ray_p.pk, 1): 5, (self.mike_p.pk, 1): 4})
        self.client.force_login(self.mike)
        rows = self.client.get(reverse('hole_entry', args=[self.game.pk, 1])).context['rows']
        self.assertEqual([(r['strokes'], r['is_default']) for r in rows], [(5, False), (4, False), (None, False)])

    def test_hole_entry_saves_and_moves_on(self):
        self.client.force_login(self.mike)
        url = reverse('hole_entry', args=[self.game.pk, 1])
        self.assertContains(self.client.get(url), 'Hole 1')
        response = self.client.post(url, {
            f'score-{self.ray_p.pk}': '5', f'score-{self.mike_p.pk}': '4',
            f'score-{self.bob_p.pk}': '', 'go': 'next',
        })
        self.assertRedirects(response, reverse('hole_entry', args=[self.game.pk, 2]))
        self.assertEqual(HoleScore.objects.count(), 2)

    def test_last_hole_returns_to_game(self):
        self.client.force_login(self.ray)
        response = self.client.post(reverse('hole_entry', args=[self.game.pk, 18]),
                                    {f'score-{self.ray_p.pk}': '4', 'go': 'done'})
        self.assertRedirects(response, self.game.get_absolute_url())

    def test_bad_score_shows_message(self):
        self.client.force_login(self.ray)
        url = reverse('hole_entry', args=[self.game.pk, 1])
        response = self.client.post(url, {f'score-{self.ray_p.pk}': '25'}, follow=True)
        self.assertContains(response, 'between 1 and 20')
        self.assertFalse(HoleScore.objects.exists())

    def test_hole_outside_game_is_404(self):
        self.client.force_login(self.ray)
        self.assertEqual(self.client.get(reverse('hole_entry', args=[self.game.pk, 19])).status_code, 404)

    def test_scorecard_edit(self):
        self.client.force_login(self.ray)
        url = reverse('scorecard_edit', args=[self.game.pk])
        self.assertContains(self.client.get(url), f'name="s-{self.bob_p.pk}-18"')
        response = self.client.post(url, {f's-{self.bob_p.pk}-3': '7', f's-{self.ray_p.pk}-18': '3'})
        self.assertRedirects(response, self.game.get_absolute_url())
        self.assertEqual(HoleScore.objects.get(player=self.bob_p).strokes, 7)

    def test_finish_locks_scores_and_reopen(self):
        self.client.force_login(self.ray)
        self.client.post(reverse('game_finish', args=[self.game.pk]))
        self.game.refresh_from_db()
        self.assertTrue(self.game.is_finished)
        response = self.client.get(reverse('hole_entry', args=[self.game.pk, 1]))
        self.assertRedirects(response, self.game.get_absolute_url())
        self.client.post(reverse('game_reopen', args=[self.game.pk]))
        self.game.refresh_from_db()
        self.assertEqual(self.game.status, Game.IN_PROGRESS)

    def test_leaderboard_partial(self):
        services.record_scores(self.game, self.ray, {(self.ray_p.pk, 1): 4})
        self.client.force_login(self.mike)
        response = self.client.get(reverse('game_leaderboard', args=[self.game.pk]))
        self.assertContains(response, 'Stroke play')
        self.assertNotContains(response, '<html')

    def test_edit_game(self):
        self.client.force_login(self.ray)
        url = reverse('game_edit', args=[self.game.pk])
        self.assertContains(self.client.get(url), f'value="{self.bob_p.pk}"')
        response = self.client.post(url, setup_post(self.game.tee, [
            {'player': '@ray', 'player_id': self.ray_p.pk},
            {'player': '@mike', 'player_id': self.mike_p.pk},
            {'player': 'Robert', 'player_id': self.bob_p.pk},
        ], name='Renamed'))
        self.assertRedirects(response, self.game.get_absolute_url())
        self.game.refresh_from_db()
        self.assertEqual(self.game.name, 'Renamed')
        self.assertTrue(self.game.players.filter(guest_name='Robert', pk=self.bob_p.pk).exists())

    def test_delete(self):
        self.client.force_login(self.ray)
        self.assertRedirects(self.client.post(reverse('game_delete', args=[self.game.pk])), reverse('game_list'))
        self.assertFalse(Game.objects.exists())


class CoursePickerSkipRecentTests(TestCase):
    def test_skip_recently_played(self):
        ray = make_user('ray')
        game = make_game(ray, [ray])   # dated 2026-12-09
        from courses import services as course_services
        from courses.tests.fixtures import course_data
        other = course_services.save_course(course_data(id='3j4b4ar8', club_name='Other Club'))
        ray.profile.favorite_courses.add(game.course, other)
        Game.objects.filter(pk=game.pk).update(date=services.timezone.localdate())
        self.client.force_login(ray)
        for _ in range(5):
            response = self.client.get(reverse('pick_course'), {'skip': '1'})
            self.assertEqual(response.context['pick'], other)
