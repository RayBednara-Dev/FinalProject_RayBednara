"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

The scoring-engine framework. Each format (stroke play, skins, Wolf...) is a
GameFormat subclass registered with @register. It gets a ScoreContext, which
holds plain data only (holes, players, teams, scores, options), and returns a
FormatResult: a small table plus a summary. Engines never touch the database,
so the web views and the MCP server share them and tests can feed them made-up
scorecards.
"""
from dataclasses import dataclass, field

from games import handicap

REGISTRY = {}


def register(cls):
    """Class decorator: add a format to the registry under its key."""
    REGISTRY[cls.key] = cls()
    return cls


def get_format(key):
    return REGISTRY.get(key)


def all_formats():
    return list(REGISTRY.values())


# --- Input data -------------------------------------------------------------

@dataclass(frozen=True)
class HoleInfo:
    number: int
    par: int
    stroke_index: int | None = None
    yardage: int | None = None


@dataclass(frozen=True)
class PlayerInfo:
    id: int
    name: str
    course_handicap: int | None = None
    team_id: int | None = None
    order: int = 0


@dataclass(frozen=True)
class TeamInfo:
    id: int
    name: str
    player_ids: tuple = ()


@dataclass
class ScoreContext:
    holes: list
    players: list
    teams: list = field(default_factory=list)
    scores: dict = field(default_factory=dict)       # (player_id, hole_number) -> gross strokes
    team_scores: dict = field(default_factory=dict)  # (team_id, hole_number) -> gross strokes
    decisions: dict = field(default_factory=dict)    # hole_number -> dict (this format's choices)
    options: dict = field(default_factory=dict)

    def __post_init__(self):
        self._allocations = {}
        self._stroke_indexes = {hole.number: hole.stroke_index for hole in self.holes}
        self._players = {player.id: player for player in self.players}

    @property
    def hole_numbers(self):
        return [hole.number for hole in self.holes]

    def player(self, player_id):
        return self._players[player_id]

    def team(self, team_id):
        return next(team for team in self.teams if team.id == team_id)

    def allocation(self, playing_hcp):
        """{hole_number: strokes} for a playing handicap over this game's holes."""
        if playing_hcp not in self._allocations:
            self._allocations[playing_hcp] = handicap.allocate_strokes(playing_hcp, self._stroke_indexes)
        return self._allocations[playing_hcp]

    def playing_handicap(self, player_id, allowance=100):
        return handicap.playing_handicap(self.player(player_id).course_handicap, allowance)

    def strokes(self, player_id, hole_number, allowance=100):
        return self.allocation(self.playing_handicap(player_id, allowance)).get(hole_number, 0)

    def gross(self, player_id, hole_number):
        return self.scores.get((player_id, hole_number))

    def net(self, player_id, hole_number, allowance=100):
        gross = self.gross(player_id, hole_number)
        if gross is None:
            return None
        return gross - self.strokes(player_id, hole_number, allowance)

    def holes_scored(self, player_id):
        return sum(1 for number in self.hole_numbers if (player_id, number) in self.scores)

    def hole_complete(self, hole_number, player_ids=None):
        ids = player_ids if player_ids is not None else [p.id for p in self.players]
        return all((pid, hole_number) in self.scores for pid in ids)


# --- Options ----------------------------------------------------------------

@dataclass(frozen=True)
class Option:
    """A setting a player picks when creating a game, e.g. net or gross."""
    name: str
    label: str
    kind: str              # 'choice', 'int' or 'bool'
    default: object
    choices: tuple = ()    # for 'choice': ((value, label), ...)
    help: str = ''
    min_value: int | None = None
    max_value: int | None = None


@dataclass(frozen=True)
class DecisionField:
    """A per-hole call a format needs, asked on the score entry page.

    The Wolf's partner is one; Bingo Bango Bongo's three point winners would be
    three. The saved value is one of `choices`' values (always text).
    """
    name: str
    label: str
    choices: tuple         # ((value, label), ...)
    help: str = ''


# --- Results ----------------------------------------------------------------

@dataclass
class Row:
    name: str
    cells: list
    position: str = ''
    highlight: bool = False


