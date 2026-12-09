"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Game business logic shared by the web views and the MCP server: setting up a
game, checking who may do what, recording scores, and working out results.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date as date_cls
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from accounts.models import Profile

from . import handicap
from .formats import HoleInfo, PlayerInfo, ScoreContext, TeamInfo, get_format
from .models import MAX_STROKES, Game, GameFormat, GamePlayer, HoleDecision, HoleScore, Team

MAX_PLAYERS = 12
TEAM_NAMES = ('A', 'B', 'C', 'D')


class GameError(Exception):
    """A problem the person can fix. `errors` is a list of plain-English messages."""

    def __init__(self, errors):
        self.errors = [errors] if isinstance(errors, str) else list(errors)
        super().__init__(' '.join(self.errors))


class GamePermissionError(GameError):
    pass


@dataclass
class PlayerSpec:
    """One player line when setting up a game."""
    user: object = None             # a User, or None for a guest
    guest_name: str = ''
    handicap_index: Decimal | None = None   # None for a user = use their profile index
    team: str = ''                  # 'A'-'D', or '' for no team
    existing_id: int | None = None  # GamePlayer pk when editing an existing game

    @property
    def label(self):
        return self.user.username if self.user else self.guest_name


@dataclass
class FormatChoice:
    key: str
    options: dict = field(default_factory=dict)


# --- Looking people up ------------------------------------------------------

def resolve_player_text(text):
    """'@username' tags a registered user; anything else is a guest name.

    Returns (user, guest_name). Raises GameError for an unknown username.
    """
    text = ' '.join(str(text or '').split())
    if text.startswith('@'):
        username = text[1:].strip()
        user = get_user_model().objects.filter(username__iexact=username).first()
        if user is None:
            raise GameError(f'No Golf Buddies user is called "@{username}". '
                            'Check the spelling, or leave off the @ to add them as a guest.')
        return user, ''
    if not text:
        raise GameError('Enter a player: "@username" or a guest name.')
    return None, text[:60]


def recent_partners(user, limit=12):
    """Registered users who shared a game with `user`, most recent first."""
    games = Game.objects.visible_to(user).values('pk')
    return list(
        get_user_model().objects.filter(game_entries__game__in=games)
        .exclude(pk=user.pk)
        .annotate(last_played=Max('game_entries__game__date'))
        .order_by('-last_played', 'username')[:limit]
    )


def recent_guest_names(user, limit=12):
    games = Game.objects.visible_to(user).values('pk')
    names = (
        GamePlayer.objects.filter(game__in=games, user__isnull=True)
        .values('guest_name')
        .annotate(last_played=Max('game__date'))
        .order_by('-last_played')
    )
    seen, result = set(), []
    for row in names:
        key = row['guest_name'].lower()
        if key not in seen:
            seen.add(key)
            result.append(row['guest_name'])
        if len(result) >= limit:
            break
    return result


def recently_played_course_ids(user, days):
    since = timezone.localdate() - timedelta(days=days)
    return set(Game.objects.visible_to(user).filter(date__gte=since).values_list('course_id', flat=True))


def find_user(username):
    """An active user by username ('sam' or '@sam', any case), or a GameError."""
    username = str(username or '').strip().lstrip('@').strip()
    if not username:
        raise GameError('Enter the username of their Golf Buddies account, e.g. @sam.')
    user = get_user_model().objects.filter(username__iexact=username, is_active=True).first()
    if user is None:
        raise GameError(f'No Golf Buddies user is called "@{username}". They need to register first.')
    return user


# --- Guests who sign up later -----------------------------------------------

def guest_names(creator):
    """Guest names in the games `creator` set up: [{'name', 'games', 'last_played'}], most recent first.

    Names are matched without caring about capitals, so "Sam" and "sam" are one guest.
    """
    rows = (
        GamePlayer.objects.filter(game__created_by=creator, user__isnull=True)
        .values('guest_name')
        .annotate(games=Count('game', distinct=True), last_played=Max('game__date'))
        .order_by('-last_played', 'guest_name')
    )
    merged = {}
    for row in rows:
        key = row['guest_name'].lower()
        if key in merged:
            merged[key]['games'] += row['games']
        else:
            merged[key] = {'name': row['guest_name'], 'games': row['games'], 'last_played': row['last_played']}
    return list(merged.values())


