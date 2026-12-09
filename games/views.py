"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.views import get_profile
from courses.models import Course

from . import services
from .forms import GameSetupForm, PlayerFormSet
from .handicap import allocate_strokes
from .models import Game
from .stats import player_stats


def _visible_game(request, pk):
    games = Game.objects.visible_to(request.user).select_related('course', 'tee', 'created_by')
    return get_object_or_404(games, pk=pk)


def _player_suggestions(user):
    """Values for the player box's autocomplete list: you, recent partners, recent guests."""
    suggestions = [f'@{user.username}']
    suggestions += [f'@{partner.username}' for partner in services.recent_partners(user)]
    suggestions += services.recent_guest_names(user)
    return suggestions


def home(request):
    context = {}
    if request.user.is_authenticated:
        games = Game.objects.visible_to(request.user).select_related('course').prefetch_related(
            'players__user'
        )
        context.update({
            'profile': get_profile(request.user),
            'active_games': games.exclude(status=Game.FINISHED)[:5],
            'recent_games': games.filter(status=Game.FINISHED)[:3],
        })
    return render(request, 'games/home.html', context)


@login_required
def game_list(request):
    games = Game.objects.visible_to(request.user).select_related('course', 'created_by').prefetch_related(
        'players__user'
    )
    return render(request, 'games/game_list.html', {
        'active_games': games.exclude(status=Game.FINISHED),
        'finished_games': games.filter(status=Game.FINISHED),
    })


@login_required
def stats(request):
    return render(request, 'games/stats.html', {'stats': player_stats(request.user)})


@login_required
def guest_list(request):
    """Guests in the games you set up, each of which can be linked to a real account."""
    if request.method == 'POST':
        name = ' '.join(request.POST.get('guest_name', '').split())
        try:
            user = services.find_user(request.POST.get('username', ''))
            linked, skipped = services.link_guest(request.user, name, user)
        except services.GameError as exc:
            for error in exc.errors:
                messages.error(request, error)
        else:
            text = f'{name} is now @{user.username} in {linked} game{"" if linked == 1 else "s"}.'
            if skipped:
                text += (f' {len(skipped)} game{" was" if len(skipped) == 1 else "s were"} left as they were '
                         f'because @{user.username} was already playing in them.')
            messages.success(request, text)
        return redirect('guest_list')
    return render(request, 'games/guest_list.html', {
        'guests': services.guest_names(request.user),
        'partners': services.recent_partners(request.user),
    })


@login_required
def game_new_course(request):
    """Step 1 of a new game: choose where you're playing."""
    course_id = request.GET.get('course', '')
    if course_id.isdigit():
        return redirect('game_new', course_pk=int(course_id))

    profile = get_profile(request.user)
    recent_ids = (
        Game.objects.visible_to(request.user).order_by('-date').values_list('course_id', flat=True)[:20]
    )
    seen, recent = set(), []
    for course_pk in recent_ids:
        if course_pk not in seen:
            seen.add(course_pk)
            recent.append(course_pk)
    recent_courses = sorted(Course.objects.filter(pk__in=recent[:5]), key=lambda c: recent.index(c.pk))
    return render(request, 'games/game_new_course.html', {
        'favorites': profile.favorite_courses.all(),
        'recent_courses': recent_courses,
        'all_courses': Course.objects.all(),
    })


def _setup_forms(request, course, *, game=None, initial=None, players_initial=None):
    saved_options = {}
    if game:
        saved_options = {gf.format_key: gf.options for gf in game.formats.all()}
    if request.method == 'POST':
        form = GameSetupForm(request.POST, course=course, saved_options=saved_options)
        formset = PlayerFormSet(request.POST, prefix='players')
    else:
        form = GameSetupForm(course=course, initial=initial, saved_options=saved_options)
        formset = PlayerFormSet(prefix='players', initial=players_initial)
    return form, formset


def _render_setup(request, course, form, formset, game=None):
    return render(request, 'games/game_form.html', {
        'course': course,
        'form': form,
        'formset': formset,
        'game': game,
        'suggestions': _player_suggestions(request.user),
    })


