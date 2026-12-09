"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

from golfbuddies.forms import BootstrapFormMixin

from .fields import HandicapIndexField
from .models import Profile


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    pass


class RegisterForm(BootstrapFormMixin, UserCreationForm):
    handicap_index = HandicapIndexField(label='Handicap index (optional)')

    field_order = [
        'username', 'first_name', 'last_name', 'email', 'handicap_index', 'password1', 'password2',
    ]

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email']
        labels = {
            'first_name': 'First name (optional)',
            'last_name': 'Last name (optional)',
            'email': 'Email (optional)',
        }
        help_texts = {
            'username': 'Friends tag you in games by this name. Letters, digits and @/./+/-/_ only.',
        }

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.handicap_index = self.cleaned_data.get('handicap_index')
            profile.save()
        return user


class UserUpdateForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']


class ProfileForm(BootstrapFormMixin, forms.ModelForm):
    handicap_index = HandicapIndexField(label='Handicap index')

    class Meta:
        model = Profile
        fields = ['handicap_index']
