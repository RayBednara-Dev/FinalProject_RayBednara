"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.urls import path

from . import views

urlpatterns = [
    path('', views.course_list, name='course_list'),
    path('search/', views.course_search, name='course_search'),
    path('import/', views.course_import, name='course_import'),
    path('pick/', views.pick_course, name='pick_course'),
    path('<int:pk>/', views.course_detail, name='course_detail'),
    path('<int:pk>/refresh/', views.course_refresh, name='course_refresh'),
    path('<int:pk>/favorite/', views.favorite_toggle, name='favorite_toggle'),
]
