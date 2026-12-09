"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Shared builders for game tests.
"""
from decimal import Decimal

from django.contrib.auth.models import User

from courses import services as course_services
from courses.models import TeeBox
from courses.tests.fixtures import course_data
from games import services
from games.formats import HoleInfo, PlayerInfo, ScoreContext, TeamInfo, get_format
from games.services import FormatChoice, PlayerSpec

PASSWORD = 'fairway-Test-9182'


def make_context(fmt_key, holes, players, scores, options=None, teams=None, team_scores=None, decisions=None):
    """Build a ScoreContext from simple lists.

    holes:   [(par, stroke_index), ...] for holes 1, 2, 3...
    players: [(name, course_handicap), ...] or (name, course_handicap, team_id)
    scores:  {name: [strokes for hole 1, hole 2, ...]} (None = not entered yet)
    teams:   [(team_id, name, [player names])]
    team_scores: {team_id: [strokes...]}
    """
    hole_infos = [HoleInfo(number=i + 1, par=par, stroke_index=si) for i, (par, si) in enumerate(holes)]
    ids = {}
    player_infos = []
    for order, entry in enumerate(players):
        name, hcp = entry[0], entry[1]
        team_id = entry[2] if len(entry) > 2 else None
        ids[name] = order + 1
        player_infos.append(PlayerInfo(id=order + 1, name=name, course_handicap=hcp, team_id=team_id, order=order))
    score_map = {}
    for name, strokes in scores.items():
        for number, value in enumerate(strokes, start=1):
            if value is not None:
                score_map[(ids[name], number)] = value
    team_infos = [TeamInfo(tid, tname, tuple(ids[n] for n in members)) for tid, tname, members in teams or []]
    team_map = {}
    for team_id, strokes in (team_scores or {}).items():
        for number, value in enumerate(strokes, start=1):
            if value is not None:
                team_map[(team_id, number)] = value
    fmt = get_format(fmt_key)
    return fmt, ScoreContext(
        holes=hole_infos, players=player_infos, teams=team_infos, scores=score_map,
        team_scores=team_map, decisions=decisions or {}, options=fmt.resolve_options(options or {}),
    )


def make_user(username, index=None, **names):
    user = User.objects.create_user(username, password=PASSWORD, **names)
    if index is not None:
        user.profile.handicap_index = Decimal(index)
        user.profile.save()
    return user


def make_course():
    """The Smoky Hill test course: Blue tee 72.4/131 par 72, and a 9-hole Red tee."""
    course = course_services.save_course(course_data())
    blue = course.tees.get(gender=TeeBox.MALE, tee_name='Blue')
    return course, blue


def make_game(creator, players, *, formats=('stroke',), holes='all', course=None, tee=None):
    """players: list of User objects or guest-name strings (or PlayerSpec)."""
    if course is None:
        course, tee = make_course()
    specs = []
    for player in players:
        if isinstance(player, PlayerSpec):
            specs.append(player)
        elif isinstance(player, str):
            specs.append(PlayerSpec(guest_name=player))
        else:
            specs.append(PlayerSpec(user=player))
    return services.create_game(
        creator=creator, course=course, tee=tee, date='2026-12-09', holes=holes,
        players=specs, formats=[FormatChoice(key) for key in formats],
    )