@transaction.atomic
def link_guest(creator, guest_name, user):
    """Turn a guest into a registered user in every game `creator` set up.

    Once linked, the games show up in that user's games and count in their
    stats. Handicaps and scores stay exactly as they were played. A game the
    user was already playing in as themselves is skipped. Returns
    (games linked, [games skipped]).
    """
    name = ' '.join(str(guest_name or '').split())
    placeholders = list(
        GamePlayer.objects.filter(game__created_by=creator, user__isnull=True, guest_name__iexact=name)
        .select_related('game')
    )
    if not placeholders:
        raise GameError(f'There\'s no guest called "{name}" in the games you set up.')
    linked, skipped = 0, []
    for player in placeholders:
        if GamePlayer.objects.filter(game=player.game, user=user).exists():
            skipped.append(player.game)
            continue
        player.user, player.guest_name = user, ''
        player.save(update_fields=['user', 'guest_name'])
        linked += 1
    return linked, skipped


# --- Checking a setup -------------------------------------------------------

def check_holes(tee, holes):
    errors = []
    numbers = set(tee.holes.values_list('number', flat=True))
    if not numbers:
        errors.append(f'GolfCourseAPI has no hole-by-hole data for the {tee.tee_name} tees, '
                      'so they can\'t be scored. Pick another tee.')
    elif holes in (Game.FRONT_NINE, Game.BACK_NINE) and max(numbers) <= 9:
        errors.append('This is a 9-hole tee; choose "All holes".')
    elif holes not in (Game.ALL_HOLES, Game.FRONT_NINE, Game.BACK_NINE):
        errors.append('Choose all holes, the front 9 or the back 9.')
    return errors


def check_players(players):
    errors = []
    if not players:
        errors.append('Add at least one player.')
    if len(players) > MAX_PLAYERS:
        errors.append(f'A game can have at most {MAX_PLAYERS} players.')
    user_ids = [p.user.pk for p in players if p.user]
    if len(user_ids) != len(set(user_ids)):
        errors.append('The same user is in the game twice.')
    guests = [p.guest_name.strip().lower() for p in players if not p.user]
    if any(not name for name in guests):
        errors.append('Every guest needs a name.')
    if len(guests) != len(set(guests)):
        errors.append('Two guests have the same name; add an initial to tell them apart.')
    if any(p.team and p.team not in TEAM_NAMES for p in players):
        errors.append(f'Teams must be one of {", ".join(TEAM_NAMES)}.')
    return errors


def check_formats(formats, players, hole_count=None):
    """Make sure every chosen format works with this line-up (and number of holes)."""
    errors = []
    if not formats:
        return ['Pick at least one game format.']
    chosen = []
    for choice in formats:
        fmt = get_format(choice.key)
        if fmt is None:
            errors.append(f'Unknown game format "{choice.key}".')
        else:
            chosen.append(fmt)
    keys = [fmt.key for fmt in chosen]
    if len(keys) != len(set(keys)):
        errors.append('Each format can only be picked once.')
    if len({fmt.team_entry for fmt in chosen}) > 1:
        team_games = ', '.join(f.name for f in chosen if f.team_entry)
        errors.append(f'{team_games} keeps one score per team, so it can\'t be combined '
                      'with formats that need every player\'s own score.')

    team_sizes = defaultdict(int)
    for player in players:
        if player.team:
            team_sizes[player.team] += 1
    unassigned = sum(1 for player in players if not player.team)
    for fmt in chosen:
        errors.extend(fmt.validate_setup(len(players), list(team_sizes.values()), unassigned))
        if fmt.min_holes and hole_count is not None and hole_count < fmt.min_holes:
            errors.append(f'{fmt.name} needs a {fmt.min_holes}-hole round.')
    return errors


def count_holes(tee, holes):
    numbers = list(tee.holes.values_list('number', flat=True))
    if holes == Game.FRONT_NINE:
        return sum(1 for n in numbers if n <= 9)
    if holes == Game.BACK_NINE:
        return sum(1 for n in numbers if 10 <= n <= 18)
    return len(numbers)


