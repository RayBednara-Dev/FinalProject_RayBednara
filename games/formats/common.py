"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Pieces shared by several formats: the net/gross and allowance options, and a
match-play engine (used by match play and by each of Nassau's three matches).
"""
from dataclasses import dataclass, field

from games import handicap

from .base import Option, verb


def scoring_option(default='net'):
    return Option('scoring', 'Scoring', 'choice', default,
                  choices=(('net', 'Net (handicap strokes)'), ('gross', 'Gross (no strokes)')))


def allowance_option(default=100, help=''):
    return Option('allowance', 'Handicap allowance (%)', 'int', default,
                  min_value=0, max_value=100, help=help)


def hole_score(ctx, player_id, hole_number):
    """A player's score on a hole for this format: net or gross per the 'scoring' option."""
    if ctx.options.get('scoring', 'net') == 'gross':
        return ctx.gross(player_id, hole_number)
    return ctx.net(player_id, hole_number, ctx.options.get('allowance', 100))


# --- Match play -------------------------------------------------------------

def match_sides(ctx):
    """[(name, (player ids...)), (name, (...))] for a 1-v-1 or 2-v-2 match, or None.

    Two teams means a better-ball (four-ball) match between them; otherwise it
    needs exactly two players, one per side.
    """
    if len(ctx.teams) == 2 and all(team.player_ids for team in ctx.teams):
        return [(team.name, team.player_ids) for team in ctx.teams]
    if len(ctx.players) == 2:
        return [(player.name, (player.id,)) for player in ctx.players]
    return None


def match_strokes(ctx, player_ids):
    """{player_id: {hole: strokes}} with everyone playing off the lowest handicap."""
    if ctx.options.get('scoring', 'net') == 'gross':
        return {pid: {} for pid in player_ids}
    allowance = ctx.options.get('allowance', 100)
    playing = {pid: ctx.playing_handicap(pid, allowance) for pid in player_ids}
    relative = handicap.relative_to_lowest(playing)
    return {pid: ctx.allocation(relative[pid]) for pid in player_ids}


@dataclass
class MatchState:
    """Where a match stands. `margin` is positive when side A is ahead."""
    total: int
    margin: int = 0
    played: int = 0
    hole_results: list = field(default_factory=list)   # [(hole_number, 'A' | 'B' | None)]

    @property
    def remaining(self):
        return self.total - self.played

    @property
    def closed_out(self):
        return abs(self.margin) > self.remaining

    @property
    def decided(self):
        return self.closed_out or (self.remaining == 0 and self.total > 0)

    @property
    def leader(self):
        if self.margin > 0:
            return 0
        if self.margin < 0:
            return 1
        return None

    @property
    def result(self):
        """How a finished match is written: '3 & 2' if it ended early, else '1 UP'."""
        lead = abs(self.margin)
        return f'{lead} & {self.remaining}' if self.remaining > 0 else f'{lead} UP'

    def status_for(self, side):
        """From one side's point of view: '–', 'AS', '2 UP', '2 DN', 'Won 3 & 2', 'Lost 1 UP', 'Halved'."""
        if self.played == 0:
            return '–'
        if self.leader is None:
            return 'Halved' if self.decided else 'AS'
        if self.decided:
            return f'Won {self.result}' if self.leader == side else f'Lost {self.result}'
        lead = abs(self.margin)
        return f'{lead} UP' if self.leader == side else f'{lead} DN'

    def points(self, side):
        """1 for a win, ½ for a halve, 0 for a loss; None while the match is still on."""
        if not self.decided:
            return None
        if self.leader is None:
            return 0.5
        return 1.0 if self.leader == side else 0.0

    def summary(self, names):
        """A sentence about the match, e.g. 'Ray is dormie 2 thru 16.'"""
        if self.played == 0:
            return 'No holes complete yet.'
        if self.leader is None:
            return 'Match halved.' if self.decided else f'All square thru {self.played}.'
        name, lead = names[self.leader], abs(self.margin)
        if self.decided:
            return f'{name} {verb(name, "wins", "win")} {self.result}.'
        if lead == self.remaining:
            return f'{name} {verb(name, "is", "are")} dormie {lead} thru {self.played}.'
        return f'{name} {verb(name, "is", "are")} {lead} up thru {self.played}.'


def run_match(ctx, sides, hole_numbers, strokes):
    """Play a match hole by hole over `hole_numbers`.

    Each side's score on a hole is its best (lowest) player's score, net of
    match strokes unless the format is gross. The match stops at the first
    hole someone hasn't scored yet, or as soon as it's closed out.
    """
    gross_only = ctx.options.get('scoring', 'net') == 'gross'
    state = MatchState(total=len(hole_numbers))
    all_ids = [pid for _, ids in sides for pid in ids]
    for number in hole_numbers:
        if not ctx.hole_complete(number, all_ids):
            break
        best = []
        for _, ids in sides:
            scores = []
            for pid in ids:
                gross = ctx.gross(pid, number)
                scores.append(gross if gross_only else gross - strokes[pid].get(number, 0))
            best.append(min(scores))
        state.played += 1
        if best[0] < best[1]:
            state.margin += 1
            state.hole_results.append((number, 'A'))
        elif best[1] < best[0]:
            state.margin -= 1
            state.hole_results.append((number, 'B'))
        else:
            state.hole_results.append((number, None))
        if state.closed_out:
            break
    return state


def validate_match_lineup(fmt, player_count, team_sizes, unassigned):
    singles = player_count == 2 and not team_sizes
    four_ball = player_count == 4 and sorted(team_sizes) == [2, 2] and unassigned == 0
    if singles or four_ball:
        return []
    return [f'{fmt.name} is 1 against 1 (two players, no teams) or 2 against 2 '
            '(four players split into two teams).']
