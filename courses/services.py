"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Course business logic shared by the web views and the MCP server.

Every call to GolfCourseAPI goes through _ready_client() first, which checks
that an API key is set and then counts the request (_use_quota), so the app
never makes more requests in a day than GOLFCOURSE_API_DAILY_LIMIT allows. Searches
are cached for a week and imported courses are kept for good, so a repeat
search or a course you have already opened costs nothing.
"""
import random
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import F, ProtectedError, Q
from django.utils import timezone

from .client import GolfCourseAPIClient, GolfCourseAPIError, normalize_course_id
from .models import ApiUsage, Course, Hole, SearchCache, TeeBox

SEARCH_CACHE_TTL = timedelta(days=7)
MIN_QUERY_LENGTH = 3
PICKER_RECENT_DAYS = 14     # "skip courses I've played lately" looks back this far


class QuotaExceeded(GolfCourseAPIError):
    pass


def get_client():
    """Build the API client. Tests patch this to use a mock transport."""
    return GolfCourseAPIClient()


# --- Daily request budget ---------------------------------------------------

def requests_used_today():
    usage = ApiUsage.objects.filter(date=timezone.localdate()).first()
    return usage.count if usage else 0


def requests_left_today():
    return max(0, settings.GOLFCOURSE_API_DAILY_LIMIT - requests_used_today())


def _ready_client(client=None):
    """The client for one request: refuses before counting anything if no key is set,
    then counts the request against today's budget."""
    client = client or get_client()
    client.require_key()
    _use_quota()
    return client


def _use_quota():
    """Count one API request against today's budget, or refuse if it's spent."""
    limit = settings.GOLFCOURSE_API_DAILY_LIMIT
    with transaction.atomic():
        usage, _ = ApiUsage.objects.select_for_update().get_or_create(date=timezone.localdate())
        if usage.count >= limit:
            raise QuotaExceeded(
                f'The daily limit of {limit} GolfCourseAPI requests has been used up. '
                'Courses already in Golf Buddies still work; try a new search tomorrow.'
            )
        ApiUsage.objects.filter(pk=usage.pk).update(count=F('count') + 1)


# --- Searching --------------------------------------------------------------

def normalize_query(query):
    return ' '.join(str(query or '').lower().split())


def search_local(query):
    """Courses already imported whose name or town matches every word of the query."""
    words = normalize_query(query).split()
    courses = Course.objects.all()
    for word in words:
        courses = courses.filter(
            Q(club_name__icontains=word) | Q(course_name__icontains=word) | Q(city__icontains=word)
        )
    return courses if words else Course.objects.none()


def _summarize(raw):
    """Keep just what the search results page needs from one API result."""
    location = raw.get('location') or {}
    tees = raw.get('tees') or {}
    club = raw.get('club_name') or ''
    course = raw.get('course_name') or ''
    if course and course.lower() != club.lower():
        display = f'{club} – {course}'
    else:
        display = club or course
    return {
        'api_id': str(raw.get('id', '')).lower(),
        'display_name': display,
        'club_name': club,
        'course_name': course,
        'address': location.get('address') or '',
        'city': location.get('city') or '',
        'state': location.get('state') or '',
        'country': location.get('country') or '',
        'male_tees': tees.get('male') if isinstance(tees.get('male'), int) else None,
        'female_tees': tees.get('female') if isinstance(tees.get('female'), int) else None,
    }


@dataclass
class RemoteSearch:
    query: str
    results: list
    from_cache: bool
    fetched_at: object


def search_remote(query, *, refresh=False, client=None):
    """Search GolfCourseAPI, using a cached answer from the last week when there is one.

    Each result dict gets a 'local_pk' key: the Course pk if it's already
    imported, else None.
    """
    query = normalize_query(query)
    if len(query) < MIN_QUERY_LENGTH:
        raise GolfCourseAPIError(f'Type at least {MIN_QUERY_LENGTH} characters to search.')

    cached = SearchCache.objects.filter(query=query).first()
    fresh = cached and timezone.now() - cached.fetched_at < SEARCH_CACHE_TTL
    if fresh and not refresh:
        results, from_cache, fetched_at = cached.results, True, cached.fetched_at
    else:
        raw_results = _ready_client(client).search(query)
        results = [_summarize(raw) for raw in raw_results if raw.get('id')]
        fetched_at = timezone.now()
        SearchCache.objects.update_or_create(
            query=query, defaults={'results': results, 'fetched_at': fetched_at}
        )
        from_cache = False

    imported = dict(
        Course.objects.filter(api_id__in=[r['api_id'] for r in results]).values_list('api_id', 'pk')
    )
    results = [{**r, 'local_pk': imported.get(r['api_id'])} for r in results]
    return RemoteSearch(query=query, results=results, from_cache=from_cache, fetched_at=fetched_at)