# --- Creating and editing games ---------------------------------------------

def _profile_index(user):
    profile = Profile.objects.filter(user=user).first()
    return profile.handicap_index if profile else None


def recalculate_handicaps(game):
    """Course handicap for every player on this game's tee and holes."""
    holes = game.played_holes()
    par = sum(hole.par for hole in holes)
    slope, rating = handicap.tee_ratings_for_holes(game.tee, game.holes)
    for player in game.players.all():
        player.course_handicap = handicap.course_handicap(
            player.handicap_index, slope=slope, course_rating=rating, par=par,
            nine_holes=len(holes) <= 9,
        )
        player.save(update_fields=['course_handicap'])


def _coerce_date(value):
    """Accept a date or 'YYYY-MM-DD' text (the MCP tools pass text)."""
    if isinstance(value, str):
        try:
            return date_cls.fromisoformat(value.strip())
        except ValueError:
            raise GameError(f'"{value}" isn\'t a date; use YYYY-MM-DD.') from None
    return value


def _validate_setup(course, tee, holes, players, formats):
    errors = []
    hole_count = None
    if tee.course_id != course.pk:
        errors.append('That tee belongs to a different course.')
    else:
        errors += check_holes(tee, holes)
        hole_count = count_holes(tee, holes)
    errors += check_players(players)
    errors += check_formats(formats, players, hole_count)
    if errors:
        raise GameError(errors)


def _sync_players(game, players):
    existing = {p.pk: p for p in game.players.all()}
    keep_ids = {spec.existing_id for spec in players if spec.existing_id}
    unknown = keep_ids - existing.keys()
    if unknown:
        raise GameError('One of the players doesn\'t belong to this game.')

    # Players left out are removed, unless they already have scores.
    for pk, player in existing.items():
        if pk not in keep_ids:
            if player.scores.exists():
                raise GameError(f'{player.name} already has scores, so they can\'t be removed.')
            player.delete()

    teams = {team.name: team for team in game.teams.all()}
    for name in {spec.team for spec in players if spec.team} - teams.keys():
        teams[name] = Team.objects.create(game=game, name=name)

    for order, spec in enumerate(players):
        index = spec.handicap_index
        if index is None and spec.user is not None and not spec.existing_id:
            index = _profile_index(spec.user)
        values = {
            'user': spec.user,
            'guest_name': '' if spec.user else spec.guest_name.strip(),
            'handicap_index': index,
            'team': teams.get(spec.team),
            'order': order,
        }
        if spec.existing_id:
            GamePlayer.objects.filter(pk=spec.existing_id).update(**values)
        else:
            GamePlayer.objects.create(game=game, **values)

    # Teams nobody is on any more are dropped.
    game.teams.filter(players__isnull=True).delete()


def _sync_formats(game, formats):
    game.formats.all().delete()
    for order, choice in enumerate(formats):
        fmt = get_format(choice.key)
        GameFormat.objects.create(
            game=game, format_key=fmt.key, options=fmt.resolve_options(choice.options), order=order
        )


@transaction.atomic
def create_game(*, creator, course, tee, date, players, formats, holes=Game.ALL_HOLES, name='', notes=''):
    """Set up a new game. Raises GameError listing every problem found."""
    date = _coerce_date(date)
    _validate_setup(course, tee, holes, players, formats)
    game = Game.objects.create(
        created_by=creator, course=course, tee=tee, date=date, holes=holes,
        name=name.strip(), notes=notes.strip(),
    )
    _sync_players(game, players)
    _sync_formats(game, formats)
    recalculate_handicaps(game)
    return game


