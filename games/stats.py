"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

A golfer's statistics, worked out from the finished games they played as a
registered user (or were linked to after playing as a guest).

A round counts when the player has a score on every hole the game played, 9
or 18. Scramble games keep one score per team, so they have no personal
scores to count. Everything is gross: handicaps change over time and net
scores depend on the format, so gross is the fair way to compare rounds.
"""
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from . import services
from .formats import all_formats
from .formats.base import to_par
from .models import Game, GamePlayer

TREND_ROUNDS = 5      # compare the last 5 rounds with the 5 before
RECENT_ROUNDS = 10

SCORE_TYPES = (
    ('eagle', 'Eagle or better'),
    ('birdie', 'Birdie'),
    ('par', 'Par'),
    ('bogey', 'Bogey'),
    ('double', 'Double bogey or worse'),
)


def signed(value, places=1):
    """An average to par in golf notation: +6.2, −1.5, E."""
    value = round(value, places)
    if value == 0:
        return 'E'
    text = f'{abs(value):.{places}f}'
    return f'+{text}' if value > 0 else f'−{text}'


def score_type(strokes, par):
    diff = strokes - par
    if diff <= -2:
        return 'eagle'
    return {-1: 'birdie', 0: 'par', 1: 'bogey'}.get(diff, 'double')


@dataclass(frozen=True)
class Round:
    game_id: int
    date: date
    course: str
    tee: str
    holes: int
    gross: int
    par: int

    @property
    def to_par(self):
        return self.gross - self.par

    @property
    def to_par_text(self):
        return to_par(self.to_par)

    @property
    def per_18(self):
        """Strokes over par scaled to 18 holes, so 9- and 18-hole rounds can be compared."""
        return self.to_par * 18 / self.holes


@dataclass
class RoundGroup:
    """All the 18-hole (or all the 9-hole) rounds."""
    holes: int
    rounds: list

    @property
    def label(self):
        return f'{self.holes}-hole rounds'

    @property
    def count(self):
        return len(self.rounds)

    @property
    def average(self):
        return sum(r.gross for r in self.rounds) / self.count

    @property
    def average_to_par(self):
        return signed(sum(r.to_par for r in self.rounds) / self.count)

    @property
    def best(self):
        """Lowest gross; on a tie, the most recent (rounds are newest first)."""
        return min(self.rounds, key=lambda r: r.gross)


@dataclass(frozen=True)
class Trend:
    rounds: int          # how many rounds in each half
    recent: float        # average strokes over par per 18 holes, last `rounds` rounds
    before: float        # the same for the `rounds` rounds before those

    @property
    def change(self):
        """Positive when the recent rounds are better (fewer strokes)."""
        return self.before - self.recent

    @property
    def summary(self):
        lead = (f'Your last {self.rounds} rounds average {signed(self.recent)} per 18 holes, '
                if self.rounds > 1 else f'Your last round was {signed(self.recent)} per 18 holes, ')
        size = abs(round(self.change, 1))
        if size < 0.5:
            return lead + f'about the same as the {self.rounds} before.'
        word = 'better' if self.change > 0 else 'worse'
        return lead + f'{size:.1f} strokes {word} than the {self.rounds} before.'


@dataclass
class Stats:
    rounds: list                     # every counted round, newest first
    games_finished: int              # finished games played, counted or not
    scoring: list = field(default_factory=list)       # [(key, label, count, percent)]
    par_averages: list = field(default_factory=list)  # [(par, average strokes, holes)]
    wins: list = field(default_factory=list)          # [(format name, games won)]

    @property
    def holes_played(self):
        return sum(r.holes for r in self.rounds)

    @property
    def groups(self):
        groups = []
        for holes in (18, 9):
            rounds = [r for r in self.rounds if r.holes == holes]
            if rounds:
                groups.append(RoundGroup(holes, rounds))
        return groups

    @property
    def recent(self):
        return self.rounds[:RECENT_ROUNDS]

    @property
    def trend(self):
        size = min(TREND_ROUNDS, len(self.rounds) // 2)
        if size < 2:
            return None
        recent, before = self.rounds[:size], self.rounds[size:size * 2]
        return Trend(size, sum(r.per_18 for r in recent) / size, sum(r.per_18 for r in before) / size)

    @property
    def total_wins(self):
        return sum(count for _, count in self.wins)


def _played_holes(game):
    """The game's holes from the prefetched tee holes (Game.played_holes() would query again)."""
    holes = sorted(game.tee.holes.all(), key=lambda hole: hole.number)
    if game.holes == Game.FRONT_NINE:
        return [h for h in holes if h.number <= 9]
    if game.holes == Game.BACK_NINE:
        return [h for h in holes if 10 <= h.number <= 18]
    return holes


