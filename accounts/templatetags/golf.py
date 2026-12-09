"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Template filters for golf values. Use with {% load golf %}.
"""
from django import template

from accounts.models import format_handicap

register = template.Library()


@register.filter
def handicap(value):
    """{{ profile.handicap_index|handicap }} -> '12.4', '+2.3' or '—'."""
    return format_handicap(value)


@register.filter
def course_hcp(value):
    """A whole-number course handicap in golf notation: 15, 0, +2 (or '–' if unknown)."""
    if value is None or value == '':
        return '–'
    value = int(value)
    return f'+{abs(value)}' if value < 0 else str(value)