@transaction.atomic
def update_game(game, user, *, tee, date, players, formats, holes=Game.ALL_HOLES, name='', notes=''):
    """Change a game's setup. Only the creator can, and not once it's finished."""
    if not game.can_manage(user):
        raise GamePermissionError('Only the person who created this game can change its setup.')
    if game.is_finished:
        raise GameError('This game is finished. Reopen it to change the setup.')
    date = _coerce_date(date)
    _validate_setup(game.course, tee, holes, players, formats)
    # Scramble keeps one score per team, everything else one per player, so the
    # switch can't be made once scores of the other kind are in.
    team_entry_now = any(get_format(choice.key).team_entry for choice in formats)
    if team_entry_now != uses_team_entry(game) and HoleScore.objects.filter(
        Q(player__game=game) | Q(team__game=game)
    ).exists():
        raise GameError('Scores are already in, so you can\'t switch between team-score formats '
                        '(scramble) and formats that need every player\'s score.')
    game.tee, game.date, game.holes = tee, date, holes
    game.name, game.notes = name.strip(), notes.strip()
    game.save()
    _sync_players(game, players)
    _sync_formats(game, formats)
    recalculate_handicaps(game)
    return game


def finish_game(game, user):
    if not game.can_manage(user):
        raise GamePermissionError('Only the person who created this game can finish it.')
    game.status = Game.FINISHED
    game.finished_at = timezone.now()
    game.save(update_fields=['status', 'finished_at'])


def reopen_game(game, user):
    if not game.can_manage(user):
        raise GamePermissionError('Only the person who created this game can reopen it.')
    game.status = Game.IN_PROGRESS
    game.finished_at = None
    game.save(update_fields=['status', 'finished_at'])


def delete_game(game, user):
    if not game.can_manage(user):
        raise GamePermissionError('Only the person who created this game can delete it.')
    game.delete()


# --- Scores -----------------------------------------------------------------

def uses_team_entry(game):
    return any(
        (fmt := get_format(gf.format_key)) is not None and fmt.team_entry
        for gf in game.formats.all()
    )


def _check_can_score(game, user):
    if not game.can_view(user):
        raise GamePermissionError('You\'re not part of this game.')
    if game.is_finished:
        raise GameError('This game is finished. The creator can reopen it to change scores.')


@transaction.atomic
def record_scores(game, user, entries, *, by_team=None):
    """Save strokes. `entries` maps (player_id or team_id, hole_number) -> strokes or None.

    None (or blank) clears a score. Team-entry games (scramble) take team ids.
    Returns how many scores were saved or cleared.
    """
    _check_can_score(game, user)

    team_mode = uses_team_entry(game) if by_team is None else by_team
    owners = set((game.teams if team_mode else game.players).values_list('pk', flat=True))
    hole_numbers = {hole.number for hole in game.played_holes()}

    errors, clean = [], {}
    for (owner_id, hole_number), strokes in entries.items():
        if owner_id not in owners:
            errors.append(f'{"Team" if team_mode else "Player"} {owner_id} isn\'t in this game.')
            continue
        if hole_number not in hole_numbers:
            errors.append(f'Hole {hole_number} isn\'t part of this game.')
            continue
        if strokes in (None, ''):
            clean[(owner_id, hole_number)] = None
            continue
        try:
            strokes = int(strokes)
        except (TypeError, ValueError):
            errors.append(f'"{strokes}" isn\'t a number of strokes.')
            continue
        if not 1 <= strokes <= MAX_STROKES:
            errors.append(f'Scores must be between 1 and {MAX_STROKES} (hole {hole_number}).')
            continue
        clean[(owner_id, hole_number)] = strokes
    if errors:
        raise GameError(errors)

    owner_field = 'team_id' if team_mode else 'player_id'
    changed = 0
    for (owner_id, hole_number), strokes in clean.items():
        lookup = {owner_field: owner_id, 'hole_number': hole_number}
        if strokes is None:
            changed += HoleScore.objects.filter(**lookup).delete()[0]
        else:
            HoleScore.objects.update_or_create(**lookup, defaults={'strokes': strokes})
            changed += 1

    if game.status == Game.SETUP and any(value is not None for value in clean.values()):
        game.status = Game.IN_PROGRESS
        game.save(update_fields=['status'])
    return changed


# --- Per-hole calls (the Wolf's partner, ...) -------------------------------

