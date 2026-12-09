"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Stableford: points for each hole against par instead of counting strokes, so
one blow-up hole only costs you that hole. Highest total wins.
"""
from .base import FormatResult, GameFormat, Option, Row, join_names, positions, register
from .common import allowance_option, hole_score, scoring_option

# Points by score relative to par (net or gross).
STANDARD = 'standard'
MODIFIED = 'modified'


def points_for(diff, system=STANDARD):
    """diff = score − par. Standard: par 2, birdie 3, bogey 1, double bogey or worse 0.
    Modified (the pros' version): par 0, birdie 2, eagle 5, albatross 8, bogey −1, double −3."""
    if system == MODIFIED:
        if diff <= -3:
            return 8
        return {-2: 5, -1: 2, 0: 0, 1: -1}.get(diff, -3)
    return max(0, 2 - diff)


@register
class Stableford(GameFormat):
    key = 'stableford'
    name = 'Stableford'
    description = 'Points per hole: par 2, birdie 3, bogey 1, worse 0. Most points wins.'
    options = (
        scoring_option(),
        allowance_option(help='WHS suggests 95% for individual Stableford.'),
        Option('system', 'Points', 'choice', STANDARD,
               choices=((STANDARD, 'Standard (par = 2)'), (MODIFIED, 'Modified (par = 0, birdie 2, eagle 5)'))),
    )

    def compute(self, ctx):
        system = ctx.options['system']
        hole_count = len(ctx.holes)
        entries = []
        for player in ctx.players:
            total, thru = 0, 0
            for hole in ctx.holes:
                score = hole_score(ctx, player.id, hole.number)
                if score is not None:
                    total += points_for(score - hole.par, system)
                    thru += 1
            entries.append({'player': player, 'points': total, 'thru': thru})

        started = sorted((e for e in entries if e['thru']), key=lambda e: (-e['points'], e['player'].order))
        waiting = [e for e in entries if not e['thru']]
        complete = bool(ctx.holes) and all(e['thru'] == hole_count for e in entries)

        best = started[0]['points'] if started else None
        rows = [
            Row(name=e['player'].name, position=pos,
                cells=['F' if e['thru'] == hole_count else str(e['thru']), e['points']],
                highlight=e['points'] == best)
            for pos, e in zip(positions([-e['points'] for e in started]), started)
        ]
        rows += [Row(name=e['player'].name, cells=['–', '–']) for e in waiting]

        leaders = [e['player'].name for e in started if e['points'] == best]
        winners = leaders if complete else []
        if not started:
            summary = 'No scores yet.'
        elif complete:
            summary = (f'{leaders[0]} wins with {best} points.' if len(leaders) == 1
                       else f'{join_names(leaders)} tie on {best} points.')
        else:
            verb = 'leads' if len(leaders) == 1 else 'lead'
            summary = f'{join_names(leaders)} {verb} with {best} points.'

        return FormatResult(key=self.key, name=self.name, columns=['Thru', 'Points'], rows=rows,
                            summary=summary, complete=complete, winners=winners)
