"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Vegas, two teams of two. On every hole each team puts its two scores together
as one number, low score first: a 4 and a 5 make 45. The lower number wins the
hole by the difference, so 45 against 56 is 11 points. A score of 10 or more
goes first (4 and 10 make 104), which is why Vegas can swing fast.

Birdie flip (an option, on by default): when one team makes a birdie, the
other team's number is turned around, high score first, so their 45 becomes
54. If both teams birdie, nothing flips. Strokes are given off the lowest
handicap, as in match play, and a birdie counts net when playing net.
"""
from .base import FormatResult, GameFormat, Option, Row, positions, register, verb
from .common import allowance_option, match_strokes, scoring_option
from .team import thru_text

TEAMS, TEAM_SIZE = 2, 2


def vegas_number(scores, flip=False):
    """Two scores as one Vegas number: (5, 4) -> 45, flipped -> 54, (4, 10) -> 104.

    A net score below 1 (an ace on a stroke hole) counts as 1 so the number
    still reads as two scores side by side.
    """
    low, high = sorted(max(score, 1) for score in scores)
    if flip or high >= 10:
        return int(f'{high}{low}')
    return int(f'{low}{high}')


def signed_points(value):
    return f'+{value}' if value > 0 else (f'−{abs(value)}' if value < 0 else '0')


def _points(n):
    return f'{n} point{"s" if n != 1 else ""}'


@register
class Vegas(GameFormat):
    key = 'vegas'
    name = 'Vegas'
    description = ('Two teams of two. Each team puts its scores together, low first (a 4 and a 5 make 45); '
                   'the lower number wins the difference in points. A birdie flips the other team\'s number.')
    team_size = TEAM_SIZE
    team_count = TEAMS
    options = (
        scoring_option(),
        allowance_option(help='Strokes are given off the lowest handicap.'),
        Option('birdie_flip', 'A birdie flips the other team\'s number', 'bool', True,
               help='Their 45 becomes 54. If both teams birdie, nothing flips.'),
    )

    def compute(self, ctx):
        teams = ctx.teams
        if len(teams) != TEAMS or any(len(team.player_ids) != TEAM_SIZE for team in teams):
            return FormatResult(key=self.key, name=self.name, columns=[], rows=[],
                                summary='Vegas needs two teams of two.', name_column='Team')

        ids = [pid for team in teams for pid in team.player_ids]
        strokes = match_strokes(ctx, ids)
        gross_only = ctx.options['scoring'] == 'gross'
        birdie_flip = ctx.options['birdie_flip']

        def score(pid, number):
            gross = ctx.gross(pid, number)
            return gross if gross_only else gross - strokes[pid].get(number, 0)

        margin = 0          # points, positive when the first team is ahead
        settled = 0
        notes = []
        for hole in ctx.holes:
            # A hole counts once all four scores are in; a pick-up has no Vegas number.
            if not ctx.hole_complete(hole.number, ids):
                continue
            settled += 1
            pairs = [[score(pid, hole.number) for pid in team.player_ids] for team in teams]
            birdies = [min(pair) < hole.par for pair in pairs]
            flips = [False, False]
            if birdie_flip and birdies[0] != birdies[1]:
                flips = [birdies[1], birdies[0]]       # the team without the birdie flips
            numbers = [vegas_number(pair, flip) for pair, flip in zip(pairs, flips)]
            difference = numbers[1] - numbers[0]
            margin += difference

            parts = []
            for team, number, birdie, flipped in zip(teams, numbers, birdies, flips):
                tag = ' (birdie)' if birdie and birdie_flip else (' (flipped)' if flipped else '')
                parts.append(f'{team.name} {number}{tag}')
            if difference:
                winner = teams[0] if difference > 0 else teams[1]
                outcome = f'{winner.name} +{abs(difference)}'
            else:
                outcome = 'no points'
            notes.append((hole.number, f'{parts[0]}, {parts[1]}: {outcome}.'))

        complete = bool(ctx.holes) and settled == len(ctx.holes)
        points = {teams[0].id: margin, teams[1].id: -margin}
        ordered = sorted(teams, key=lambda team: -points[team.id])
        ranks = positions([-points[team.id] for team in ordered]) if settled else ['', '']
        rows = [
            Row(name=team.name, position=rank, highlight=settled > 0 and points[team.id] == max(points.values()),
                cells=[thru_text(settled, len(ctx.holes)) if settled else '–',
                       signed_points(points[team.id]) if settled else '–'])
            for rank, team in zip(ranks, ordered)
        ]

        leader, lead = ordered[0].name, abs(margin)
        holes = f'{settled} hole{"s" if settled != 1 else ""}'
        if not settled:
            summary = 'No holes complete yet.'
        elif margin == 0:
            summary = 'The teams finish all square.' if complete else f'All square after {holes}.'
        elif complete:
            summary = f'{leader} {verb(leader, "wins", "win")} by {_points(lead)}.'
        else:
            summary = f'{leader} {verb(leader, "leads", "lead")} by {_points(lead)} after {holes}.'

        # Head to head, like match play: a halved game has no winner.
        winners = [leader] if complete and margin else []
        return FormatResult(
            key=self.key, name=self.name, columns=['Thru', 'Points'], rows=rows, summary=summary,
            complete=complete, winners=winners, hole_notes=notes, name_column='Team',
        )
