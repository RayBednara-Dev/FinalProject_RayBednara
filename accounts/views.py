"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
import json
import sys

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import ProfileForm, RegisterForm, UserUpdateForm
from .mcp_tokens import issue_token, revoke_token
from .models import Profile

MCP_SERVER_NAME = 'golf-buddies'


def get_profile(user):
    """Return the user's Profile, creating it if it is somehow missing."""
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile


def register(request):
    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f'Welcome to Golf Buddies, {user.username}!')
            return redirect('home')
    else:
        form = RegisterForm()
    return render(request, 'registration/register.html', {'form': form})


@login_required
def profile(request):
    profile_obj = get_profile(request.user)

    if request.method == 'POST':
        user_form = UserUpdateForm(request.POST, instance=request.user)
        profile_form = ProfileForm(request.POST, instance=profile_obj)
        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user_form.save()
                profile_form.save()
            messages.success(request, 'Profile updated.')
            return redirect('profile')
    else:
        user_form = UserUpdateForm(instance=request.user)
        profile_form = ProfileForm(instance=profile_obj)
    return _render_profile(request, profile_obj, user_form, profile_form)


def _render_profile(request, profile_obj, user_form, profile_form, **extra):
    return render(request, 'accounts/profile.html', {
        'profile': profile_obj,
        'user_form': user_form,
        'profile_form': profile_form,
        'mcp_server_name': MCP_SERVER_NAME,
        **extra,
    })


def mcp_setup(token):
    """How to connect Claude to this copy of Golf Buddies with `token`.

    The server runs on this machine with the same Python and database as the
    web app, so the paths come from the running process.
    """
    python = sys.executable
    manage = str(settings.BASE_DIR / 'manage.py')
    return {
        'command': (f'claude mcp add {MCP_SERVER_NAME} --scope user -e GOLF_MCP_TOKEN={token} '
                    f'-- "{python}" "{manage}" run_mcp'),
        'json': json.dumps({'mcpServers': {MCP_SERVER_NAME: {
            'command': python,
            'args': [manage, 'run_mcp'],
            'env': {'GOLF_MCP_TOKEN': token},
        }}}, indent=2),
    }


@login_required
@require_POST
def mcp_token_create(request):
    """Make (or replace) the token and show it once. It isn't stored anywhere it could be shown again."""
    token = issue_token(request.user)
    profile_obj = get_profile(request.user)
    response = _render_profile(
        request, profile_obj,
        UserUpdateForm(instance=request.user), ProfileForm(instance=profile_obj),
        new_token=token, mcp=mcp_setup(token),
    )
    response['Cache-Control'] = 'no-store'
    return response


@login_required
@require_POST
def mcp_token_revoke(request):
    revoke_token(request.user)
    messages.success(request, 'Claude access is off. The old token no longer works.')
    return redirect(f"{reverse('profile')}#claude-access")
