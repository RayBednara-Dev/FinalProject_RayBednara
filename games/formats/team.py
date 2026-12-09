"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Team stroke play.

Best ball (four-ball): everyone plays their own ball and each team counts its
better score on every hole.

Scramble: everyone hits, the team picks the best shot and all play from there,
so there's one score per team per hole. The team's handicap is a share of its
players' course handicaps (WHS team allowances).
"""
from decimal import Decimal

from games.handicap import round_half_up

from .base import FormatResult, GameFormat, Row, hcp_text, join_names, positions, register, to_par, verb
from .common import allowance_option, hole_score, scoring_option

# WHS scramble allowances, applied to course handicaps from lowest to highest.
SCRAMBLE_ALLOWANCES = {2: (35, 15), 3: (30, 20, 10), 4: (25, 20, 15, 10)}


def scramble_handicap(course_handicaps):
    """A scramble team's handicap, e.g. 10 and 20 → 35% × 10 + 15% × 20 = 6.5 → 7."""
    handicaps = sorted(h or 0 for h in course_handicaps)
    shares = SCRAMBLE_ALLOWANCES.get(len(handicaps))
    if shares is None:
        return 0
    return round_half_up(sum(Decimal(h) * Decimal(pct) / 100 for h, pct in zip(handicaps, shares)))


def thru_text(thru, hole_count):
    return 'F' if thru == hole_count else str(thru)


def rank_teams(fmt, entries, hole_count, kind, columns, cells, single_team_ok=False):
    """Shared leaderboard for team stroke play.

    `entries`: [{'team', 'thru', 'total', 'to_par', ...}] in team order.
    `cells(entry)`: the row's cells after the position and name (also for teams
    that haven't started, whose 'thru' is 0).
    """
    started = sorted((e for e in entries if e['thru']), key=lambda e: e['to_par'])
    waiting = [e for e in entries if not e['thru']]
    complete = hole_count > 0 and bool(entries) and all(e['thru'] == hole_count for e in entries)
    best = started[0]['to_par'] if started else None

    rows = [
        Row(name=e['team'].name, position=pos, cells=cells(e), highlight=e['to_par'] == best)
        for pos, e in zip(positions([e['to_par'] for e in started]), started)
    ]
    rows += [Row(name=e['team'].name, cells=cells(e)) for e in waiting]

    leaders = [e for e in started if e['to_par'] == best]
    names = [e['team'].name for e in leaders]
    head_to_head = len(entries) > 1 or not single_team_ok
    winners = names if complete and head_to_head else []
    if not started:
        summary = 'No scores yet.'
    elif not head_to_head:
        team = leaders[0]
        summary = (f'{team["team"].name} shot {team["total"]} {kind} ({to_par(best)}).' if complete
                   else f'{team["team"].name} {verb(team["team"].name, "is", "are")} at {to_par(best)} {kind} '
                        f'thru {team["thru"]}.')
    elif complete:
        if len(names) == 1:
            summary = f'{names[0]} {verb(names[0], "wins", "win")} with {leaders[0]["total"]} {kind} ({to_par(best)}).'
        else:
            summary = f'{join_names(names)} tie at {leaders[0]["total"]} {kind} ({to_par(best)}).'
    else:
        lead = 'leads' if len(names) == 1 and ' & ' not in names[0] else 'lead'
        summary = f'{join_names(names)} {lead} at {to_par(best)} {kind}.'

    return FormatResult(key=fmt.key, name=fmt.name, columns=columns, rows=rows, summary=summary,
                        complete=complete, winners=winners, name_column='Team')


@register
class BestBall(GameFormat):
    key = 'best_ball'
    name = 'Best ball'
    description = 'Teams of two each play their own ball; the better score on each hole counts. Lowest team total wins.'
    team_size = 2
    options = (
        scoring_option(),
        allowance_option(85, help='WHS suggests 85% for four-ball stroke play.'),
    )

    def compute(self, ctx):
        entries = []
        for team in ctx.teams:
            total = par = thru = 0
            for hole in ctx.holes:
                # A player who picks up leaves their box empty; the partner's score counts.
                scores = [s for pid in team.player_ids if (s := hole_score(ctx, pid, hole.number)) is not None]
                if scores:
                    total += min(scores)
                    par += hole.par
                    thru += 1
            entries.append({'team': team, 'thru': thru, 'total': total, 'to_par': total - par})

        hole_count = len(ctx.holes)

        def cells(e):
            if not e['thru']:
                return ['–', '–', '–']
            return [thru_text(e['thru'], hole_count), e['total'], to_par(e['to_par'])]

        return rank_teams(self, entries, hole_count, ctx.options['scoring'], ['Thru', 'Score', 'To par'], cells)


@register
class Scramble(GameFormat):
    key = 'scramble'
    name = 'Scramble'
    description = 'Everyone hits, the team plays its best shot, one score per team. Handicaps use WHS team allowances.'
    team_entry = True
    lineup = 'teams of 2–4'
    min_players = 2
    options = (scoring_option(),)

    def validate_setup(self, player_count, team_sizes, unassigned):
        errors = super().validate_setup(player_count, team_sizes, unassigned)
        if unassigned:
            errors.append('Scramble is a team game: put every player on a team.')
        if any(not 2 <= size <= 4 for size in team_sizes):
            errors.append('Scramble teams need 2 to 4 players each.')
        return errors

    def team_handicaps(self, ctx):
        if ctx.options['scoring'] == 'gross':
            return {}
        return {
            team.id: scramble_handicap([ctx.player(pid).course_handicap for pid in team.player_ids])
            for team in ctx.teams
        }

    def compute(self, ctx):
        by_net = ctx.options['scoring'] == 'net'
        team_hcps = self.team_handicaps(ctx)
        entries = []
        for team in ctx.teams:
            allocation = ctx.allocation(team_hcps.get(team.id, 0))
            scored = [hole for hole in ctx.holes if (team.id, hole.number) in ctx.team_scores]
            gross = sum(ctx.team_scores[(team.id, hole.number)] for hole in scored)
            net = gross - sum(allocation.get(hole.number, 0) for hole in scored)
            par = sum(hole.par for hole in scored)
            score = net if by_net else gross
            entries.append({'team': team, 'thru': len(scored), 'gross': gross, 'net': net,
                            'total': score, 'to_par': score - par, 'hcp': team_hcps.get(team.id)})

        hole_count = len(ctx.holes)
        if by_net:
            columns = ['Hcp', 'Thru', 'Gross', 'Net', 'To par']

            def cells(e):
                if not e['thru']:
                    return [hcp_text(e['hcp']), '–', '–', '–', '–']
                return [hcp_text(e['hcp']), thru_text(e['thru'], hole_count), e['gross'], e['net'],
                        to_par(e['to_par'])]
        else:
            columns = ['Thru', 'Gross', 'To par']

            def cells(e):
                if not e['thru']:
                    return ['–', '–', '–']
                return [thru_text(e['thru'], hole_count), e['gross'], to_par(e['to_par'])]

        return rank_teams(self, entries, hole_count, 'net' if by_net else 'gross', columns, cells,
                          single_team_ok=True)
