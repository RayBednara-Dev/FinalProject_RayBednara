"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from decimal import Decimal

from django.test import TestCase

from courses import services as course_services
from courses.models import TeeBox
from courses.tests.fixtures import course_data
from games import services
from games.models import Game, GamePlayer, HoleScore
from games.services import FormatChoice, GameError, GamePermissionError, PlayerSpec

from .helpers import make_course, make_game, make_user


class ResolvePlayerTextTests(TestCase):
    def test_username_and_guest(self):
        mike = make_user('Mike')
        self.assertEqual(services.resolve_player_text('@mike'), (mike, ''))
        self.assertEqual(services.resolve_player_text('  Uncle   Bob '), (None, 'Uncle Bob'))

    def test_unknown_username_and_blank(self):
        with self.assertRaisesMessage(GameError, 'No Golf Buddies user is called "@nobody"'):
            services.resolve_player_text('@nobody')
        with self.assertRaises(GameError):
            services.resolve_player_text('   ')


class CreateGameTests(TestCase):
    def setUp(self):
        self.course, self.blue = make_course()
        self.ray = make_user('ray', '14.2', first_name='Ray')
        self.mike = make_user('mike', '-1.5')

    def create(self, players, formats=('stroke',), **kwargs):
        defaults = dict(creator=self.ray, course=self.course, tee=self.blue, date='2026-12-09')
        defaults.update(kwargs)
        return services.create_game(players=players, formats=[FormatChoice(k) for k in formats], **defaults)

    def test_players_handicaps_and_formats(self):
        game = self.create([
            PlayerSpec(user=self.ray),
            PlayerSpec(user=self.mike, handicap_index=Decimal('2.0')),   # override profile
            PlayerSpec(guest_name='Uncle Bob', handicap_index=Decimal('24.0')),
            PlayerSpec(guest_name='No Index'),
        ])
        ray, mike, bob, no_index = game.players.all()
        self.assertEqual(game.status, Game.SETUP)
        self.assertEqual(ray.handicap_index, Decimal('14.2'))
        # 14.2 × 131/113 + (72.4 − 72) = 16.86 → 17
        self.assertEqual(ray.course_handicap, 17)
        self.assertEqual(mike.handicap_index, Decimal('2.0'))
        self.assertTrue(bob.is_guest)
        self.assertEqual(bob.name, 'Uncle Bob')
        self.assertIsNone(no_index.course_handicap)
        self.assertEqual(list(game.formats.values_list('format_key', flat=True)), ['stroke'])
        self.assertEqual(game.formats.get().options, {'rank_by': 'net', 'allowance': 100})

    def test_front_nine_uses_front_ratings(self):
        game = self.create([PlayerSpec(user=self.ray)], holes=Game.FRONT_NINE)
        self.assertEqual([h.number for h in game.played_holes()], list(range(1, 10)))
        # 14.2 / 2 = 7.1 × 130/113 + (36.0 − 36) = 8.17 → 8
        self.assertEqual(game.players.get().course_handicap, 8)

    def test_back_nine(self):
        game = self.create([PlayerSpec(user=self.ray)], holes=Game.BACK_NINE)
        self.assertEqual([h.number for h in game.played_holes()], list(range(10, 19)))

    def test_collects_every_problem(self):
        red = self.course.tees.get(gender=TeeBox.FEMALE)   # 9-hole tee
        with self.assertRaises(GameError) as ctx:
            self.create(
                [PlayerSpec(user=self.ray), PlayerSpec(user=self.ray),
                 PlayerSpec(guest_name='Bob'), PlayerSpec(guest_name='bob')],
                formats=('stroke', 'nope'), tee=red, holes=Game.BACK_NINE,
            )
        errors = ' '.join(ctx.exception.errors)
        self.assertIn('9-hole tee', errors)
        self.assertIn('same user', errors)
        self.assertIn('same name', errors)
        self.assertIn('Unknown game format "nope"', errors)
        self.assertFalse(Game.objects.exists())

    def test_needs_players_and_formats(self):
        with self.assertRaises(GameError) as ctx:
            self.create([], formats=())
        self.assertIn('Add at least one player.', ctx.exception.errors)
        self.assertIn('Pick at least one game format.', ctx.exception.errors)

    def test_tee_from_another_course(self):
        other_course = course_services.save_course(course_data(id='3j4b4ar8'))
        other_tee = other_course.tees.first()
        with self.assertRaisesMessage(GameError, 'different course'):
            self.create([PlayerSpec(user=self.ray)], tee=other_tee)

    def test_teams_are_created(self):
        game = self.create([PlayerSpec(user=self.ray, team='A'), PlayerSpec(user=self.mike, team='A'),
                            PlayerSpec(guest_name='Bob', team='B')])
        self.assertEqual(sorted(game.teams.values_list('name', flat=True)), ['A', 'B'])
        self.assertEqual(game.teams.get(name='A').display_name, 'Ray & mike')


