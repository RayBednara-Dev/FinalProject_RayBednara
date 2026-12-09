"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from courses import services
from courses.client import GolfCourseAPIError
from courses.models import ApiUsage, Course, SearchCache, TeeBox

from .fixtures import COURSE_ID, FakeAPI, course_data


@override_settings(GOLFCOURSE_API_DAILY_LIMIT=3)
class QuotaTests(TestCase):
    def test_counts_requests(self):
        self.assertEqual(services.requests_left_today(), 3)
        services._use_quota()
        services._use_quota()
        self.assertEqual(services.requests_used_today(), 2)
        self.assertEqual(services.requests_left_today(), 1)

    def test_refuses_past_limit_without_calling_api(self):
        ApiUsage.objects.create(date=timezone.localdate(), count=3)
        api = FakeAPI()
        with self.assertRaises(services.QuotaExceeded):
            services.search_remote('pebble beach', client=api.client())
        with self.assertRaises(services.QuotaExceeded):
            services.get_or_import_course(COURSE_ID, client=api.client())
        self.assertEqual(api.requests, [])
        self.assertEqual(services.requests_used_today(), 3)

    def test_missing_key_uses_no_quota(self):
        keyless = FakeAPI().client()
        keyless.api_key = ''
        with self.assertRaisesMessage(GolfCourseAPIError, 'No GolfCourseAPI key is configured'):
            services.search_remote('pebble beach', client=keyless)
        with self.assertRaisesMessage(GolfCourseAPIError, 'No GolfCourseAPI key is configured'):
            services.get_or_import_course(COURSE_ID, client=keyless)
        self.assertEqual(services.requests_used_today(), 0)

    def test_yesterday_does_not_count(self):
        ApiUsage.objects.create(date=timezone.localdate() - timedelta(days=1), count=3)
        self.assertEqual(services.requests_left_today(), 3)


class RemoteSearchTests(TestCase):
    def test_first_search_calls_api_then_uses_cache(self):
        api = FakeAPI()
        first = services.search_remote('  Smoky   HILL ', client=api.client())
        self.assertFalse(first.from_cache)
        self.assertEqual(first.query, 'smoky hill')
        self.assertEqual(first.results[0]['display_name'], 'Smoky Hill Country Club – Championship')
        self.assertEqual(first.results[0]['male_tees'], 2)

        second = services.search_remote('smoky hill', client=api.client())
        self.assertTrue(second.from_cache)
        self.assertEqual(len(api.requests), 1)
        self.assertEqual(services.requests_used_today(), 1)

    def test_stale_cache_is_refetched(self):
        SearchCache.objects.create(
            query='smoky hill', results=[], fetched_at=timezone.now() - timedelta(days=8)
        )
        api = FakeAPI()
        result = services.search_remote('smoky hill', client=api.client())
        self.assertFalse(result.from_cache)
        self.assertEqual(len(result.results), 1)
        self.assertEqual(len(api.requests), 1)

    def test_refresh_ignores_cache(self):
        api = FakeAPI()
        services.search_remote('smoky hill', client=api.client())
        services.search_remote('smoky hill', refresh=True, client=api.client())
        self.assertEqual(len(api.requests), 2)

    def test_short_query_is_rejected_without_api_call(self):
        api = FakeAPI()
        with self.assertRaises(GolfCourseAPIError):
            services.search_remote('ab', client=api.client())
        self.assertEqual(api.requests, [])
        self.assertEqual(services.requests_used_today(), 0)

    def test_results_link_to_imported_courses(self):
        api = FakeAPI()
        course = services.get_or_import_course(COURSE_ID, client=api.client())
        result = services.search_remote('smoky hill', client=api.client())
        self.assertEqual(result.results[0]['local_pk'], course.pk)