@login_required
def game_new(request, course_pk):
    """Step 2: tee, players, formats."""
    course = get_object_or_404(Course, pk=course_pk)
    if not course.tees.exists():
        messages.error(request, f'{course.display_name} has no tee information, so it can\'t be scored.')
        return redirect(course)

    me = request.user
    form, formset = _setup_forms(
        request, course,
        players_initial=[{'player': f'@{me.username}'}],
    )
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        try:
            game = services.create_game(
                creator=me,
                course=course,
                tee=form.cleaned_data['tee'],
                date=form.cleaned_data['date'],
                holes=form.cleaned_data['holes'],
                players=formset.specs(),
                formats=form.format_choices(),
                name=form.cleaned_data['name'],
                notes=form.cleaned_data['notes'],
            )
        except services.GameError as exc:
            for error in exc.errors:
                form.add_error(None, error)
        else:
            messages.success(request, 'Game created. Tee it up!')
            return redirect(game)
    return _render_setup(request, course, form, formset)


@login_required
def game_edit(request, pk):
    game = _visible_game(request, pk)
    if not game.can_manage(request.user):
        raise PermissionDenied
    if game.is_finished:
        messages.info(request, 'Reopen the game to change its setup.')
        return redirect(game)

    players_initial = [
        {
            'player': f'@{p.user.username}' if p.user else p.guest_name,
            'handicap_index': p.handicap_index,
            'team': p.team.name if p.team else '',
            'player_id': p.pk,
        }
        for p in game.players.select_related('user', 'team')
    ]
    initial = {
        'name': game.name, 'tee': game.tee, 'holes': game.holes, 'date': game.date,
        'formats': [gf.format_key for gf in game.formats.all()], 'notes': game.notes,
    }
    form, formset = _setup_forms(request, game.course, game=game, initial=initial,
                                 players_initial=players_initial)
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        try:
            services.update_game(
                game, request.user,
                tee=form.cleaned_data['tee'],
                date=form.cleaned_data['date'],
                holes=form.cleaned_data['holes'],
                players=formset.specs(),
                formats=form.format_choices(),
                name=form.cleaned_data['name'],
                notes=form.cleaned_data['notes'],
            )
        except services.GameError as exc:
            for error in exc.errors:
                form.add_error(None, error)
        else:
            messages.success(request, 'Game updated.')
            return redirect(game)
    return _render_setup(request, game.course, form, formset, game=game)


@login_required
def game_detail(request, pk):
    game = _visible_game(request, pk)
    data = services.load_game_data(game)
    return render(request, 'games/game_detail.html', {
        'game': game,
        'players': game.players.select_related('user', 'team'),
        'results': services.game_results(game, data),
        'scorecard': services.build_scorecard(data),
        'next_hole': services.next_hole_to_score(game, data),
        'card_complete': services.card_complete(game, data),
        'can_score': game.can_score(request.user),
        'can_manage': game.can_manage(request.user),
    })


@login_required
def game_leaderboard(request, pk):
    """Just the leaderboards, for the game page to refresh while a round is on."""
    game = _visible_game(request, pk)
    return render(request, 'games/_leaderboards.html', {
        'game': game,
        'results': services.game_results(game),
    })


def _owners(game, data):
    """(id, name, handicap) for whoever scores are entered for: players or teams."""
    if data.team_entry:
        return [(team.id, team.name, data.team_handicaps.get(team.id)) for team in data.teams]
    return [(player.id, player.name, player.course_handicap) for player in data.players]


def _decision_input_name(fmt, decision_field):
    return f'd-{fmt.key}-{decision_field.name}'


def _decision_panels(panels):
    """Per-hole calls laid out for the template, with the saved choice ticked."""
    laid_out = []
    for panel in panels:
        fmt = panel['format']
        for decision_field in panel['fields']:
            current = panel['values'].get(decision_field.name, '')
            laid_out.append({
                'format': fmt,
                'label': decision_field.label,
                'help': decision_field.help,
                'input_name': _decision_input_name(fmt, decision_field),
                'choices': [(value, label, value == current) for value, label in decision_field.choices],
                'undecided': not current,
            })
    return laid_out


