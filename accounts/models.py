"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# World Handicap System limits. A plus handicap (better than scratch) is stored
# as a negative number, so +2.3 is saved as -2.3.
MIN_HANDICAP_INDEX = Decimal('-10.0')
MAX_HANDICAP_INDEX = Decimal('54.0')


def format_handicap(value):
    """Show a handicap index the way golfers write it: 12.4, 0.0, +2.3."""
    if value is None:
        return '—'
    value = Decimal(value)
    if value < 0:
        return f'+{abs(value):.1f}'
    return f'{value:.1f}'


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile'
    )
    handicap_index = models.DecimalField(
        max_digits=3,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(MIN_HANDICAP_INDEX),
            MaxValueValidator(MAX_HANDICAP_INDEX),
        ],
        help_text='Your handicap index. Enter a plus handicap with a + sign, e.g. +2.3.',
    )
    favorite_courses = models.ManyToManyField(
        'courses.Course', blank=True, related_name='favorited_by'
    )
    # A personal token for the MCP server (see accounts/mcp_tokens.py). Only its
    # SHA-256 hash is kept; the token itself is shown once, when it's made.
    mcp_token_hash = models.CharField(max_length=64, blank=True, db_index=True, editable=False)
    mcp_token_created = models.DateTimeField(null=True, blank=True, editable=False)
    mcp_token_last_used = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['user__username']

    def __str__(self):
        return f'Profile for {self.user.username}'

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.username

    @property
    def handicap_display(self):
        return format_handicap(self.handicap_index)

    @property
    def has_mcp_token(self):
        return bool(self.mcp_token_hash)
