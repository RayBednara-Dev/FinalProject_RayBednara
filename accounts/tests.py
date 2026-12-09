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
from .mcp_tokens import issue_token, revoke_token, user_for_token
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


class McpTokenTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ray', password=TEST_PASSWORD)

    def test_token_finds_its_user_and_only_a_hash_is_kept(self):
        token = issue_token(self.user)
        self.assertTrue(token.startswith('gb_'))
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(len(profile.mcp_token_hash), 64)
        self.assertNotIn(token, profile.mcp_token_hash)
        self.assertIsNone(profile.mcp_token_last_used)
        self.assertEqual(user_for_token(f'  {token}\n'), self.user)
        profile.refresh_from_db()
        self.assertIsNotNone(profile.mcp_token_last_used)

    def test_wrong_missing_or_replaced_tokens_fail(self):
        old = issue_token(self.user)
        new = issue_token(self.user)
        self.assertNotEqual(old, new)
        for token in (old, '', None, 'gb_', 'gb_not-a-real-token-at-all', new + 'x'):
            with self.subTest(token=token):
                self.assertIsNone(user_for_token(token))
        self.assertEqual(user_for_token(new), self.user)

    def test_revoked_or_inactive_user_fails(self):
        token = issue_token(self.user)
        self.user.is_active = False
        self.user.save()
        self.assertIsNone(user_for_token(token))
        self.user.is_active = True
        self.user.save()
        revoke_token(self.user)
        self.assertIsNone(user_for_token(token))
        self.assertFalse(Profile.objects.get(user=self.user).has_mcp_token)


class McpTokenViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ray', password=TEST_PASSWORD)
        self.client.force_login(self.user)

    def test_profile_offers_a_token(self):
        response = self.client.get(reverse('profile'))
        self.assertContains(response, 'Make a token')
        self.assertNotContains(response, 'Turn off')

    def test_new_token_is_shown_once_with_the_setup_command(self):
        response = self.client.post(reverse('mcp_token_create'))
        token = response.context['new_token']
        self.assertEqual(user_for_token(token, touch=False), self.user)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertContains(response, token, count=3)       # the box, the command and the JSON
        self.assertContains(response, 'claude mcp add golf-buddies --scope user -e GOLF_MCP_TOKEN=')
        self.assertContains(response, 'run_mcp')
        # The profile form still saves the profile, not another token.
        self.assertContains(response, f'action="{reverse("profile")}"')

        later = self.client.get(reverse('profile'))
        self.assertNotContains(later, token)
        self.assertContains(later, 'not used yet')
        self.assertContains(later, 'Make a new token')

    def test_turn_off(self):
        token = issue_token(self.user)
        response = self.client.post(reverse('mcp_token_revoke'), follow=True)
        self.assertContains(response, 'Claude access is off')
        self.assertIsNone(user_for_token(token))

    def test_post_only_and_login_required(self):
        self.assertEqual(self.client.get(reverse('mcp_token_create')).status_code, 405)
        self.assertEqual(self.client.get(reverse('mcp_token_revoke')).status_code, 405)
        self.client.logout()
        response = self.client.post(reverse('mcp_token_create'))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Profile.objects.get(user=self.user).has_mcp_token)


class HomeViewTests(TestCase):
    def test_anonymous_sees_register_link(self):
        self.assertContains(self.client.get(reverse('home')), reverse('register'))

    def test_logged_in_sees_handicap(self):
        user = User.objects.create_user('ray', password=TEST_PASSWORD)
        user.profile.handicap_index = Decimal('14.2')
        user.profile.save()
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse('home')), '14.2')
