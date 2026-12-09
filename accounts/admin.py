"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from .models import Profile


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    fields = ['handicap_index', 'favorite_courses']
    filter_horizontal = ['favorite_courses']


class UserAdmin(BaseUserAdmin):
    inlines = [ProfileInline]
    list_display = ['username', 'email', 'first_name', 'last_name', 'handicap', 'is_staff']

    @admin.display(description='Handicap')
    def handicap(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.handicap_display if profile else '—'


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'display_name', 'handicap_display', 'updated_at']
    search_fields = ['user__username', 'user__first_name', 'user__last_name']