@login_required
def hole_entry(request, pk, number):
    game = _visible_game(request, pk)
    if not game.can_score(request.user):
        messages.info(request, 'This game is finished, so scores are locked.')
        return redirect(game)

    data = services.load_game_data(game)
    numbers = [hole.number for hole in data.holes]
    if number not in numbers:
        raise Http404('That hole isn\'t part of this game.')
    position = numbers.index(number)
    hole = data.holes[position]
    owners = _owners(game, data)
    panels = services.hole_decisions(game, number, data)

    if request.method == 'POST':
        entries = {(owner_id, number): request.POST.get(f'score-{owner_id}', '').strip() or None
                   for owner_id, _, _ in owners}
        calls = {
            panel['format'].key: {
                f.name: request.POST.get(_decision_input_name(panel['format'], f), '') for f in panel['fields']
            }
            for panel in panels
        }
        try:
            with transaction.atomic():
                if calls:
                    services.record_decisions(game, request.user, number, calls, data)
                services.record_scores(game, request.user, entries)
        except services.GameError as exc:
            for error in exc.errors:
                messages.error(request, error)
            return redirect('hole_entry', pk=game.pk, number=number)
        if request.POST.get('go') == 'prev' and position > 0:
            return redirect('hole_entry', pk=game.pk, number=numbers[position - 1])
        if request.POST.get('go') == 'next' and position < len(numbers) - 1:
            return redirect('hole_entry', pk=game.pk, number=numbers[position + 1])
        messages.success(request, 'Scores saved.')
        return redirect(game)

    scores = data.team_scores if data.team_entry else data.scores
    stroke_indexes = {h.number: h.stroke_index for h in data.holes}
    # A hole nobody has scored yet starts everyone at par. Once any score is in,
    # an empty box means that player was skipped (picked up), so it stays empty.
    fresh = not any((owner_id, number) in scores for owner_id, _, _ in owners)
    rows = []
    for owner_id, name, course_hcp in owners:
        strokes = allocate_strokes(course_hcp, stroke_indexes).get(number, 0) if course_hcp else 0
        saved = scores.get((owner_id, number))
        rows.append({
            'id': owner_id,
            'name': name,
            'strokes': hole.par if fresh else saved,
            'is_default': fresh,
            'dots': range(max(strokes, 0)),
            'gives_back': strokes < 0,
        })
    return render(request, 'games/hole_entry.html', {
        'game': game,
        'hole': hole,
        'rows': rows,
        'decisions': _decision_panels(panels),
        'prev_number': numbers[position - 1] if position > 0 else None,
        'next_number': numbers[position + 1] if position < len(numbers) - 1 else None,
        'numbers': numbers,
        'scored': {n for n in numbers if all((o[0], n) in scores for o in owners)},
    })


@login_required
def scorecard_edit(request, pk):
    """The whole card as a grid, for catching up or fixing mistakes."""
    game = _visible_game(request, pk)
    if not game.can_score(request.user):
        messages.info(request, 'This game is finished, so scores are locked.')
        return redirect(game)

    data = services.load_game_data(game)
    owners = _owners(game, data)
    if request.method == 'POST':
        entries = {}
        for owner_id, _, _ in owners:
            for hole in data.holes:
                value = request.POST.get(f's-{owner_id}-{hole.number}', '').strip()
                entries[(owner_id, hole.number)] = value or None
        try:
            services.record_scores(game, request.user, entries)
        except services.GameError as exc:
            for error in exc.errors:
                messages.error(request, error)
        else:
            messages.success(request, 'Scorecard saved.')
            return redirect(game)

    return render(request, 'games/scorecard_edit.html', {
        'game': game,
        'scorecard': services.build_scorecard(data),
    })


@login_required
@require_POST
def game_finish(request, pk):
    game = _visible_game(request, pk)
    try:
        services.finish_game(game, request.user)
    except services.GamePermissionError:
        raise PermissionDenied
    messages.success(request, 'Game finished. Final results are below.')
    return redirect(game)


@login_required
@require_POST
def game_reopen(request, pk):
    game = _visible_game(request, pk)
    try:
        services.reopen_game(game, request.user)
    except services.GamePermissionError:
        raise PermissionDenied
    messages.info(request, 'Game reopened; scores can be changed again.')
    return redirect(game)


@login_required
@require_POST
def game_delete(request, pk):
    game = _visible_game(request, pk)
    try:
        services.delete_game(game, request.user)
    except services.GamePermissionError:
        raise PermissionDenied
    messages.info(request, 'Game deleted.')
    return redirect('game_list')
