"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.views import get_profile
from games.services import recently_played_course_ids

from . import services
from .client import GolfCourseAPIError
from .models import Course, TeeBox


def _safe_next(request, fallback):
    target = request.POST.get('next') or request.GET.get('next')
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return fallback


@login_required
def course_list(request):
    profile = get_profile(request.user)
    q = request.GET.get('q', '').strip()
    courses = services.search_local(q) if q else Course.objects.all()
    return render(request, 'courses/course_list.html', {
        'favorites': profile.favorite_courses.all(),
        'favorite_ids': set(profile.favorite_courses.values_list('pk', flat=True)),
        'courses': courses,
        'q': q,
    })


@login_required
def course_search(request):
    """Search courses already in Golf Buddies first, then GolfCourseAPI.

    The API is only asked when nothing local matches or the user asks for more
    results (remote=1), which keeps the daily request count down.
    """
    q = request.GET.get('q', '').strip()
    want_remote = request.GET.get('remote') == '1'
    refresh = request.GET.get('refresh') == '1'

    local = services.search_local(q) if q else Course.objects.none()
    remote = None
    error = None
    if q and (want_remote or refresh or not local.exists()):
        try:
            remote = services.search_remote(q, refresh=refresh)
        except GolfCourseAPIError as exc:
            error = str(exc)

    return render(request, 'courses/course_search.html', {
        'q': q,
        'local': local,
        'remote': remote,
        'error': error,
        'requests_left': services.requests_left_today(),
    })


@login_required
@require_POST
def course_import(request):
    api_id = request.POST.get('api_id', '')
    try:
        course = services.get_or_import_course(api_id)
    except GolfCourseAPIError as exc:
        messages.error(request, str(exc))
        q = request.POST.get('q', '')
        return redirect(f"{reverse('course_search')}?{urlencode({'q': q, 'remote': 1})}")
    return redirect(course)


@login_required
def course_detail(request, pk):
    course = get_object_or_404(Course, pk=pk)
    tees = list(course.tees.prefetch_related('holes'))
    profile = get_profile(request.user)
    return render(request, 'courses/course_detail.html', {
        'course': course,
        'tee_groups': [
            ("Men's tees", [t for t in tees if t.gender == TeeBox.MALE]),
            ("Women's tees", [t for t in tees if t.gender == TeeBox.FEMALE]),
        ],
        'has_tees': bool(tees),
        'is_favorite': profile.favorite_courses.filter(pk=course.pk).exists(),
        'requests_left': services.requests_left_today(),
    })


@login_required
@require_POST
def course_refresh(request, pk):
    course = get_object_or_404(Course, pk=pk)
    try:
        services.get_or_import_course(course.api_id, refresh=True)
    except GolfCourseAPIError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Course details refreshed from GolfCourseAPI.')
    return redirect(course)


@login_required
@require_POST
def favorite_toggle(request, pk):
    course = get_object_or_404(Course, pk=pk)
    now_favorite = services.toggle_favorite(get_profile(request.user), course)
    if now_favorite:
        messages.success(request, f'{course.display_name} added to your favorites.')
    else:
        messages.info(request, f'{course.display_name} removed from your favorites.')
    return redirect(_safe_next(request, course.get_absolute_url()))


RECENT_DAYS = services.PICKER_RECENT_DAYS


@login_required
def pick_course(request):
    """'Pick a course for me': a random favorite, never the same one twice in a row.

    With ?skip=1 it also skips courses you've played in the last two weeks,
    unless that would leave nothing to pick.
    """
    profile = get_profile(request.user)
    favorite_count = profile.favorite_courses.count()
    skip_recent = request.GET.get('skip') == '1'

    exclude = set()
    last = request.GET.get('last', '')
    if last.isdigit() and favorite_count > 1:
        exclude.add(int(last))
    if skip_recent:
        exclude |= recently_played_course_ids(request.user, RECENT_DAYS)

    pick = services.pick_random_course(profile, exclude_ids=exclude)
    fell_back = False
    if pick is None and favorite_count:
        pick = services.pick_random_course(profile)
        fell_back = skip_recent
    return render(request, 'courses/course_pick.html', {
        'pick': pick,
        'favorite_count': favorite_count,
        'skip_recent': skip_recent,
        'recent_days': RECENT_DAYS,
        'fell_back': fell_back,
    })
