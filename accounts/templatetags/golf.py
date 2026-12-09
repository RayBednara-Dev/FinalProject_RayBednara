"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Template filters for golf values, and a tag that highlights the current page
in the nav bar. Use with {% load golf %}.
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


@register.simple_tag(takes_context=True)
def nav_active(context, *url_names):
    """'active' when the current page's URL name is one of these, for highlighting nav links:
    {% nav_active 'stats' as on %}<a class="nav-link {{ on }}" ...>."""
    match = getattr(context.get('request'), 'resolver_match', None)
    return 'active' if match is not None and match.url_name in url_names else ''
