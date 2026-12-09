"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Personal tokens that let Claude, through the Golf Buddies MCP server, act as
one user. Each user has at most one. Only a SHA-256 hash is stored, so the
token is shown once when it's made and can't be read back from the database;
making a new one or revoking it stops the old one working straight away.
"""
import hashlib
import secrets

from django.utils import timezone

from .models import Profile

TOKEN_PREFIX = 'gb_'


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(user):
    """Make a new token for `user`, replacing any old one. Returns the token text."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    profile, _ = Profile.objects.get_or_create(user=user)
    profile.mcp_token_hash = _hash(token)
    profile.mcp_token_created = timezone.now()
    profile.mcp_token_last_used = None
    profile.save(update_fields=['mcp_token_hash', 'mcp_token_created', 'mcp_token_last_used', 'updated_at'])
    return token


def revoke_token(user):
    Profile.objects.filter(user=user).update(
        mcp_token_hash='', mcp_token_created=None, mcp_token_last_used=None
    )


def user_for_token(token, *, touch=True):
    """The active user a token belongs to, or None. Notes when it was last used."""
    token = str(token or '').strip()
    if not token.startswith(TOKEN_PREFIX) or len(token) < 20:
        return None
    profile = Profile.objects.select_related('user').filter(mcp_token_hash=_hash(token)).first()
    if profile is None or not profile.user.is_active:
        return None
    if touch:
        Profile.objects.filter(pk=profile.pk).update(mcp_token_last_used=timezone.now())
    return profile.user
