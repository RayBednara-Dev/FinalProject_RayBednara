"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

The Golf Buddies MCP server: lets Claude search courses, set up games, keep
score and report winners, acting as one Golf Buddies user.

It runs on this machine with `python manage.py run_mcp` (stdio), sharing the
web app's database. The user is picked by the GOLF_MCP_TOKEN environment
variable, a personal token made on the website's profile page, and every tool
goes through the same service functions and permission checks as the website.

FastMCP runs tools in an asyncio event loop, where Django refuses ORM queries
(SynchronousOnlyOperation). So each tool is `async def` and runs the real work,
in golfmcp/tools.py, through asgiref's sync_to_async on Django's sync thread.
"""
import logging
import os
from typing import Annotated, Literal

from asgiref.sync import sync_to_async
from django.db import close_old_connections, connection, reset_queries
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from accounts.mcp_tokens import user_for_token
from courses.client import GolfCourseAPIError
from games.services import GameError

from . import tools

TOKEN_ENV = 'GOLF_MCP_TOKEN'

# Creating a FastMCP sets up logging for the whole process (a stderr handler
# on the root logger). Importing this module, as the tests do, shouldn't change
# logging, so the root logger is put back afterwards and run_mcp sets logging
# up when it really starts the server.
_root = logging.getLogger()
_root_state = (_root.level, list(_root.handlers))

mcp = FastMCP(
    'golf-buddies',
    instructions=(
        'Golf Buddies keeps score for golf games played with friends, with handicaps and several '
        'game formats at once (stroke play, skins, Nassau, Wolf, Vegas, scramble...). A usual flow:'
        'search_courses -> get_course (choose a tee_id) -> list_formats -> create_game -> '
        'enter_hole_scores after each hole (or enter_scorecard for a whole card) -> get_leaderboard '
        '-> finish_game. Players are "@username" for Golf Buddies users or a plain name for guests. '
        'Searching GolfCourseAPI and importing a new course use a small daily request budget '
        '(shown in results), so prefer courses already saved in Golf Buddies.'
    ),
)
_root.setLevel(_root_state[0])
_root.handlers[:] = _root_state[1]

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
CHANGES_GAME = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


class NotConnected(GameError):
    pass


def current_user():
    """The Golf Buddies user GOLF_MCP_TOKEN belongs to. Checked on every call, so revoking works at once."""
    token = os.environ.get(TOKEN_ENV, '').strip()
    if not token:
        raise NotConnected(
            f'Golf Buddies isn\'t connected to an account: {TOKEN_ENV} isn\'t set. Make a token on the '
            'website\'s Profile page (Claude access) and add the server again with the command shown there.'
        )
    user = user_for_token(token)
    if user is None:
        raise NotConnected(
            'The Golf Buddies token was turned off or replaced. Make a new one on the website\'s '
            'Profile page (Claude access) and add the server again with the command shown there.'
        )
    return user


def _call(fn, kwargs):
    """Run one tool as the token's user, turning problems a person can fix into {"error": ...}."""
    # Like a web request: drop a dead database connection first. (Not inside a
    # test's transaction, where closing it would throw the test data away.)
    if not connection.in_atomic_block:
        close_old_connections()
    reset_queries()
    try:
        return fn(current_user(), **kwargs)
    except GameError as exc:
        error = {'error': ' '.join(exc.errors)}
        if len(exc.errors) > 1:
            error['problems'] = exc.errors
        return error
    except GolfCourseAPIError as exc:
        return {'error': str(exc)}


async def run_tool(fn, **kwargs):
    return await sync_to_async(_call, thread_sensitive=True)(fn, kwargs)


# --- Input shapes for create_game -------------------------------------------

class PlayerIn(BaseModel):
    player: str = Field(description='"@username" to tag a Golf Buddies user (their profile handicap is used), '
                                    'or any other name to add a guest, e.g. "Mike".')
    handicap_index: str | float | None = Field(
        None, description='Handicap index, e.g. "12.4"; a plus handicap is "+2.3". '
                          'Leave out for a user to use their profile index.')
    team: str | None = Field(None, description='Team letter A, B, C or D, for team formats.')


class FormatIn(BaseModel):
    key: str = Field(description='A format key from list_formats, e.g. "stroke", "skins", "nassau", "wolf".')
    options: dict[str, str | int | bool] = Field(
        default_factory=dict,
        description='Optional settings from list_formats, e.g. {"scoring": "gross"} or {"allowance": 90}. '
                    'Leave out for the defaults.')


GameId = Annotated[int, Field(description='The game_id from list_my_games or create_game.')]
HoleNumber = Annotated[int, Field(description='Hole number as on the scorecard, e.g. 1-18 (10-18 on a back nine).')]


# --- Account and courses ----------------------------------------------------