# --- Importing --------------------------------------------------------------

def _int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _rating(value):
    try:
        rating = Decimal(str(value)).quantize(Decimal('0.1'))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return rating if Decimal('0') < rating < Decimal('1000') else None


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value, length):
    return str(value or '').strip()[:length]


def get_or_import_course(course_id, *, refresh=False, client=None):
    """Return the local Course, downloading it from GolfCourseAPI only if needed."""
    clean_id = normalize_course_id(course_id)
    if clean_id is None:
        raise GolfCourseAPIError(f'"{course_id}" is not a valid GolfCourseAPI course id.')

    existing = Course.objects.filter(api_id=clean_id).first()
    if existing and not refresh:
        return existing

    data = _ready_client(client).get_course(clean_id)
    return save_course(data)


@transaction.atomic
def save_course(data):
    """Create or update a Course, its tees and their holes from an API course object."""
    api_id = normalize_course_id(data.get('id'))
    if api_id is None:
        raise GolfCourseAPIError('GolfCourseAPI returned a course without a valid id.')

    location = data.get('location') or {}
    course, _ = Course.objects.update_or_create(
        api_id=api_id,
        defaults={
            'club_name': _text(data.get('club_name'), 200) or 'Unnamed club',
            'course_name': _text(data.get('course_name'), 200),
            'address': _text(location.get('address'), 300),
            'city': _text(location.get('city'), 100),
            'state': _text(location.get('state'), 100),
            'country': _text(location.get('country'), 100),
            'latitude': _float(location.get('latitude')),
            'longitude': _float(location.get('longitude')),
            'scorecard_url': _text(data.get('scorecard_url'), 500),
            'fetched_at': timezone.now(),
        },
    )

    kept_tee_ids = []
    tees = data.get('tees') or {}
    for gender in (TeeBox.MALE, TeeBox.FEMALE):
        for position, raw in enumerate(tees.get(gender) or []):
            holes = raw.get('holes') or []
            tee, _ = TeeBox.objects.update_or_create(
                course=course,
                gender=gender,
                position=position,
                defaults={
                    'tee_name': _text(raw.get('tee_name'), 100) or f'Tee {position + 1}',
                    'course_rating': _rating(raw.get('course_rating')),
                    'slope_rating': _int(raw.get('slope_rating')),
                    'bogey_rating': _rating(raw.get('bogey_rating')),
                    'par_total': _int(raw.get('par_total')),
                    'total_yards': _int(raw.get('total_yards')),
                    'total_meters': _int(raw.get('total_meters')),
                    'number_of_holes': _int(raw.get('number_of_holes')) or len(holes) or 18,
                    'front_course_rating': _rating(raw.get('front_course_rating')),
                    'front_slope_rating': _int(raw.get('front_slope_rating')),
                    'back_course_rating': _rating(raw.get('back_course_rating')),
                    'back_slope_rating': _int(raw.get('back_slope_rating')),
                },
            )
            kept_tee_ids.append(tee.pk)
            for number, hole in enumerate(holes, start=1):
                Hole.objects.update_or_create(
                    tee=tee,
                    number=number,
                    defaults={
                        'par': _int(hole.get('par')) or 0,
                        'yardage': _int(hole.get('yardage')),
                        'handicap': _int(hole.get('handicap')) or None,
                    },
                )
            tee.holes.filter(number__gt=len(holes)).delete()

    # Remove tees the API no longer lists, unless a saved game still uses them.
    for tee in course.tees.exclude(pk__in=kept_tee_ids):
        try:
            tee.delete()
        except ProtectedError:
            pass

    return course


# --- Favorites and the course picker ----------------------------------------

def toggle_favorite(profile, course):
    """Add or remove a favorite. Returns True if the course is now a favorite."""
    if profile.favorite_courses.filter(pk=course.pk).exists():
        profile.favorite_courses.remove(course)
        return False
    profile.favorite_courses.add(course)
    return True


def pick_random_course(profile, exclude_ids=()):
    """Pick one of the player's favorite courses at random, or None if there are none."""
    candidates = list(profile.favorite_courses.exclude(pk__in=exclude_ids))
    return random.choice(candidates) if candidates else None