@dataclass
class FormatResult:
    key: str
    name: str
    columns: list
    rows: list
    summary: str = ''
    complete: bool = False
    winners: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    hole_notes: list = field(default_factory=list)   # [(hole_number, text), ...]
    name_column: str = 'Player'                        # 'Team' when the rows are teams

    @property
    def has_positions(self):
        """Ranked formats fill in positions; head-to-head ones (match play) don't."""
        return any(row.position for row in self.rows)


def to_par(value):
    """Golf notation: E, +3, −2."""
    if value == 0:
        return 'E'
    return f'+{value}' if value > 0 else f'−{abs(value)}'


def positions(values):
    """Leaderboard positions for already-sorted values, with ties: ['1', 'T2', 'T2', '4']."""
    result = []
    for index, value in enumerate(values):
        first = values.index(value)
        tied = values.count(value) > 1
        result.append(f'T{first + 1}' if tied else str(first + 1))
    return result


def verb(subject, singular, plural):
    """Team names like 'Ray & Mike' take a plural verb: verb(name, 'wins', 'win')."""
    return plural if ' & ' in subject else singular


def hcp_text(value):
    """A whole-number handicap in golf notation: 15, 0, +2 (plus = gives strokes back)."""
    if value is None:
        return '–'
    return f'+{abs(value)}' if value < 0 else str(value)


def join_names(names):
    names = list(names)
    if len(names) <= 1:
        return ''.join(names)
    return ', '.join(names[:-1]) + ' and ' + names[-1]


# --- The format base class --------------------------------------------------

class GameFormat:
    key = ''
    name = ''
    description = ''
    team_entry = False      # True when scores are entered per team (scramble)
    min_players = 1
    max_players = None
    team_size = None        # players per team, when the format is played in teams
    team_count = None       # how many teams it needs (None = two or more)
    min_holes = None        # e.g. Nassau needs a full 18
    options = ()
    has_decisions = False   # True when the format asks for per-hole calls (Wolf)

    @property
    def needs_teams(self):
        return self.team_size is not None

    @property
    def lineup(self):
        """A short badge for the setup page, e.g. 'teams of 2'."""
        return f'teams of {self.team_size}' if self.needs_teams else ''

    def decision_fields(self, ctx, hole_number):
        """The calls to ask for on `hole_number`: a list of DecisionField."""
        return []

    def team_handicaps(self, ctx):
        """For team-entry formats: {team_id: playing handicap}, shown as strokes on the card."""
        return {}

    def resolve_options(self, saved=None):
        """Defaults overlaid with saved values, coerced and clamped."""
        saved = saved or {}
        resolved = {}
        for option in self.options:
            value = saved.get(option.name, option.default)
            if option.kind == 'int':
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    value = option.default
                if option.min_value is not None:
                    value = max(option.min_value, value)
                if option.max_value is not None:
                    value = min(option.max_value, value)
            elif option.kind == 'bool':
                value = value in (True, 'true', 'True', 'on', '1', 1)
            elif option.kind == 'choice':
                if value not in {choice for choice, _ in option.choices}:
                    value = option.default
            resolved[option.name] = value
        return resolved

    def validate_setup(self, player_count, team_sizes, unassigned):
        """Return a list of problems with the line-up, or [] if it works.

        `team_sizes` lists how many players are on each team; `unassigned` is
        how many players have no team.
        """
        errors = []
        if player_count < self.min_players:
            errors.append(f'{self.name} needs at least {self.min_players} players.')
        if self.max_players is not None and player_count > self.max_players:
            errors.append(f'{self.name} allows at most {self.max_players} players.')
        if self.needs_teams:
            if unassigned:
                errors.append(f'{self.name} is a team game: put every player on a team.')
            if any(size != self.team_size for size in team_sizes):
                errors.append(f'{self.name} needs teams of exactly {self.team_size}.')
            wanted = self.team_count
            if wanted is not None and len(team_sizes) != wanted:
                errors.append(f'{self.name} needs exactly {wanted} teams.')
            elif wanted is None and len(team_sizes) < 2:
                errors.append(f'{self.name} needs at least 2 teams.')
        return errors

    def compute(self, ctx):
        raise NotImplementedError