class VisibilityAndPermissionTests(TestCase):
    def setUp(self):
        self.ray = make_user('ray')
        self.mike = make_user('mike')
        self.stranger = make_user('stranger')
        self.game = make_game(self.ray, [self.ray, self.mike, 'Bob'])

    def test_visible_to(self):
        self.assertIn(self.game, Game.objects.visible_to(self.ray))
        self.assertIn(self.game, Game.objects.visible_to(self.mike))
        self.assertNotIn(self.game, Game.objects.visible_to(self.stranger))

    def test_creator_not_playing_can_still_see(self):
        game = make_game(self.stranger, [self.mike], course=self.game.course, tee=self.game.tee)
        self.assertIn(game, Game.objects.visible_to(self.stranger))

    def test_permissions(self):
        self.assertTrue(self.game.can_score(self.mike))
        self.assertFalse(self.game.can_manage(self.mike))
        self.assertTrue(self.game.can_manage(self.ray))
        self.assertFalse(self.game.can_view(self.stranger))

    def test_only_creator_finishes_reopens_deletes(self):
        for action in (services.finish_game, services.reopen_game, services.delete_game):
            with self.subTest(action=action.__name__), self.assertRaises(GamePermissionError):
                action(self.game, self.mike)
        services.finish_game(self.game, self.ray)
        self.assertTrue(self.game.is_finished)
        self.assertFalse(self.game.can_score(self.ray))
        services.reopen_game(self.game, self.ray)
        self.assertEqual(self.game.status, Game.IN_PROGRESS)
        services.delete_game(self.game, self.ray)
        self.assertFalse(Game.objects.exists())


class RecordScoresTests(TestCase):
    def setUp(self):
        self.ray = make_user('ray', '10.0')
        self.mike = make_user('mike')
        self.game = make_game(self.ray, [self.ray, self.mike, 'Bob'])
        self.ray_p, self.mike_p, self.bob_p = self.game.players.all()

    def test_tagged_player_can_score_and_game_starts(self):
        saved = services.record_scores(self.game, self.mike, {
            (self.ray_p.pk, 1): 5, (self.mike_p.pk, 1): '4', (self.bob_p.pk, 1): None,
        })
        self.assertEqual(saved, 2)
        self.game.refresh_from_db()
        self.assertEqual(self.game.status, Game.IN_PROGRESS)
        self.assertEqual(HoleScore.objects.get(player=self.mike_p, hole_number=1).strokes, 4)

    def test_update_and_clear(self):
        services.record_scores(self.game, self.ray, {(self.ray_p.pk, 1): 5})
        services.record_scores(self.game, self.ray, {(self.ray_p.pk, 1): 6})
        self.assertEqual(HoleScore.objects.get(player=self.ray_p).strokes, 6)
        services.record_scores(self.game, self.ray, {(self.ray_p.pk, 1): ''})
        self.assertFalse(HoleScore.objects.exists())

    def test_rejects_bad_input_without_saving_any(self):
        with self.assertRaises(GameError) as ctx:
            services.record_scores(self.game, self.ray, {
                (self.ray_p.pk, 1): 5, (self.ray_p.pk, 19): 4, (self.mike_p.pk, 2): 0,
                (self.mike_p.pk, 3): 'abc', (9999, 1): 4,
            })
        self.assertEqual(len(ctx.exception.errors), 4)
        self.assertFalse(HoleScore.objects.exists())

    def test_stranger_and_finished(self):
        stranger = make_user('stranger')
        with self.assertRaises(GamePermissionError):
            services.record_scores(self.game, stranger, {(self.ray_p.pk, 1): 5})
        services.finish_game(self.game, self.ray)
        with self.assertRaisesMessage(GameError, 'finished'):
            services.record_scores(self.game, self.ray, {(self.ray_p.pk, 1): 5})

    def test_results_and_scorecard(self):
        entries = {}
        for number in range(1, 19):
            entries[(self.ray_p.pk, number)] = 5
            entries[(self.mike_p.pk, number)] = 4
            entries[(self.bob_p.pk, number)] = 6
        services.record_scores(self.game, self.ray, entries)

        result = services.game_results(self.game)[0]
        self.assertTrue(result.complete)
        # Ray: 90 gross, course hcp round(10 × 131/113 + 0.4) = 12 → 78 net. Mike: 72 (no index).
        self.assertEqual(result.winners, ['mike'])
        ray_row = next(r for r in result.rows if r.name == 'ray')
        self.assertEqual(ray_row.cells, ['F', 90, 78, '+6'])

        card = services.build_scorecard(services.load_game_data(self.game))
        self.assertEqual([s['label'] for s in card['sections']], ['Out', 'In'])
        self.assertEqual(card['sections'][0]['rows'][0]['subtotal'], 45)
        self.assertEqual(card['rows'][0]['total'], 90)
        self.assertEqual(card['rows'][1]['cells'][0]['css'], 'score-par')   # Mike 4 on a par 4
        self.assertEqual(sum(len(c['dots']) for c in card['rows'][0]['cells']), 12)

    def test_next_hole(self):
        self.assertEqual(services.next_hole_to_score(self.game), 1)
        services.record_scores(self.game, self.ray, {
            (self.ray_p.pk, 1): 5, (self.mike_p.pk, 1): 4, (self.bob_p.pk, 1): 4, (self.ray_p.pk, 2): 5,
        })
        self.assertEqual(services.next_hole_to_score(self.game), 2)


