"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
import httpx
from django.test import SimpleTestCase

from courses.client import GolfCourseAPIClient, GolfCourseAPIError, normalize_course_id

from .fixtures import COURSE_ID, FakeAPI, course_data


def client_for(handler, api_key='test-key'):
    return GolfCourseAPIClient(
        api_key=api_key, base_url='https://api.test/v1', transport=httpx.MockTransport(handler)
    )


class NormalizeCourseIdTests(SimpleTestCase):
    def test_valid_ids(self):
        self.assertEqual(normalize_course_id('7K2M9QB4'), '7k2m9qb4')
        self.assertEqual(normalize_course_id(' 3j4b4ar8 '), '3j4b4ar8')
        self.assertEqual(normalize_course_id(12345678), '12345678')  # digits are in the alphabet

    def test_invalid_ids(self):
        for bad in ['', None, '1234', '123456789', 'abcdefgi', 'abcdefgo', 'abcdefgu', '12345']:
            with self.subTest(bad=bad):
                self.assertIsNone(normalize_course_id(bad))


class ClientTests(SimpleTestCase):
    def test_search_sends_bearer_key_and_query(self):
        api = FakeAPI()
        results = api.client().search('smoky hill')
        request = api.requests[0]
        self.assertEqual(request.headers['Authorization'], 'Bearer test-key')
        self.assertEqual(request.url.path, '/v1/search')
        self.assertEqual(request.url.params['search_query'], 'smoky hill')
        self.assertEqual(results[0]['id'], COURSE_ID)

    def test_get_course_unwraps_course_object(self):
        api = FakeAPI()
        course = api.client().get_course(COURSE_ID.upper())
        self.assertEqual(api.requests[0].url.path, f'/v1/courses/{COURSE_ID}')
        self.assertEqual(course['club_name'], 'Smoky Hill Country Club')

    def test_get_course_accepts_bare_object(self):
        client = client_for(lambda request: httpx.Response(200, json=course_data()))
        self.assertEqual(client.get_course(COURSE_ID)['id'], COURSE_ID)

    def test_invalid_id_makes_no_request(self):
        api = FakeAPI()
        with self.assertRaises(GolfCourseAPIError):
            api.client().get_course('not-an-id')
        self.assertEqual(api.requests, [])

    def test_missing_key_makes_no_request(self):
        calls = []
        client = client_for(lambda request: calls.append(request), api_key='')
        with self.assertRaisesMessage(GolfCourseAPIError, 'GOLFCOURSE_API_KEY'):
            client.search('pebble')
        self.assertEqual(calls, [])

    def test_unauthorized(self):
        with self.assertRaises(GolfCourseAPIError) as ctx:
            FakeAPI(status=401).client().search('pebble')
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertIn('GOLFCOURSE_API_KEY', str(ctx.exception))

    def test_server_error(self):
        with self.assertRaisesMessage(GolfCourseAPIError, '(500)'):
            FakeAPI(status=500).client().search('pebble')

    def test_network_error(self):
        def handler(request):
            raise httpx.ConnectError('connection refused', request=request)

        with self.assertRaisesMessage(GolfCourseAPIError, 'Could not reach GolfCourseAPI'):
            client_for(handler).search('pebble')

    def test_non_json_response(self):
        client = client_for(lambda request: httpx.Response(200, text='<html>'))
        with self.assertRaisesMessage(GolfCourseAPIError, 'not JSON'):
            client.search('pebble')