class ImportTests(TestCase):
    def test_import_saves_course_tees_and_holes(self):
        api = FakeAPI()
        course = services.get_or_import_course(COURSE_ID, client=api.client())

        self.assertEqual(course.display_name, 'Smoky Hill Country Club – Championship')
        self.assertEqual(course.location_display, 'Hays, KS, United States')
        self.assertEqual(course.tees.count(), 3)

        blue = course.tees.get(gender=TeeBox.MALE, tee_name='Blue')
        self.assertEqual(blue.course_rating, Decimal('72.4'))
        self.assertEqual(blue.slope_rating, 131)
        self.assertEqual(blue.front_slope_rating, 130)
        self.assertEqual(blue.holes.count(), 18)
        hole_16 = blue.holes.get(number=16)
        self.assertEqual((hole_16.par, hole_16.handicap), (4, 1))

        red = course.tees.get(gender=TeeBox.FEMALE)
        self.assertEqual(red.number_of_holes, 9)
        self.assertEqual([n['label'] for n in red.nines()], ['Total'])
        self.assertEqual([(n['label'], n['par']) for n in blue.nines()], [('Out', 36), ('In', 36)])

    def test_second_call_uses_database(self):
        api = FakeAPI()
        first = services.get_or_import_course(COURSE_ID, client=api.client())
        second = services.get_or_import_course(COURSE_ID.upper(), client=api.client())
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(len(api.requests), 1)

    def test_refresh_updates_in_place(self):
        api = FakeAPI()
        course = services.get_or_import_course(COURSE_ID, client=api.client())
        blue_pk = course.tees.get(tee_name='Blue').pk

        changed = course_data()
        changed['tees']['male'][0]['tee_name'] = 'Blue Tips'
        changed['tees']['male'][0]['holes'] = changed['tees']['male'][0]['holes'][:9]
        changed['tees']['male'].pop()      # White tee removed
        api.course = changed

        services.get_or_import_course(COURSE_ID, refresh=True, client=api.client())
        blue = TeeBox.objects.get(pk=blue_pk)    # same row, updated
        self.assertEqual(blue.tee_name, 'Blue Tips')
        self.assertEqual(blue.holes.count(), 9)
        self.assertFalse(course.tees.filter(tee_name='White').exists())
        self.assertEqual(len(api.requests), 2)

    def test_messy_values_are_tolerated(self):
        data = course_data(course_name='', scorecard_url=None)
        data['location'] = {'latitude': 'n/a'}
        data['tees']['male'][0]['course_rating'] = None
        data['tees']['male'][0]['slope_rating'] = 'unknown'
        course = services.save_course(data)
        self.assertEqual(course.display_name, 'Smoky Hill Country Club')
        self.assertIsNone(course.latitude)
        blue = course.tees.get(tee_name='Blue')
        self.assertIsNone(blue.course_rating)
        self.assertIsNone(blue.slope_rating)

    def test_invalid_id_uses_no_quota(self):
        with self.assertRaises(GolfCourseAPIError):
            services.get_or_import_course('???', client=FakeAPI().client())
        self.assertEqual(services.requests_used_today(), 0)


class LocalSearchAndFavoritesTests(TestCase):
    def setUp(self):
        self.course = services.save_course(course_data())
        self.other = services.save_course(course_data(id='3j4b4ar8', club_name='Pebble Beach Golf Links',
                                                      course_name='Pebble Beach Golf Links'))
        Course.objects.filter(pk=self.other.pk).update(city='Pebble Beach', state='CA')
        self.profile = User.objects.create_user('ray', password='x-Test-1234').profile

    def test_every_word_must_match(self):
        self.assertEqual(list(services.search_local('smoky hays')), [self.course])
        self.assertEqual(list(services.search_local('PEBBLE')), [self.other])
        self.assertEqual(list(services.search_local('smoky pebble')), [])
        self.assertEqual(list(services.search_local('')), [])

    def test_toggle_favorite(self):
        self.assertTrue(services.toggle_favorite(self.profile, self.course))
        self.assertIn(self.course, self.profile.favorite_courses.all())
        self.assertFalse(services.toggle_favorite(self.profile, self.course))
        self.assertEqual(self.profile.favorite_courses.count(), 0)

    def test_pick_random_course(self):
        self.assertIsNone(services.pick_random_course(self.profile))
        self.profile.favorite_courses.add(self.course, self.other)
        for _ in range(10):
            self.assertEqual(
                services.pick_random_course(self.profile, exclude_ids=[self.course.pk]), self.other
            )