@mcp.tool(annotations=READ_ONLY)
async def whoami() -> dict:
    """Who Claude is acting as in Golf Buddies: username, handicap index, how many games, and how
    many GolfCourseAPI requests are left today. Use it to check the connection works."""
    return await run_tool(tools.whoami)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
async def search_courses(
    query: Annotated[str, Field(description='Part of the course or club name, e.g. "smoky hill". GolfCourseAPI '
                                            'searches names only, not towns or states.')],
    search_golfcourseapi: Annotated[bool, Field(
        description='Also search GolfCourseAPI (uses 1 daily request unless searched in the last week). '
                    'Happens automatically when no saved course matches.')] = False,
) -> dict:
    """Find golf courses. Courses already saved in Golf Buddies come back with a course_id and can be
    used right away. GolfCourseAPI results have an api_id: pass it to get_course to save that course
    (1 request) before creating a game there."""
    return await run_tool(tools.search_courses, query=query, search_golfcourseapi=search_golfcourseapi)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
async def get_course(
    course_id: Annotated[int | None, Field(description='A saved course\'s course_id.')] = None,
    api_id: Annotated[str, Field(description='A GolfCourseAPI api_id (8 characters) from search_courses. '
                                             'Saves the course if it isn\'t already, using 1 request.')] = '',
) -> dict:
    """A course with its tees (tee_id, par, yards, rating, slope). Give course_id or api_id. A tee with
    can_be_scored=false has no hole-by-hole data, so games can't be played on it."""
    return await run_tool(tools.get_course, course_id=course_id, api_id=api_id)


@mcp.tool(annotations=READ_ONLY)
async def list_favorite_courses() -> dict:
    """The user's favorite (starred) courses, with their course_id for get_course or create_game."""
    return await run_tool(tools.list_favorite_courses)


@mcp.tool(annotations=READ_ONLY)
async def pick_random_course(
    skip_recently_played: Annotated[bool, Field(
        description='Skip favorites played in the last two weeks.')] = False,
) -> dict:
    """Pick one of the user's favorite courses at random ("where should we play?"), with its tees."""
    return await run_tool(tools.pick_random_course, skip_recently_played=skip_recently_played)


# --- Setting up a game ------------------------------------------------------

@mcp.tool(annotations=READ_ONLY)
async def list_formats() -> dict:
    """Every game format Golf Buddies can score, with how many players or teams it needs and its
    options (net or gross, handicap allowance, points...). Several formats can run in one game."""
    return await run_tool(tools.list_formats)


@mcp.tool(annotations=CHANGES_GAME)
async def create_game(
    course_id: Annotated[int, Field(description='A saved course\'s course_id.')],
    tee_id: Annotated[int, Field(description='A tee_id from get_course.')],
    players: Annotated[list[PlayerIn], Field(description='Everyone playing, in order (Wolf uses this '
                                                         'order for who is the Wolf). Include the user '
                                                         'too if they are playing.')],
    formats: Annotated[list[FormatIn], Field(description='One or more formats to score, e.g. '
                                                         '[{"key": "stroke"}, {"key": "skins"}].')],
    date: Annotated[str, Field(description='YYYY-MM-DD. Leave out for today.')] = '',
    holes: Annotated[Literal['all', 'front', 'back'], Field(description='All holes, front 9 or back 9.')] = 'all',
    name: Annotated[str, Field(description='Optional name, e.g. "Saturday skins".')] = '',
    notes: Annotated[str, Field(description='Optional notes, e.g. the stakes.')] = '',
) -> dict:
    """Set up a new game; the user becomes its creator. Course handicaps are worked out from each
    player's index and the tee. Returns the game with its game_id, players, holes and scorecard."""
    return await run_tool(
        tools.create_game, course_id=course_id, tee_id=tee_id,
        players=[player.model_dump() for player in players],
        formats=[fmt.model_dump() for fmt in formats],
        date=date, holes=holes, name=name, notes=notes,
    )


# --- Playing ----------------------------------------------------------------

@mcp.tool(annotations=READ_ONLY)
async def list_my_games(
    status: Annotated[Literal['active', 'finished', 'all'], Field(
        description='"active" = not finished yet.')] = 'active',
    limit: Annotated[int, Field(description='How many, newest first (1-50).', ge=1, le=50)] = 10,
) -> dict:
    """Games the user created or was tagged in, newest first, with each game_id, course, date,
    status, players and formats. Use get_game for the scorecard."""
    return await run_tool(tools.list_my_games, status=status, limit=limit)


@mcp.tool(annotations=READ_ONLY)
async def get_game(game_id: GameId) -> dict:
    """Everything about one game: players (player_id, handicaps, teams), formats, every hole's par and
    stroke index, the scorecard so far, the next hole to score, and a one-line standing per format."""
    return await run_tool(tools.get_game, game_id=game_id)


