"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Fake GolfCourseAPI data shaped like the real responses (checked against the
live API), plus a helper that builds a client backed by httpx.MockTransport so
tests never use real API requests.
"""
import copy

import httpx

from courses.client import GolfCourseAPIClient

COURSE_ID = '7k2m9qb4'

PARS = [4, 5, 4, 4, 3, 5, 3, 4, 4, 4, 4, 3, 4, 5, 4, 4, 3, 5]          # 36 out, 36 in
STROKE_INDEX = [10, 6, 8, 2, 16, 14, 18, 12, 4, 9, 3, 17, 11, 13, 7, 1, 15, 5]
YARDS = [380, 510, 400, 420, 170, 530, 160, 390, 410, 395, 430, 180, 405, 520, 385, 440, 165, 545]


def _holes(count=18):
    return [
        {'par': PARS[i], 'yardage': YARDS[i], 'handicap': STROKE_INDEX[i]}
        for i in range(count)
    ]


COURSE = {
    'id': COURSE_ID,
    'club_name': 'Smoky Hill Country Club',
    'course_name': 'Championship',
    'location': {
        'address': '3303 Hall St, Hays, KS 67601',
        'city': 'Hays',
        'state': 'KS',
        'country': 'United States',
        'latitude': 38.8814,
        'longitude': -99.3268,
    },
    'tees': {
        'male': [
            {
                'tee_name': 'Blue', 'course_rating': 72.4, 'slope_rating': 131,
                'bogey_rating': 97.6, 'total_yards': sum(YARDS), 'total_meters': 6213,
                'number_of_holes': 18, 'par_total': 72,
                'front_course_rating': 36.0, 'front_slope_rating': 130,
                'back_course_rating': 36.4, 'back_slope_rating': 132,
                'holes': _holes(),
            },
            {
                'tee_name': 'White', 'course_rating': 70.1, 'slope_rating': 125,
                'total_yards': 6302, 'number_of_holes': 18, 'par_total': 72,
                'holes': _holes(),
            },
        ],
        'female': [
            {
                'tee_name': 'Red', 'course_rating': 35.2, 'slope_rating': 118,
                'total_yards': 2600, 'number_of_holes': 9, 'par_total': 36,
                'holes': _holes(9),
            },
        ],
    },
    'scorecard_url': 'https://example.com/scorecard.pdf',
}

SEARCH_RESULT = {
    'id': COURSE_ID,
    'club_name': 'Smoky Hill Country Club',
    'course_name': 'Championship',
    'location': COURSE['location'],
    'tees': {'male': 2, 'female': 1},
}


def course_data(**changes):
    data = copy.deepcopy(COURSE)
    data.update(changes)
    return data


class FakeAPI:
    """Records every request and answers like GolfCourseAPI."""

    def __init__(self, course=None, search_results=None, status=200):
        self.course = course or course_data()
        self.search_results = [SEARCH_RESULT] if search_results is None else search_results
        self.status = status
        self.requests = []

    def handler(self, request):
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={'error': 'nope'})
        if request.url.path.endswith('/search'):
            return httpx.Response(200, json={'courses': self.search_results})
        if '/courses/' in request.url.path:
            return httpx.Response(200, json={'course': self.course})
        return httpx.Response(404, json={'error': 'not found'})

    def client(self):
        return GolfCourseAPIClient(
            api_key='test-key',
            base_url='https://api.test/v1',
            transport=httpx.MockTransport(self.handler),
        )
