"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django.contrib import admin

from .models import ApiUsage, Course, Hole, SearchCache, TeeBox


class TeeBoxInline(admin.TabularInline):
    model = TeeBox
    extra = 0
    fields = ['gender', 'tee_name', 'course_rating', 'slope_rating', 'par_total',
              'total_yards', 'number_of_holes']
    show_change_link = True


class HoleInline(admin.TabularInline):
    model = Hole
    extra = 0
    fields = ['number', 'par', 'yardage', 'handicap']


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ['display_name', 'city', 'state', 'country', 'api_id', 'fetched_at']
    list_filter = ['country', 'state']
    search_fields = ['club_name', 'course_name', 'city', 'api_id']
    inlines = [TeeBoxInline]


@admin.register(TeeBox)
class TeeBoxAdmin(admin.ModelAdmin):
    list_display = ['course', 'tee_name', 'gender', 'course_rating', 'slope_rating',
                    'par_total', 'total_yards']
    list_filter = ['gender']
    search_fields = ['course__club_name', 'course__course_name', 'tee_name']
    inlines = [HoleInline]


@admin.register(SearchCache)
class SearchCacheAdmin(admin.ModelAdmin):
    list_display = ['query', 'result_count', 'fetched_at']
    search_fields = ['query']
    readonly_fields = ['query', 'results', 'fetched_at']

    @admin.display(description='Results')
    def result_count(self, obj):
        return len(obj.results)


@admin.register(ApiUsage)
class ApiUsageAdmin(admin.ModelAdmin):
    list_display = ['date', 'count']
    readonly_fields = ['date', 'count']
