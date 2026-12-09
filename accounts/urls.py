"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    path(
        'login/',
        auth_views.LoginView.as_view(
            template_name='registration/login.html',
            authentication_form=LoginForm,
            redirect_authenticated_user=True,
        ),
        name='login',
    ),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('register/', views.register, name='register'),
    path('profile/', views.profile, name='profile'),
    path('profile/mcp-token/', views.mcp_token_create, name='mcp_token_create'),
    path('profile/mcp-token/revoke/', views.mcp_token_revoke, name='mcp_token_revoke'),
]
