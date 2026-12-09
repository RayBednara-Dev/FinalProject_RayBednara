"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

A Game is one round played together: a course, a tee, a date and a set of
players. Players are either tagged registered users or guest placeholders.
Scores are kept hole by hole, and any number of formats (stroke play, skins,
Wolf...) are worked out from the same scores.
"""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

from accounts.models import MAX_HANDICAP_INDEX, MIN_HANDICAP_INDEX, format_handicap

MAX_STROKES = 20


class GameQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Games the user created or was tagged in."""
        if not user.is_authenticated:
            return self.none()
        return self.filter(Q(created_by=user) | Q(players__user=user)).distinct()


class Game(models.Model):
    SETUP = 'setup'
    IN_PROGRESS = 'in_progress'
    FINISHED = 'finished'
    STATUS_CHOICES = [(SETUP, 'Not started'), (IN_PROGRESS, 'In progress'), (FINISHED, 'Finished')]

    ALL_HOLES = 'all'
    FRONT_NINE = 'front'
    BACK_NINE = 'back'
    HOLES_CHOICES = [(ALL_HOLES, 'All holes'), (FRONT_NINE, 'Front 9'), (BACK_NINE, 'Back 9')]

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='created_games'
    )
    name = models.CharField(max_length=100, blank=True)
    course = models.ForeignKey('courses.Course', on_delete=models.PROTECT, related_name='games')
    tee = models.ForeignKey('courses.TeeBox', on_delete=models.PROTECT, related_name='games')
    date = models.DateField()
    holes = models.CharField(max_length=5, choices=HOLES_CHOICES, default=ALL_HOLES)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=SETUP)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    objects = GameQuerySet.as_manager()

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return self.display_name

    def get_absolute_url(self):
        return reverse('game_detail', args=[self.pk])

    @property
    def display_name(self):
        return self.name or f'{self.course.display_name} · {self.date:%b} {self.date.day}'

    @property
    def is_finished(self):
        return self.status == self.FINISHED

    @property
    def holes_label(self):
        if self.holes == self.ALL_HOLES:
            return f'{self.tee.number_of_holes} holes'
        return self.get_holes_display()

    def played_holes(self):
        """The tee's Hole rows for the holes this game is playing, in order."""
        holes = self.tee.holes.all()
        if self.holes == self.FRONT_NINE:
            holes = holes.filter(number__lte=9)
        elif self.holes == self.BACK_NINE:
            holes = holes.filter(number__gte=10, number__lte=18)
        return list(holes.order_by('number'))

    # --- Permissions --------------------------------------------------------

    def is_participant(self, user):
        return user.is_authenticated and self.players.filter(user=user).exists()

    def can_view(self, user):
        return user.is_authenticated and (self.created_by_id == user.pk or self.is_participant(user))

    def can_score(self, user):
        """The creator and every tagged player can keep the card."""
        return not self.is_finished and self.can_view(user)

    def can_manage(self, user):
        """Only the creator edits setup, finishes, reopens or deletes the game."""
        return user.is_authenticated and self.created_by_id == user.pk


class Team(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='teams')
    name = models.CharField(max_length=20)  # 'A', 'B', ...

    class Meta:
        ordering = ['game', 'name']
        constraints = [
            models.UniqueConstraint(fields=['game', 'name'], name='unique_team_name_per_game'),
        ]

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        """'Ray & Mike', falling back to 'Team A' while it has no players."""
        names = [p.short_name for p in self.players.all()]
        return ' & '.join(names) if names else f'Team {self.name}'


class GamePlayer(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='players')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='game_entries',
    )
    guest_name = models.CharField(max_length=60, blank=True)
    handicap_index = models.DecimalField(
        max_digits=3, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(MIN_HANDICAP_INDEX), MaxValueValidator(MAX_HANDICAP_INDEX)],
        help_text='Copied from the profile when the game is created; a plus handicap is negative.',
    )
    course_handicap = models.SmallIntegerField(
        null=True, blank=True, help_text='Strokes for this tee and these holes (100% allowance).'
    )
    team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name='players')
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['game', 'order', 'pk']
        constraints = [
            models.CheckConstraint(
                condition=Q(user__isnull=False) | ~Q(guest_name=''),
                name='player_is_user_or_guest',
            ),
            models.UniqueConstraint(
                fields=['game', 'user'], condition=Q(user__isnull=False),
                name='unique_user_per_game',
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_guest(self):
        return self.user_id is None

    @property
    def name(self):
        if self.user_id:
            return self.user.get_full_name() or self.user.username
        return self.guest_name

    @property
    def short_name(self):
        if self.user_id:
            return self.user.first_name or self.user.username
        return self.guest_name.split()[0] if self.guest_name.split() else self.guest_name

    @property
    def handicap_display(self):
        return format_handicap(self.handicap_index)


class HoleScore(models.Model):
    """Strokes on one hole, for a player (or a team, in scramble-style games)."""

    player = models.ForeignKey(
        GamePlayer, on_delete=models.CASCADE, null=True, blank=True, related_name='scores'
    )
    team = models.ForeignKey(Team, on_delete=models.CASCADE, null=True, blank=True, related_name='scores')
    hole_number = models.PositiveSmallIntegerField()
    strokes = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(MAX_STROKES)]
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['hole_number']
        constraints = [
            models.CheckConstraint(
                condition=(Q(player__isnull=False) & Q(team__isnull=True))
                | (Q(player__isnull=True) & Q(team__isnull=False)),
                name='score_belongs_to_player_or_team',
            ),
            models.UniqueConstraint(
                fields=['player', 'hole_number'], condition=Q(player__isnull=False),
                name='unique_player_hole_score',
            ),
            models.UniqueConstraint(
                fields=['team', 'hole_number'], condition=Q(team__isnull=False),
                name='unique_team_hole_score',
            ),
        ]

    def __str__(self):
        owner = self.player or self.team
        return f'{owner} – hole {self.hole_number}: {self.strokes}'


class GameFormat(models.Model):
    """One format being played in a game, with its options (net/gross, points...)."""

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='formats')
    format_key = models.CharField(max_length=30)
    options = models.JSONField(default=dict, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['game', 'order', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['game', 'format_key'], name='unique_format_per_game'),
        ]

    def __str__(self):
        return f'{self.game} – {self.format_key}'


class HoleDecision(models.Model):
    """A per-hole choice a format needs, e.g. who the Wolf picked as a partner."""

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='decisions')
    format_key = models.CharField(max_length=30)
    hole_number = models.PositiveSmallIntegerField()
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['game', 'format_key', 'hole_number']
        constraints = [
            models.UniqueConstraint(
                fields=['game', 'format_key', 'hole_number'], name='unique_decision_per_hole'
            ),
        ]

    def __str__(self):
        return f'{self.game} – {self.format_key} hole {self.hole_number}'