def _won(entry, result):
    names = {entry.name}
    if entry.team_id:
        names.add(entry.team.display_name)
    return bool(names & set(result.winners))


def player_stats(user):
    entries = list(
        GamePlayer.objects.filter(user=user, game__status=Game.FINISHED)
        .select_related('user', 'team', 'game__course', 'game__tee')
        .prefetch_related('scores', 'game__tee__holes')
        .order_by('-game__date', '-game__finished_at', '-game__pk')
    )
    rounds, types, by_par, wins = [], Counter(), {}, Counter()
    for entry in entries:
        game = entry.game
        holes = _played_holes(game)
        scores = {score.hole_number: score.strokes for score in entry.scores.all()}
        if holes and all(hole.number in scores for hole in holes):
            rounds.append(Round(
                game_id=game.pk, date=game.date, course=game.course.display_name, tee=game.tee.tee_name,
                holes=len(holes), gross=sum(scores[h.number] for h in holes), par=sum(h.par for h in holes),
            ))
            for hole in holes:
                types[score_type(scores[hole.number], hole.par)] += 1
                by_par.setdefault(hole.par, []).append(scores[hole.number])
        for result in services.game_results(game):
            if _won(entry, result):
                wins[result.name] += 1

    holes_scored = sum(types.values())
    stats = Stats(rounds=rounds, games_finished=len(entries))
    stats.scoring = [
        (key, label, types[key], 100 * types[key] / holes_scored if holes_scored else 0)
        for key, label in SCORE_TYPES
    ]
    stats.par_averages = [
        (par, sum(strokes) / len(strokes), len(strokes)) for par, strokes in sorted(by_par.items()) if par
    ]
    format_order = {fmt.name: index for index, fmt in enumerate(all_formats())}
    stats.wins = sorted(wins.items(), key=lambda item: (-item[1], format_order.get(item[0], 99)))
    return stats


def stats_dict(stats):
    """The same numbers as plain data, for the MCP server."""
    trend = stats.trend
    return {
        'finished_games': stats.games_finished,
        'rounds_counted': len(stats.rounds),
        'holes_played': stats.holes_played,
        'by_round_length': [
            {
                'holes': group.holes,
                'rounds': group.count,
                'average_gross': round(group.average, 1),
                'average_to_par': group.average_to_par,
                'best': {'gross': group.best.gross, 'to_par': group.best.to_par_text, 'course': group.best.course,
                         'date': group.best.date.isoformat(), 'game_id': group.best.game_id},
            }
            for group in stats.groups
        ],
        'scoring': {label: {'holes': count, 'percent': round(percent, 1)}
                    for _, label, count, percent in stats.scoring if count},
        'average_by_par': {f'par {par}': round(average, 2) for par, average, _ in stats.par_averages},
        'trend': trend.summary if trend else None,
        'wins_by_format': dict(stats.wins),
        'recent_rounds': [
            {'date': r.date.isoformat(), 'course': r.course, 'holes': r.holes, 'gross': r.gross,
             'to_par': r.to_par_text, 'game_id': r.game_id}
            for r in stats.recent
        ],
        'note': 'Gross scores from finished games with a score on every hole. Scramble games don\'t count.',
    }