def hole_decisions(game, hole_number, data=None):
    """The calls to make on a hole, one panel per format that needs them:
    [{'format': GameFormat, 'fields': [DecisionField], 'values': {field name: value}}].
    """
    data = data or load_game_data(game)
    panels = []
    for game_format in game.formats.all():
        fmt = get_format(game_format.format_key)
        if fmt is None or not fmt.has_decisions:
            continue
        ctx = data.context(fmt, game_format.options)
        fields = fmt.decision_fields(ctx, hole_number)
        if fields:
            panels.append({'format': fmt, 'fields': fields, 'values': ctx.decisions.get(hole_number, {})})
    return panels


def _match_choice(decision_field, value):
    """A choice's value from its value or (for typed or MCP input) its label."""
    for choice_value, choice_label in decision_field.choices:
        if value == choice_value or value.lower() == str(choice_label).lower():
            return choice_value
    return None


@transaction.atomic
def record_decisions(game, user, hole_number, calls, data=None):
    """Save per-hole calls. `calls` maps format key -> {field name: value}.

    A blank value clears that call. Values may be a choice's value or its label
    ("lone", "Lone wolf" or "Mike"). Raises GameError listing every problem.
    """
    _check_can_score(game, user)
    if hole_number not in {hole.number for hole in game.played_holes()}:
        raise GameError(f'Hole {hole_number} isn\'t part of this game.')

    panels = {panel['format'].key: panel for panel in hole_decisions(game, hole_number, data)}
    errors, cleaned = [], {}
    for key, values in calls.items():
        panel = panels.get(key)
        if panel is None:
            errors.append(f'Nothing to decide for "{key}" on hole {hole_number}.')
            continue
        fields = {f.name: f for f in panel['fields']}
        new = {name: value for name, value in panel['values'].items() if name in fields}
        for name, value in values.items():
            decision_field = fields.get(name)
            if decision_field is None:
                errors.append(f'{panel["format"].name} has no call named "{name}".')
                continue
            value = '' if value is None else str(value).strip()
            if not value:
                new.pop(name, None)
                continue
            choice = _match_choice(decision_field, value)
            if choice is None:
                options = ', '.join(f'{label} ({val})' for val, label in decision_field.choices)
                errors.append(f'"{value}" isn\'t a choice for "{decision_field.label}". '
                              f'Choose one of: {options}.')
                continue
            new[name] = choice
        cleaned[key] = new
    if errors:
        raise GameError(errors)

    for key, new in cleaned.items():
        lookup = {'game': game, 'format_key': key, 'hole_number': hole_number}
        if new:
            HoleDecision.objects.update_or_create(**lookup, defaults={'data': new})
        else:
            HoleDecision.objects.filter(**lookup).delete()
    return cleaned


# --- Results ----------------------------------------------------------------

@dataclass
class GameData:
    """Everything the scoring engines need, loaded with a handful of queries."""
    holes: list
    players: list
    teams: list
    scores: dict
    team_scores: dict
    decisions: dict
    team_entry: bool
    team_handicaps: dict = field(default_factory=dict)   # team-entry games: team id -> strokes

    def context(self, fmt, options):
        return ScoreContext(
            holes=self.holes, players=self.players, teams=self.teams,
            scores=self.scores, team_scores=self.team_scores,
            decisions=self.decisions.get(fmt.key, {}), options=fmt.resolve_options(options),
        )


def load_game_data(game):
    holes = [HoleInfo(h.number, h.par, h.handicap, h.yardage) for h in game.played_holes()]
    players = [
        PlayerInfo(p.pk, p.name, p.course_handicap, p.team_id, p.order)
        for p in game.players.select_related('user')
    ]
    teams = [
        TeamInfo(t.pk, t.display_name, tuple(p.pk for p in t.players.all()))
        for t in game.teams.prefetch_related('players__user')
    ]
    scores, team_scores = {}, {}
    for score in HoleScore.objects.filter(player__game=game):
        scores[(score.player_id, score.hole_number)] = score.strokes
    for score in HoleScore.objects.filter(team__game=game):
        team_scores[(score.team_id, score.hole_number)] = score.strokes
    decisions = defaultdict(dict)
    for decision in game.decisions.all():
        decisions[decision.format_key][decision.hole_number] = decision.data
    data = GameData(holes, players, teams, scores, team_scores, dict(decisions), uses_team_entry(game))
    if data.team_entry:
        # A scramble team's handicap comes from its players', by the format's rules.
        for game_format in game.formats.all():
            fmt = get_format(game_format.format_key)
            if fmt is not None and fmt.team_entry:
                data.team_handicaps.update(fmt.team_handicaps(data.context(fmt, game_format.options)))
    return data


