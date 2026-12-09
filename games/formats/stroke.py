"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Stroke play: count every stroke, lowest total wins. Players are ranked by
score to par over the holes they've finished, so a partial round still gives
a fair live leaderboard.
"""
from .base import FormatResult, GameFormat, Option, Row, join_names, positions, register, to_par


@register
class StrokePlay(GameFormat):
    key = 'stroke'
    name = 'Stroke play'
    description = 'Count every stroke. Lowest total wins; net takes off handicap strokes.'
    options = (
        Option('rank_by', 'Rank by', 'choice', 'net',
               choices=(('net', 'Net score'), ('gross', 'Gross score'))),
        Option('allowance', 'Handicap allowance (%)', 'int', 100, min_value=0, max_value=100,
               help='WHS suggests 95% for individual stroke play.'),
    )

    def compute(self, ctx):
        allowance = ctx.options['allowance']
        by_net = ctx.options['rank_by'] == 'net'
        hole_count = len(ctx.holes)

        entries = []
        for player in ctx.players:
            scored = [hole for hole in ctx.holes if ctx.gross(player.id, hole.number) is not None]
            gross = sum(ctx.gross(player.id, hole.number) for hole in scored)
            strokes = sum(ctx.strokes(player.id, hole.number, allowance) for hole in scored)
            par = sum(hole.par for hole in scored)
            net = gross - strokes
            entries.append({
                'player': player,
                'thru': len(scored),
                'gross': gross,
                'net': net,
                'to_par': (net if by_net else gross) - par,
            })

        started = sorted((e for e in entries if e['thru']), key=lambda e: (e['to_par'], e['player'].order))
        waiting = [e for e in entries if not e['thru']]
        complete = bool(ctx.holes) and all(e['thru'] == hole_count for e in entries)

        best = started[0]['to_par'] if started else None
        rows = []
        for position, entry in zip(positions([e['to_par'] for e in started]), started):
            thru = 'F' if entry['thru'] == hole_count else str(entry['thru'])
            rows.append(Row(
                name=entry['player'].name,
                position=position,
                cells=[thru, entry['gross'], entry['net'], to_par(entry['to_par'])],
                highlight=entry['to_par'] == best,
            ))
        for entry in waiting:
            rows.append(Row(name=entry['player'].name, cells=['–', '–', '–', '–']))

        leaders = [e for e in started if e['to_par'] == best]
        kind = 'net' if by_net else 'gross'
        winners = [e['player'].name for e in leaders] if complete else []
        if not started:
            summary = 'No scores yet.'
        elif complete:
            score = leaders[0]['net' if by_net else 'gross']
            if len(leaders) == 1:
                summary = f'{winners[0]} wins with {score} {kind} ({to_par(best)}).'
            else:
                summary = f'{join_names(winners)} tie at {score} {kind} ({to_par(best)}).'
        else:
            names = join_names(e['player'].name for e in leaders)
            verb = 'leads' if len(leaders) == 1 else 'lead'
            summary = f'{names} {verb} at {to_par(best)} {kind}.'

        notes = []
        if by_net:
            no_hcp = [p.name for p in ctx.players if p.course_handicap is None]
            if no_hcp:
                notes.append(f'{join_names(no_hcp)} has no handicap index and plays off scratch.'
                             if len(no_hcp) == 1 else
                             f'{join_names(no_hcp)} have no handicap index and play off scratch.')

        return FormatResult(
            key=self.key,
            name=self.name,
            columns=['Thru', 'Gross', 'Net', 'To par'],
            rows=rows,
            summary=summary,
            complete=complete,
            winners=winners,
            notes=notes,
        )
