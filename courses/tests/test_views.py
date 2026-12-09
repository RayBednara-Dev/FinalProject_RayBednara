"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from courses import services
from courses.models import ApiUsage, Course

from .fixtures import COURSE_ID, FakeAPI, course_data


class CourseViewTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ray', password='x-Test-1234')
        self.client.force_login(self.user)
        self.api = FakeAPI()
        patcher = mock.patch('courses.services.get_client', side_effect=self.api.client)
        patcher.start()
        self.addCleanup(patcher.stop)


class LoginRequiredTests(TestCase):
    def test_pages_require_login(self):
        course = services.save_course(course_data())
        for url in [reverse('course_list'), reverse('course_search'), reverse('pick_course'),
                    reverse('course_detail', args=[course.pk])]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse('login'), response.url)


class SearchViewTests(CourseViewTestCase):
    url = reverse('course_search')

    def test_local_match_does_not_call_api(self):
        services.save_course(course_data())
        response = self.client.get(self.url, {'q': 'smoky'})
        self.assertContains(response, 'Already in Golf Buddies')
        self.assertContains(response, 'Search GolfCourseAPI for more')
        self.assertEqual(self.api.requests, [])

    def test_no_local_match_searches_api(self):
        response = self.client.get(self.url, {'q': 'smoky'})
        self.assertContains(response, 'From GolfCourseAPI')
        self.assertContains(response, 'Add &amp; view')
        self.assertEqual(len(self.api.requests), 1)

    def test_remote_flag_searches_api_even_with_local_match(self):
        services.save_course(course_data())
        response = self.client.get(self.url, {'q': 'smoky', 'remote': '1'})
        self.assertContains(response, 'From GolfCourseAPI')
        self.assertContains(response, reverse('course_detail', args=[Course.objects.get().pk]))
        self.assertEqual(len(self.api.requests), 1)

    @override_settings(GOLFCOURSE_API_DAILY_LIMIT=1)
    def test_quota_used_up_shows_warning(self):
        ApiUsage.objects.create(date=timezone.localdate(), count=1)
        response = self.client.get(self.url, {'q': 'smoky'})
        self.assertContains(response, 'daily limit of 1 GolfCourseAPI requests')
        self.assertEqual(self.api.requests, [])


class ImportViewTests(CourseViewTestCase):
    def test_import_creates_course_and_redirects(self):
        response = self.client.post(reverse('course_import'), {'api_id': COURSE_ID, 'q': 'smoky'})
        course = Course.objects.get(api_id=COURSE_ID)
        self.assertRedirects(response, course.get_absolute_url())

    def test_import_requires_post(self):
        self.assertEqual(self.client.get(reverse('course_import')).status_code, 405)

    def test_bad_id_returns_to_search_with_message(self):
        response = self.client.post(reverse('course_import'), {'api_id': 'bad', 'q': 'smoky'}, follow=True)
        self.assertContains(response, 'not a valid GolfCourseAPI course id')
        self.assertFalse(Course.objects.exists())


class DetailAndFavoriteTests(CourseViewTestCase):
    def setUp(self):
        super().setUp()
        self.course = services.save_course(course_data())

    def test_detail_shows_tees_and_scorecard(self):
        response = self.client.get(self.course.get_absolute_url())
        self.assertContains(response, 'Smoky Hill Country Club – Championship')
        self.assertContains(response, "Men&#x27;s tees")
        self.assertContains(response, 'Blue')
        self.assertContains(response, '72.4/131')
        self.assertContains(response, '☆ Favorite')

    def test_favorite_toggle(self):
        url = reverse('favorite_toggle', args=[self.course.pk])
        self.assertRedirects(self.client.post(url), self.course.get_absolute_url())
        self.assertIn(self.course, self.user.profile.favorite_courses.all())
        self.assertContains(self.client.get(self.course.get_absolute_url()), '★ Favorite')

        self.client.post(url)
        self.assertEqual(self.user.profile.favorite_courses.count(), 0)

    def test_favorite_toggle_ignores_offsite_next(self):
        url = reverse('favorite_toggle', args=[self.course.pk])
        response = self.client.post(url, {'next': 'https://evil.example.com/'})
        self.assertRedirects(response, self.course.get_absolute_url())

    def test_refresh_uses_api(self):
        response = self.client.post(reverse('course_refresh', args=[self.course.pk]), follow=True)
        self.assertContains(response, 'refreshed from GolfCourseAPI')
        self.assertEqual(len(self.api.requests), 1)

    def test_course_list_shows_favorites(self):
        self.user.profile.favorite_courses.add(self.course)
        response = self.client.get(reverse('course_list'))
        self.assertContains(response, 'Your favorites')
        self.assertContains(response, '★')


class PickCourseTests(CourseViewTestCase):
    url = reverse('pick_course')

    def test_no_favorites(self):
        self.assertContains(self.client.get(self.url), "you don't have any yet")

    def test_picks_a_favorite_and_avoids_repeat(self):
        first = services.save_course(course_data())
        second = services.save_course(course_data(id='3j4b4ar8', club_name='Pebble Beach Golf Links'))
        self.user.profile.favorite_courses.add(first, second)
        for _ in range(5):
            response = self.client.get(self.url, {'last': first.pk})
            self.assertEqual(response.context['pick'], second)
        self.assertContains(response, 'Pick again')