def game_results(game, data=None):
    """A FormatResult for every format in the game, in the order they were picked."""
    data = data or load_game_data(game)
    results = []
    for game_format in game.formats.all():
        fmt = get_format(game_format.format_key)
        if fmt is not None:
            results.append(fmt.compute(data.context(fmt, game_format.options)))
    return results


def _score_class(strokes, par):
    if strokes is None:
        return ''
    diff = strokes - par
    if diff <= -2:
        return 'score-eagle'
    return {-1: 'score-birdie', 0: 'score-par', 1: 'score-bogey'}.get(diff, 'score-double')


def build_scorecard(data):
    """Rows for the scorecard table: one per player (or per team in team-entry games)."""
    numbers = [hole.number for hole in data.holes]
    nines = [numbers[:9], numbers[9:]] if len(numbers) > 9 else [numbers]
    pars = {hole.number: hole.par for hole in data.holes}

    if data.team_entry:
        owners = [(t.id, t.name, data.team_handicaps.get(t.id), data.team_scores) for t in data.teams]
    else:
        owners = [(p.id, p.name, p.course_handicap, data.scores) for p in data.players]

    stroke_indexes = {hole.number: hole.stroke_index for hole in data.holes}

    def total(owner_id, scores, hole_numbers):
        values = [scores[(owner_id, n)] for n in hole_numbers if (owner_id, n) in scores]
        return sum(values) if values else None

    rows = []
    for owner_id, name, course_hcp, scores in owners:
        dots = handicap.allocate_strokes(course_hcp, stroke_indexes) if course_hcp else {}
        cells = []
        for number in numbers:
            strokes = scores.get((owner_id, number))
            cells.append({
                'hole': number,
                'strokes': strokes,
                'dots': '•' * max(dots.get(number, 0), 0),
                'css': _score_class(strokes, pars[number]),
            })
        rows.append({
            'id': owner_id,
            'name': name,
            'course_handicap': course_hcp,
            'cells': cells,
            'total': total(owner_id, scores, numbers),
            '_scores': scores,
        })

    # One table per nine for display: Out and In, with an overall total on the last.
    sections = []
    for index, nine in enumerate(nines):
        last = index == len(nines) - 1
        sections.append({
            'label': ('Out' if index == 0 else 'In') if len(nines) > 1 else 'Tot',
            'holes': [hole for hole in data.holes if hole.number in nine],
            'par': sum(pars[n] for n in nine),
            'show_total': last and len(nines) > 1,
            'rows': [
                {
                    'name': row['name'],
                    'course_handicap': row['course_handicap'],
                    'cells': [cell for cell in row['cells'] if cell['hole'] in nine],
                    'subtotal': total(row['id'], row['_scores'], nine),
                    'total': row['total'],
                }
                for row in rows
            ],
        })
    for row in rows:
        del row['_scores']
    return {
        'holes': data.holes,
        'par': sum(pars.values()),
        'rows': rows,
        'sections': sections,
    }


def _first_missing_hole(data):
    if data.team_entry:
        owners, scores = [t.id for t in data.teams], data.team_scores
    else:
        owners, scores = [p.id for p in data.players], data.scores
    for hole in data.holes:
        if any((owner, hole.number) not in scores for owner in owners):
            return hole.number
    return None


def next_hole_to_score(game, data=None):
    """The first hole that still has a missing score, or the last hole when all are in."""
    data = data or load_game_data(game)
    missing = _first_missing_hole(data)
    if missing is not None:
        return missing
    return data.holes[-1].number if data.holes else None


def card_complete(game, data=None):
    """True once every player (or team) has a score on every hole being played."""
    data = data or load_game_data(game)
    return bool(data.holes) and _first_missing_hole(data) is None
