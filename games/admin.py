"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.contrib import admin

from .models import Game, GameFormat, GamePlayer, HoleDecision, HoleScore, Team


class GamePlayerInline(admin.TabularInline):
    model = GamePlayer
    extra = 0
    fields = ['order', 'user', 'guest_name', 'handicap_index', 'course_handicap', 'team']
    autocomplete_fields = ['user']


class TeamInline(admin.TabularInline):
    model = Team
    extra = 0


class GameFormatInline(admin.TabularInline):
    model = GameFormat
    extra = 0
    fields = ['order', 'format_key', 'options']


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    list_display = ['display_name', 'course', 'date', 'status', 'created_by', 'player_count']
    list_filter = ['status', 'date']
    search_fields = ['name', 'course__club_name', 'course__course_name',
                     'players__guest_name', 'players__user__username']
    date_hierarchy = 'date'
    inlines = [GamePlayerInline, TeamInline, GameFormatInline]
    raw_id_fields = ['course', 'tee']

    @admin.display(description='Players')
    def player_count(self, obj):
        return obj.players.count()


@admin.register(HoleScore)
class HoleScoreAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'hole_number', 'strokes', 'updated_at']
    list_filter = ['hole_number']
    raw_id_fields = ['player', 'team']


@admin.register(HoleDecision)
class HoleDecisionAdmin(admin.ModelAdmin):
    list_display = ['game', 'format_key', 'hole_number', 'data']
    list_filter = ['format_key']
    raw_id_fields = ['game']
