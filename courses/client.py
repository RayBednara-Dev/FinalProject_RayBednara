"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

A thin client for the GolfCourseAPI REST API (https://api.golfcourseapi.com).

It only knows how to talk HTTP and turn failures into a GolfCourseAPIError with
a message a person can act on. Caching and the daily request limit live in
courses/services.py.
"""
import re

import httpx
from django.conf import settings

# Course ids are 8 characters from this alphabet (Crockford base32, no i/l/o/u).
COURSE_ID_RE = re.compile(r'^[0-9a-hjkmnp-tv-z]{8}$')

_STATUS_MESSAGES = {
    401: 'GolfCourseAPI rejected the API key. Check GOLFCOURSE_API_KEY in your .env file.',
    403: 'GolfCourseAPI refused the request: the account may not be activated, '
         'or your plan does not include this feature.',
    404: 'GolfCourseAPI has no course with that id.',
    422: 'GolfCourseAPI could not understand the request.',
    429: 'GolfCourseAPI says too many requests were made. Try again later.',
}


class GolfCourseAPIError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def normalize_course_id(value):
    """Return the id in lowercase, or None if it can't be a GolfCourseAPI id."""
    value = str(value or '').strip().lower()
    return value if COURSE_ID_RE.match(value) else None


class GolfCourseAPIClient:
    def __init__(self, api_key=None, base_url=None, transport=None, timeout=15.0):
        self.api_key = settings.GOLFCOURSE_API_KEY if api_key is None else api_key
        self.base_url = (base_url or settings.GOLFCOURSE_API_BASE_URL).rstrip('/')
        self.transport = transport  # tests pass an httpx.MockTransport here
        self.timeout = timeout

    def require_key(self):
        """Raise a friendly error if no API key is set (checked before counting a request)."""
        if not self.api_key:
            raise GolfCourseAPIError(
                'No GolfCourseAPI key is configured. Add GOLFCOURSE_API_KEY to your .env file.'
            )

    def _get(self, path, params=None):
        self.require_key()
        headers = {'Authorization': f'Bearer {self.api_key}', 'Accept': 'application/json'}
        try:
            with httpx.Client(transport=self.transport, timeout=self.timeout) as http:
                response = http.get(f'{self.base_url}{path}', params=params, headers=headers)
        except httpx.RequestError as exc:
            raise GolfCourseAPIError(f'Could not reach GolfCourseAPI: {exc}') from exc

        if response.status_code >= 400:
            message = _STATUS_MESSAGES.get(response.status_code)
            if message is None:
                message = f'GolfCourseAPI returned an error ({response.status_code}).'
            raise GolfCourseAPIError(message, status_code=response.status_code)

        try:
            return response.json()
        except ValueError as exc:
            raise GolfCourseAPIError('GolfCourseAPI sent a response that was not JSON.') from exc

    def search(self, query):
        """Search clubs and courses by name. Returns the list of course summaries."""
        data = self._get('/search', params={'search_query': query})
        return data.get('courses', []) if isinstance(data, dict) else []

    def get_course(self, course_id):
        """Fetch one course with all its tees and holes."""
        clean_id = normalize_course_id(course_id)
        if clean_id is None:
            raise GolfCourseAPIError(f'"{course_id}" is not a valid GolfCourseAPI course id.')
        data = self._get(f'/courses/{clean_id}')
        # The live API wraps the course as {"course": {...}}; accept a bare object too.
        if isinstance(data, dict) and isinstance(data.get('course'), dict):
            return data['course']
        return data
