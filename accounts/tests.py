"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .fields import HandicapIndexField
from .models import Profile, format_handicap

TEST_PASSWORD = 'fairway-Test-9182'


class FormatHandicapTests(SimpleTestCase):
    def test_formats(self):
        self.assertEqual(format_handicap(Decimal('12.4')), '12.4')
        self.assertEqual(format_handicap(Decimal('0')), '0.0')
        self.assertEqual(format_handicap(Decimal('-2.3')), '+2.3')
        self.assertEqual(format_handicap(None), '—')


class HandicapIndexFieldTests(SimpleTestCase):
    def setUp(self):
        self.field = HandicapIndexField()

    def test_plain_and_plus_values(self):
        self.assertEqual(self.field.clean('12.4'), Decimal('12.4'))
        self.assertEqual(self.field.clean(' +2.3 '), Decimal('-2.3'))
        self.assertEqual(self.field.clean('+0'), Decimal('0'))

    def test_blank_is_allowed(self):
        self.assertIsNone(self.field.clean(''))

    def test_minus_sign_is_rejected(self):
        with self.assertRaisesMessage(Exception, 'Write a plus handicap with a + sign'):
            self.field.clean('-2.3')

    def test_out_of_range(self):
        for bad in ['54.1', '+10.1', '99']:
            with self.subTest(bad=bad), self.assertRaises(Exception):
                self.field.clean(bad)

    def test_too_many_decimals(self):
        with self.assertRaises(Exception):
            self.field.clean('12.45')

    def test_display(self):
        self.assertEqual(self.field.prepare_value(Decimal('-2.3')), '+2.3')
        # Text typed by the user is shown back unchanged.
        self.assertEqual(self.field.prepare_value('+2.3'), '+2.3')


class ProfileSignalTests(TestCase):
    def test_profile_created_for_new_user(self):
        user = User.objects.create_user('ray', password=TEST_PASSWORD)
        self.assertTrue(Profile.objects.filter(user=user).exists())

    def test_profile_created_for_superuser(self):
        user = User.objects.create_superuser('admin', password=TEST_PASSWORD)
        self.assertIsNone(user.profile.handicap_index)

    def test_display_name(self):
        user = User.objects.create_user('ray', password=TEST_PASSWORD)
        self.assertEqual(user.profile.display_name, 'ray')
        user.first_name, user.last_name = 'Ray', 'Bednara'
        user.save()
        self.assertEqual(user.profile.display_name, 'Ray Bednara')


class RegisterViewTests(TestCase):
    url = reverse('register')

    def test_register_creates_user_with_handicap_and_logs_in(self):
        response = self.client.post(self.url, {
            'username': 'newgolfer',
            'first_name': 'New',
            'last_name': 'Golfer',
            'email': '',
            'handicap_index': '+1.5',
            'password1': TEST_PASSWORD,
            'password2': TEST_PASSWORD,
        })
        self.assertRedirects(response, reverse('home'))
        user = User.objects.get(username='newgolfer')
        self.assertEqual(user.profile.handicap_index, Decimal('-1.5'))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_handicap_is_optional(self):
        self.client.post(self.url, {
            'username': 'nohcp',
            'password1': TEST_PASSWORD,
            'password2': TEST_PASSWORD,
        })
        self.assertIsNone(User.objects.get(username='nohcp').profile.handicap_index)

    def test_invalid_handicap_shows_error(self):
        response = self.client.post(self.url, {
            'username': 'badhcp',
            'handicap_index': '60',
            'password1': TEST_PASSWORD,
            'password2': TEST_PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'between +10.0 and 54.0')
        self.assertFalse(User.objects.filter(username='badhcp').exists())

    def test_duplicate_username_rejected_case_insensitively(self):
        User.objects.create_user('Ray', password=TEST_PASSWORD)
        response = self.client.post(self.url, {
            'username': 'ray',
            'password1': TEST_PASSWORD,
            'password2': TEST_PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(username__iexact='ray').count(), 1)

    def test_logged_in_user_is_redirected(self):
        user = User.objects.create_user('ray', password=TEST_PASSWORD)
        self.client.force_login(user)
        self.assertRedirects(self.client.get(self.url), reverse('home'))


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ray', password=TEST_PASSWORD)

    def test_login_and_logout(self):
        response = self.client.post(reverse('login'), {'username': 'ray', 'password': TEST_PASSWORD})
        self.assertRedirects(response, reverse('home'))
        self.assertIn('_auth_user_id', self.client.session)

        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('home'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_bad_password(self):
        response = self.client.post(reverse('login'), {'username': 'ray', 'password': 'wrong'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)


class ProfileViewTests(TestCase):
    url = reverse('profile')

    def setUp(self):
        self.user = User.objects.create_user('ray', password=TEST_PASSWORD)

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('login')}?next={self.url}")

    def test_shows_plus_handicap(self):
        self.user.profile.handicap_index = Decimal('-2.3')
        self.user.profile.save()
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.url), '+2.3')

    def test_update_profile(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {
            'handicap_index': '8.7',
            'first_name': 'Ray',
            'last_name': 'Bednara',
            'email': 'ray@example.com',
        })
        self.assertRedirects(response, self.url)
        self.user.refresh_from_db()
        self.assertEqual(self.user.profile.handicap_index, Decimal('8.7'))
        self.assertEqual(self.user.get_full_name(), 'Ray Bednara')

    def test_missing_profile_is_recreated(self):
        Profile.objects.filter(user=self.user).delete()
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertTrue(Profile.objects.filter(user=self.user).exists())


class HomeViewTests(TestCase):
    def test_anonymous_sees_register_link(self):
        self.assertContains(self.client.get(reverse('home')), reverse('register'))

    def test_logged_in_sees_handicap(self):
        user = User.objects.create_user('ray', password=TEST_PASSWORD)
        user.profile.handicap_index = Decimal('14.2')
        user.profile.save()
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse('home')), '14.2')
