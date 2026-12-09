"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.shortcuts import render


def home(request):
    return render(request, 'games/home.html')