@mcp.tool(annotations=READ_ONLY)
async def get_hole(game_id: GameId, hole_number: HoleNumber) -> dict:
    """One hole of a game: par, stroke index, yards, each player's score so far and handicap strokes
    on the hole, and any calls to make (e.g. the Wolf's partner, or Bingo Bango Bongo's points)."""
    return await run_tool(tools.get_hole, game_id=game_id, hole_number=hole_number)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                      openWorldHint=False))
async def enter_hole_scores(
    game_id: GameId,
    hole_number: HoleNumber,
    scores: Annotated[dict[str, int | None], Field(
        description='Gross strokes by player, e.g. {"Ray": 4, "Mike": 5}. Use a name, @username or '
                    'player_id; in scramble games a team ("A", "Team A") or one of its players. '
                    'null clears that score (e.g. a player who picked up).')],
) -> dict:
    """Save gross strokes for one hole (handicaps are applied automatically). Entering a score again
    replaces it. Returns the next hole to score and the standings after this hole."""
    return await run_tool(tools.enter_hole_scores, game_id=game_id, hole_number=hole_number, scores=scores)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                      openWorldHint=False))
async def enter_scorecard(
    game_id: GameId,
    scores: Annotated[dict[str, list[int | None]], Field(
        description='Each player\'s gross strokes in hole order, starting with the game\'s first hole '
                    '(hole 10 on a back nine), e.g. {"Ray": [4, 5, 3, 4]}. A shorter list fills the first '
                    'holes; null skips a hole and leaves what is there.')],
) -> dict:
    """Save many holes at once, e.g. a whole card read off paper. Returns the standings."""
    return await run_tool(tools.enter_scorecard, game_id=game_id, scores=scores)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                      openWorldHint=False))
async def record_hole_decision(
    game_id: GameId,
    hole_number: HoleNumber,
    choice: Annotated[str, Field(
        description='The answer, as listed in get_hole\'s calls_to_make: for Wolf a partner\'s name, '
                    '"Lone wolf" or "Blind wolf"; for Bingo Bango Bongo the player who earned the point. '
                    'An empty string clears the call.')],
    format_key: Annotated[str, Field(description='Only needed if more than one format asks for a call.')] = '',
    call: Annotated[str, Field(description='Only needed if the format asks more than one question: '
                                           'Bingo Bango Bongo asks "bingo", "bango" and "bongo".')] = '',
) -> dict:
    """Record a per-hole call a format needs, like who the Wolf picked as a partner or who earned
    a Bingo Bango Bongo point (one call per point). get_hole shows what to decide on a hole."""
    return await run_tool(tools.record_hole_decision, game_id=game_id, hole_number=hole_number,
                          choice=choice, format_key=format_key, call=call)


# --- The golfer -------------------------------------------------------------

@mcp.tool(annotations=READ_ONLY)
async def get_my_stats() -> dict:
    """The user's golf stats from finished games: rounds, average and best scores (18 and 9 holes),
    scoring breakdown (birdies, pars, bogeys...), average by par, recent trend, format wins and
    recent rounds. Gross scores only."""
    return await run_tool(tools.get_my_stats)


@mcp.tool(annotations=CHANGES_GAME)
async def link_guest(
    guest_name: Annotated[str, Field(description='The guest\'s name as it was entered in games, e.g. "Sam".')],
    username: Annotated[str, Field(description='Their new Golf Buddies account, e.g. "@sam".')],
) -> dict:
    """When a friend who played as a guest signs up, link that guest name to their account in every
    game the user set up, so the games show in the friend's history and stats. Scores and handicaps
    don't change. Confirm the name and account with the user first."""
    return await run_tool(tools.link_guest, guest_name=guest_name, username=username)


# --- Results ----------------------------------------------------------------

@mcp.tool(annotations=READ_ONLY)
async def get_leaderboard(
    game_id: GameId,
    format_key: Annotated[str, Field(description='Just one format, e.g. "skins". Leave out for all.')] = '',
    hole_by_hole: Annotated[bool, Field(description='Add hole-by-hole notes (who won each skin...).')] = False,
) -> dict:
    """The leaderboard for every format in a game: positions, totals, a summary line and, once a
    format is decided, its winners. Works mid-round ("thru 7")."""
    return await run_tool(tools.get_leaderboard, game_id=game_id, format_key=format_key,
                          hole_by_hole=hole_by_hole)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
async def finish_game(
    game_id: GameId,
    even_if_incomplete: Annotated[bool, Field(
        description='Finish even though some scores are missing. Ask the user first.')] = False,
) -> dict:
    """Mark a game finished, which locks its scores, and return the winners of each format. Only the
    game's creator can do this, and normally only once every score is in."""
    return await run_tool(tools.finish_game, game_id=game_id, even_if_incomplete=even_if_incomplete)
