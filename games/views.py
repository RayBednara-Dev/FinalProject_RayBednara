"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.shortcuts import render

from accounts.views import get_profile


def home(request):
    context = {}
    if request.user.is_authenticated:
        context['profile'] = get_profile(request.user)
    return render(request, 'games/home.html', context)
