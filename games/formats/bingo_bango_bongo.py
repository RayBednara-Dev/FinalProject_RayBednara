"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Bingo Bango Bongo: three points on every hole, for things that happen on the
way to the hole rather than the score.

  Bingo .... first ball on the green
  Bango .... closest to the pin once every ball is on the green
  Bongo .... first to hole out

Whoever is furthest from the hole plays first, so a high handicapper gets
real chances. The points are recorded as per-hole calls (like the Wolf's
partner); the strokes don't decide anything. Most points wins.
"""
from .base import DecisionField, FormatResult, GameFormat, Row, join_names, positions, register

# (call name, label, what earns it)
POINTS = (
    ('bingo', 'Bingo', 'first on the green'),
    ('bango', 'Bango', 'closest to the pin once everyone is on'),
    ('bongo', 'Bongo', 'first to hole out'),
)


def _points(n):
    return f'{n} point{"s" if n != 1 else ""}'


@register
class BingoBangoBongo(GameFormat):
    key = 'bingo_bango_bongo'
    name = 'Bingo Bango Bongo'
    description = ('Three points a hole: first on the green (Bingo), closest to the pin once everyone is on '
                   '(Bango) and first to hole out (Bongo). Most points wins.')
    min_players = 2
    has_decisions = True

    @staticmethod
    def players(ctx):
        return sorted(ctx.players, key=lambda player: player.order)

    def decision_fields(self, ctx, hole_number):
        if hole_number not in ctx.hole_numbers or len(ctx.players) < self.min_players:
            return []
        choices = tuple((str(player.id), player.name) for player in self.players(ctx))
        return [DecisionField(name, f'{label}: {what}', choices) for name, label, what in POINTS]

    def winners_on(self, ctx, hole_number, by_id):
        """[player or None] for Bingo, Bango and Bongo on a hole."""
        calls = ctx.decisions.get(hole_number, {})
        return [by_id.get(calls.get(name)) for name, _, _ in POINTS]

    def compute(self, ctx):
        players = self.players(ctx)
        if len(players) < self.min_players:
            return FormatResult(key=self.key, name=self.name, columns=[], rows=[],
                                summary='Bingo Bango Bongo needs at least 2 players.')

        by_id = {str(player.id): player for player in players}
        tally = {player.id: [0] * len(POINTS) for player in players}
        notes, waiting = [], []
        settled = started = 0
        for hole in ctx.holes:
            winners = self.winners_on(ctx, hole.number, by_id)
            for index, player in enumerate(winners):
                if player:
                    tally[player.id][index] += 1
            if any(winners):
                started += 1
                notes.append((hole.number, ', '.join(
                    f'{label} {player.name}' for (_, label, _), player in zip(POINTS, winners) if player
                ) + '.'))
            if all(winners):
                settled += 1
            elif any(winners) or ctx.hole_complete(hole.number):
                waiting.append(hole.number)

        total = {pid: sum(counts) for pid, counts in tally.items()}
        complete = bool(ctx.holes) and settled == len(ctx.holes)
        ordered = sorted(players, key=lambda p: (-total[p.id], p.order))
        most = total[ordered[0].id]
        ranks = positions([-total[p.id] for p in ordered]) if started else [''] * len(ordered)
        rows = [
            Row(name=p.name, position=rank, cells=[*tally[p.id], total[p.id]],
                highlight=most > 0 and total[p.id] == most)
            for rank, p in zip(ranks, ordered)
        ]

        leaders = [p.name for p in ordered if most > 0 and total[p.id] == most]
        if not leaders:
            summary = 'No points yet.'
        elif complete:
            summary = (f'{leaders[0]} wins with {_points(most)}.' if len(leaders) == 1
                       else f'{join_names(leaders)} tie on {_points(most)}.')
        else:
            verb = 'leads' if len(leaders) == 1 else 'lead'
            holes = f'{started} hole{"s" if started != 1 else ""}'
            summary = f'{join_names(leaders)} {verb} with {_points(most)} after {holes}.'

        extra = []
        if waiting:
            listed = ', '.join(str(n) for n in waiting)
            extra.append(f'Points still to give out on hole{"s" if len(waiting) > 1 else ""} {listed}.')

        return FormatResult(
            key=self.key, name=self.name, columns=[label for _, label, _ in POINTS] + ['Points'], rows=rows,
            summary=summary, complete=complete, winners=leaders if complete else [], notes=extra,
            hole_notes=notes,
        )