class UpdateGameTests(TestCase):
    def setUp(self):
        self.ray = make_user('ray')
        self.mike = make_user('mike')
        self.game = make_game(self.ray, [self.ray, self.mike, 'Bbo'])
        self.ray_p, self.mike_p, self.bob_p = self.game.players.all()
        services.record_scores(self.game, self.ray, {(self.bob_p.pk, 1): 5})

    def update(self, players, user=None, **kwargs):
        defaults = dict(tee=self.game.tee, date=self.game.date, formats=[FormatChoice('stroke')])
        defaults.update(kwargs)
        return services.update_game(self.game, user or self.ray, players=players, **defaults)

    def test_rename_guest_keeps_scores(self):
        self.update([
            PlayerSpec(user=self.ray, existing_id=self.ray_p.pk),
            PlayerSpec(user=self.mike, existing_id=self.mike_p.pk),
            PlayerSpec(guest_name='Bob', handicap_index=Decimal('20.0'), existing_id=self.bob_p.pk),
        ], name='Saturday game')
        bob = GamePlayer.objects.get(pk=self.bob_p.pk)
        self.assertEqual(bob.guest_name, 'Bob')
        self.assertIsNotNone(bob.course_handicap)
        self.assertEqual(bob.scores.count(), 1)
        self.assertEqual(Game.objects.get().display_name, 'Saturday game')

    def test_remove_player_without_scores_and_add_new(self):
        self.update([
            PlayerSpec(user=self.ray, existing_id=self.ray_p.pk),
            PlayerSpec(guest_name='Bbo', existing_id=self.bob_p.pk),
            PlayerSpec(guest_name='Newcomer'),
        ])
        self.assertEqual([p.name for p in self.game.players.all()], ['ray', 'Bbo', 'Newcomer'])

    def test_cannot_remove_player_with_scores(self):
        with self.assertRaisesMessage(GameError, 'Bbo already has scores'):
            self.update([PlayerSpec(user=self.ray, existing_id=self.ray_p.pk)])

    def test_only_creator_and_not_finished(self):
        with self.assertRaises(GamePermissionError):
            self.update([PlayerSpec(user=self.ray, existing_id=self.ray_p.pk)], user=self.mike)
        services.finish_game(self.game, self.ray)
        with self.assertRaisesMessage(GameError, 'finished'):
            self.update([PlayerSpec(user=self.ray, existing_id=self.ray_p.pk)])

    def test_foreign_player_id_rejected(self):
        other = make_game(self.mike, [self.mike], course=self.game.course, tee=self.game.tee)
        with self.assertRaisesMessage(GameError, 'doesn\'t belong'):
            self.update([PlayerSpec(user=self.mike, existing_id=other.players.get().pk)])


class PartnerSuggestionTests(TestCase):
    def test_recent_partners_and_guests(self):
        ray, mike, sam = make_user('ray'), make_user('mike'), make_user('sam')
        course, tee = make_course()
        make_game(ray, [ray, mike, 'Uncle Bob'], course=course, tee=tee)
        make_game(sam, [sam, 'Stranger'], course=course, tee=tee)
        self.assertEqual(services.recent_partners(ray), [mike])
        self.assertEqual(services.recent_partners(mike), [ray])
        self.assertEqual(services.recent_guest_names(ray), ['Uncle Bob'])
        self.assertEqual(services.recently_played_course_ids(ray, 100000), {course.pk})
