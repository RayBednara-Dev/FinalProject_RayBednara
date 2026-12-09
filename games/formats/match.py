"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Match play and Nassau, played 1 v 1 or 2 v 2 (better ball: each side's best
score on a hole counts). Handicap strokes are taken "off the low": the lowest
handicap plays at scratch and everyone else gets the difference.
"""
from .base import FormatResult, GameFormat, Row, register, verb
from .common import (
    allowance_option, match_sides, match_strokes, run_match, scoring_option, validate_match_lineup,
)

LINEUP_HELP = 'Needs two players with no teams, or four players in two teams of two.'


def _no_lineup(fmt):
    return FormatResult(key=fmt.key, name=fmt.name, columns=[], rows=[], summary=LINEUP_HELP)


def _side_label(sides):
    """'Team' for a 2 v 2 match, 'Player' for singles."""
    return 'Team' if any(len(ids) > 1 for _, ids in sides) else 'Player'


def _fmt_points(value):
    if value is None:
        return '–'
    return str(int(value)) if value == int(value) else f'{value:g}'


@register
class MatchPlay(GameFormat):
    key = 'match'
    name = 'Match play'
    description = 'Win holes, not strokes. 1 v 1, or 2 v 2 better ball (set up two teams).'
    min_players = 2
    max_players = 4
    lineup = '1 v 1 or 2 v 2'
    options = (
        scoring_option(),
        allowance_option(help='WHS suggests 100% for singles and 90% for 2 v 2 better ball.'),
    )

    def validate_setup(self, player_count, team_sizes, unassigned):
        return validate_match_lineup(self, player_count, team_sizes, unassigned)

    def compute(self, ctx):
        sides = match_sides(ctx)
        if sides is None:
            return _no_lineup(self)
        ids = [pid for _, side_ids in sides for pid in side_ids]
        state = run_match(ctx, sides, ctx.hole_numbers, match_strokes(ctx, ids))
        names = [name for name, _ in sides]

        rows = []
        for index, name in enumerate(names):
            won = sum(1 for _, winner in state.hole_results if winner == 'AB'[index])
            rows.append(Row(name=name, cells=[won, state.status_for(index)],
                            highlight=state.leader == index))
        halved = sum(1 for _, winner in state.hole_results if winner is None)
        notes = [f'Thru {state.played}: {halved} hole{"s" if halved != 1 else ""} halved.'] if state.played else []

        return FormatResult(
            key=self.key, name=self.name, columns=['Holes won', 'Match'], rows=rows,
            summary=state.summary(names), complete=state.decided,
            winners=[names[state.leader]] if state.decided and state.leader is not None else [],
            notes=notes, name_column=_side_label(sides),
        )


@register
class Nassau(GameFormat):
    key = 'nassau'
    name = 'Nassau'
    description = 'Three matches in one: front 9, back 9 and the full 18. A point for each.'
    min_players = 2
    max_players = 4
    lineup = '1 v 1 or 2 v 2'
    min_holes = 18
    options = (
        scoring_option(),
        allowance_option(help='WHS suggests 100% for singles and 90% for 2 v 2 better ball.'),
    )

    def validate_setup(self, player_count, team_sizes, unassigned):
        return validate_match_lineup(self, player_count, team_sizes, unassigned)

    def compute(self, ctx):
        sides = match_sides(ctx)
        if sides is None:
            return _no_lineup(self)
        if len(ctx.holes) < 18:
            return FormatResult(key=self.key, name=self.name, columns=[], rows=[],
                                summary='Nassau needs an 18-hole round.')

        ids = [pid for _, side_ids in sides for pid in side_ids]
        strokes = match_strokes(ctx, ids)
        numbers = ctx.hole_numbers
        matches = [
            ('Front', run_match(ctx, sides, numbers[:9], strokes)),
            ('Back', run_match(ctx, sides, numbers[9:18], strokes)),
            ('Overall', run_match(ctx, sides, numbers[:18], strokes)),
        ]
        names = [name for name, _ in sides]

        totals = []
        for index in range(2):
            points = [state.points(index) for _, state in matches]
            totals.append(sum(p for p in points if p is not None))
        complete = all(state.decided for _, state in matches)

        rows = []
        for index, name in enumerate(names):
            cells = [state.status_for(index) for _, state in matches] + [_fmt_points(totals[index])]
            rows.append(Row(name=name, cells=cells, highlight=complete and totals[index] > totals[1 - index]))

        parts = []
        for label, state in matches:
            if state.played:
                parts.append(f'{label}: {state.summary(names).rstrip(".")}')
        summary = ' · '.join(parts) + '.' if parts else 'No holes complete yet.'
        winners = []
        if complete:
            if totals[0] != totals[1]:
                winner = 0 if totals[0] > totals[1] else 1
                winners = [names[winner]]
                summary = f'{names[winner]} {verb(names[winner], "wins", "win")} the Nassau ' \
                          f'{_fmt_points(totals[winner])}–' \
                          f'{_fmt_points(totals[1 - winner])}. ' + summary
            else:
                summary = f'Nassau tied {_fmt_points(totals[0])}–{_fmt_points(totals[1])}. ' + summary

        return FormatResult(
            key=self.key, name=self.name, columns=['Front', 'Back', 'Overall', 'Points'], rows=rows,
            summary=summary, complete=complete, winners=winners, name_column=_side_label(sides),
        )
