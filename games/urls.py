"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('games/', views.game_list, name='game_list'),
    path('games/guests/', views.guest_list, name='guest_list'),
    path('stats/', views.stats, name='stats'),
    path('games/new/', views.game_new_course, name='game_new_course'),
    path('games/new/<int:course_pk>/', views.game_new, name='game_new'),
    path('games/<int:pk>/', views.game_detail, name='game_detail'),
    path('games/<int:pk>/leaderboard/', views.game_leaderboard, name='game_leaderboard'),
    path('games/<int:pk>/edit/', views.game_edit, name='game_edit'),
    path('games/<int:pk>/hole/<int:number>/', views.hole_entry, name='hole_entry'),
    path('games/<int:pk>/scorecard/', views.scorecard_edit, name='scorecard_edit'),
    path('games/<int:pk>/finish/', views.game_finish, name='game_finish'),
    path('games/<int:pk>/reopen/', views.game_reopen, name='game_reopen'),
    path('games/<int:pk>/delete/', views.game_delete, name='game_delete'),
]
