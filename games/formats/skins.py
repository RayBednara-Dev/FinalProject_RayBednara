"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Skins: every hole is worth a skin, won outright by the single lowest score.
If two or more players tie for low, nobody wins it and (with carryovers on)
the skin rolls onto the next hole, so later holes can be worth several.
"""
from .base import FormatResult, GameFormat, Option, Row, join_names, positions, register
from .common import allowance_option, hole_score, scoring_option


@register
class Skins(GameFormat):
    key = 'skins'
    name = 'Skins'
    description = 'Lowest score on a hole, alone, wins the skin. Ties carry the skin to the next hole.'
    min_players = 2
    options = (
        scoring_option(),
        allowance_option(),
        Option('carryover', 'Ties carry over', 'bool', True),
        Option('value', 'Value per skin', 'int', 1, min_value=1, max_value=1000,
               help='Points (or whatever your group plays for) each skin is worth.'),
    )

    def compute(self, ctx):
        carryover = ctx.options['carryover']
        value = ctx.options['value']
        skins = {player.id: 0 for player in ctx.players}
        notes = []
        pot = 0
        done = 0
        all_ids = [player.id for player in ctx.players]

        # Skins are decided in hole order, so stop at the first hole that's
        # missing a score: a carryover can't be settled past it.
        for hole in ctx.holes:
            if not ctx.hole_complete(hole.number, all_ids):
                break
            done += 1
            pot += 1
            scores = {pid: hole_score(ctx, pid, hole.number) for pid in all_ids}
            low = min(scores.values())
            low_ids = [pid for pid, score in scores.items() if score == low]
            if len(low_ids) == 1:
                winner = ctx.player(low_ids[0])
                skins[winner.id] += pot
                notes.append((hole.number, f'{winner.name} wins {pot} skin{"s" if pot > 1 else ""} with {low}.'))
                pot = 0
            elif carryover:
                notes.append((hole.number, f'Tied at {low}, carries over ({pot} skin{"s" if pot > 1 else ""} riding).'))
            else:
                notes.append((hole.number, f'Tied at {low}; no skin.'))
                pot = 0

        complete = bool(ctx.holes) and done == len(ctx.holes)
        ordered = sorted(ctx.players, key=lambda p: (-skins[p.id], p.order))
        most = skins[ordered[0].id] if ordered else 0
        # No ranking until at least one hole has been settled.
        ranks = positions([-skins[p.id] for p in ordered]) if done else [''] * len(ordered)
        rows = [
            Row(name=p.name, position=pos, cells=[skins[p.id], skins[p.id] * value],
                highlight=most > 0 and skins[p.id] == most)
            for pos, p in zip(ranks, ordered)
        ]

        leaders = [p.name for p in ordered if most > 0 and skins[p.id] == most]
        extra = []
        if done == 0:
            summary = 'No complete holes yet.'
        elif not leaders:
            summary = f'No skins won yet thru {done}' + (f'; {pot} riding.' if pot else '.')
        elif complete:
            summary = (f'{leaders[0]} wins the most skins ({most}).' if len(leaders) == 1
                       else f'{join_names(leaders)} tie for the most skins ({most}).')
        else:
            verb = 'leads' if len(leaders) == 1 else 'lead'
            summary = f'{join_names(leaders)} {verb} with {most} thru {done}' + (f'; {pot} riding.' if pot else '.')
        if complete and pot:
            extra.append(f'{pot} skin{"s" if pot > 1 else ""} left unclaimed after a tie on the last hole.')

        return FormatResult(
            key=self.key, name=self.name, columns=['Skins', 'Value'], rows=rows, summary=summary,
            complete=complete, winners=leaders if complete else [], notes=extra, hole_notes=notes,
        )
