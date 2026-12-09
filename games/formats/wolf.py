"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Wolf, for a foursome. The Wolf rotates every hole in playing order. After
watching the tee shots the Wolf either picks a partner (2 v 2) or goes it
alone against the other three: a "lone wolf" after seeing the shots, or a
"blind wolf" called before anyone tees off. Each side's best score on the hole
wins it; strokes are given off the lowest handicap, as in match play.

Points (a tied hole scores nothing):
  Wolf and partner win ............ 2 each
  The other two beat them ......... 3 each
  Lone wolf wins .................. 4  (option)
  Blind wolf wins ................. 6  (option)
  Lone or blind wolf loses ........ 1 to each of the other three
"""
from .base import (
    DecisionField, FormatResult, GameFormat, Option, Row, join_names, positions, register,
)
from .common import allowance_option, match_strokes, scoring_option

LONE, BLIND, PARTNER = 'lone', 'blind', 'partner'
PARTNER_WIN = 2
BEAT_THE_WOLF = 3
LONE_LOSS = 1
PLAYERS = 4


def _points(n):
    return f'{n} point{"s" if n != 1 else ""}'


@register
class Wolf(GameFormat):
    key = 'wolf'
    name = 'Wolf'
    description = ('The Wolf rotates each hole and picks a partner after the tee shots, '
                   'or goes it alone for more points. Most points wins.')
    min_players = PLAYERS
    max_players = PLAYERS
    lineup = '4 players'
    has_decisions = True
    options = (
        scoring_option(),
        allowance_option(help='Strokes are given off the lowest handicap.'),
        Option('lone_points', 'Lone wolf win (points)', 'int', 4, min_value=1, max_value=20),
        Option('blind_points', 'Blind wolf win (points)', 'int', 6, min_value=1, max_value=20),
    )

    # --- Who's the Wolf, and what did they call? ---------------------------

    @staticmethod
    def rotation(ctx):
        return sorted(ctx.players, key=lambda player: player.order)

    def wolf_for(self, ctx, hole_number):
        """The Wolf on a hole: the first player on the first hole played, then in turn."""
        players = self.rotation(ctx)
        return players[ctx.hole_numbers.index(hole_number) % len(players)]

    def decision_fields(self, ctx, hole_number):
        if hole_number not in ctx.hole_numbers or len(ctx.players) != PLAYERS:
            return []
        wolf = self.wolf_for(ctx, hole_number)
        choices = tuple((str(p.id), p.name) for p in self.rotation(ctx) if p.id != wolf.id)
        choices += ((LONE, 'Lone wolf'), (BLIND, 'Blind wolf'))
        lone, blind = ctx.options['lone_points'], ctx.options['blind_points']
        return [DecisionField(
            'call', f'{wolf.name} is the Wolf', choices,
            help=f'Pick a partner, or go alone: a lone wolf win is worth {lone}, blind {blind}.',
        )]

    def call_for(self, ctx, hole_number, wolf):
        """(PARTNER, partner) / (LONE, None) / (BLIND, None), or (None, None) if not called yet."""
        value = ctx.decisions.get(hole_number, {}).get('call')
        if value in (LONE, BLIND):
            return value, None
        try:
            partner = ctx.player(int(value))
        except (TypeError, ValueError, KeyError):
            return None, None
        if partner.id == wolf.id:
            return None, None
        return PARTNER, partner

    # --- Scoring -------------------------------------------------------------

    def compute(self, ctx):
        players = self.rotation(ctx)
        if len(players) != PLAYERS:
            return FormatResult(key=self.key, name=self.name, columns=[], rows=[],
                                summary='Wolf needs exactly 4 players.')

        ids = [player.id for player in players]
        strokes = match_strokes(ctx, ids)
        gross_only = ctx.options['scoring'] == 'gross'
        bonus = {LONE: ctx.options['lone_points'], BLIND: ctx.options['blind_points']}

        def score(player, number):
            gross = ctx.gross(player.id, number)
            return gross if gross_only else gross - strokes[player.id].get(number, 0)

        points = dict.fromkeys(ids, 0)
        notes, waiting = [], []
        settled = 0
        for index, hole in enumerate(ctx.holes):
            wolf = players[index % PLAYERS]
            call, partner = self.call_for(ctx, hole.number, wolf)
            if not ctx.hole_complete(hole.number, ids):
                continue
            if call is None:
                waiting.append(hole.number)
                continue
            settled += 1

            wolf_side = [wolf, partner] if partner else [wolf]
            others = [p for p in players if p not in wolf_side]
            wolf_best = min(score(p, hole.number) for p in wolf_side)
            other_best = min(score(p, hole.number) for p in others)
            other_names = join_names(p.name for p in others)

            if wolf_best == other_best:
                text = f'Halved at {wolf_best}: no points.'
            elif call == PARTNER and wolf_best < other_best:
                for p in wolf_side:
                    points[p.id] += PARTNER_WIN
                text = f'{wolf.name} (Wolf) & {partner.name} win with {wolf_best}: {_points(PARTNER_WIN)} each.'
            elif call == PARTNER:
                for p in others:
                    points[p.id] += BEAT_THE_WOLF
                text = f'{other_names} beat the Wolf with {other_best}: {_points(BEAT_THE_WOLF)} each.'
            elif wolf_best < other_best:
                points[wolf.id] += bonus[call]
                text = f'{wolf.name} goes {call} and wins with {wolf_best}: {_points(bonus[call])}.'
            else:
                for p in others:
                    points[p.id] += LONE_LOSS
                text = (f'{wolf.name} goes {call} and loses, {wolf_best} to {other_best}: '
                        f'{_points(LONE_LOSS)} each to {other_names}.')
            notes.append((hole.number, text))

        complete = bool(ctx.holes) and settled == len(ctx.holes)
        ordered = sorted(players, key=lambda p: -points[p.id])
        ranks = positions([-points[p.id] for p in ordered]) if settled else [''] * len(ordered)
        most = points[ordered[0].id]
        rows = [
            Row(name=p.name, position=rank, cells=[points[p.id]], highlight=settled > 0 and points[p.id] == most)
            for rank, p in zip(ranks, ordered)
        ]

        leaders = [p.name for p in ordered if points[p.id] == most]
        if not settled:
            summary = 'No holes settled yet.'
        elif complete:
            summary = (f'{leaders[0]} wins with {_points(most)}.' if len(leaders) == 1
                       else f'{join_names(leaders)} tie on {_points(most)}.')
        else:
            verb = 'leads' if len(leaders) == 1 else 'lead'
            summary = f'{join_names(leaders)} {verb} with {_points(most)} after {settled} hole{"s" if settled != 1 else ""}.'

        extra = []
        if waiting:
            holes = ', '.join(str(n) for n in waiting)
            extra.append(f'Waiting for the Wolf\'s call on hole{"s" if len(waiting) > 1 else ""} {holes}.')

        return FormatResult(
            key=self.key, name=self.name, columns=['Points'], rows=rows, summary=summary,
            complete=complete, winners=leaders if complete else [], notes=extra, hole_notes=notes,
        )
