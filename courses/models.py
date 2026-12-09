"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Local copies of GolfCourseAPI data. Courses are imported once and then read
from the database, which keeps us well inside the API's daily request limit
(the API terms allow caching for use inside our own app).
"""
from django.db import models
from django.urls import reverse


class Course(models.Model):
    api_id = models.CharField(
        max_length=16, unique=True, help_text='GolfCourseAPI course id (8 characters).'
    )
    club_name = models.CharField(max_length=200)
    course_name = models.CharField(max_length=200, blank=True)
    address = models.CharField(max_length=300, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    scorecard_url = models.URLField(max_length=500, blank=True)
    fetched_at = models.DateTimeField(help_text='When this course was last downloaded from the API.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['club_name', 'course_name']

    def __str__(self):
        return self.display_name

    def get_absolute_url(self):
        return reverse('course_detail', args=[self.pk])

    @property
    def display_name(self):
        """'Club – Course', or just the club when the names are the same."""
        if self.course_name and self.course_name.lower() != self.club_name.lower():
            return f'{self.club_name} – {self.course_name}'
        return self.club_name

    @property
    def location_display(self):
        return ', '.join(part for part in [self.city, self.state, self.country] if part)


class TeeBox(models.Model):
    MALE = 'male'
    FEMALE = 'female'
    GENDER_CHOICES = [(MALE, "Men's"), (FEMALE, "Women's")]

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='tees')
    gender = models.CharField(max_length=6, choices=GENDER_CHOICES)
    position = models.PositiveSmallIntegerField(help_text='Order the API listed this tee in.')
    tee_name = models.CharField(max_length=100)
    course_rating = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    slope_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    bogey_rating = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    par_total = models.PositiveSmallIntegerField(null=True, blank=True)
    total_yards = models.PositiveIntegerField(null=True, blank=True)
    total_meters = models.PositiveIntegerField(null=True, blank=True)
    number_of_holes = models.PositiveSmallIntegerField(default=18)
    front_course_rating = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    front_slope_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    back_course_rating = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    back_slope_rating = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['course', 'gender', 'position']
        constraints = [
            models.UniqueConstraint(
                fields=['course', 'gender', 'position'], name='unique_tee_position'
            ),
        ]

    def __str__(self):
        return f'{self.course} – {self.tee_name} ({self.get_gender_display()})'

    @property
    def label(self):
        """Short label for menus, e.g. 'Blue (Men's) · 6,348 yds · 75.7/132'."""
        parts = [f'{self.tee_name} ({self.get_gender_display()})']
        if self.total_yards:
            parts.append(f'{self.total_yards:,} yds')
        if self.course_rating and self.slope_rating:
            parts.append(f'{self.course_rating}/{self.slope_rating}')
        return ' · '.join(parts)

    def nines(self):
        """Holes split for a scorecard: Out (1-9) and In (10-18), with par and yardage sums."""
        holes = list(self.holes.all())
        groups = [('Out', holes[:9]), ('In', holes[9:])] if len(holes) > 9 else [('Total', holes)]
        return [
            {
                'label': label,
                'holes': group,
                'par': sum(hole.par for hole in group),
                'yards': sum(hole.yardage or 0 for hole in group),
            }
            for label, group in groups
            if group
        ]


class Hole(models.Model):
    tee = models.ForeignKey(TeeBox, on_delete=models.CASCADE, related_name='holes')
    number = models.PositiveSmallIntegerField()
    par = models.PositiveSmallIntegerField()
    yardage = models.PositiveIntegerField(null=True, blank=True)
    handicap = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text='Stroke index: 1 is the hardest hole.'
    )

    class Meta:
        ordering = ['tee', 'number']
        constraints = [
            models.UniqueConstraint(fields=['tee', 'number'], name='unique_hole_number'),
        ]

    def __str__(self):
        return f'Hole {self.number} (par {self.par})'


class SearchCache(models.Model):
    """One saved GolfCourseAPI search, so repeating it costs no API request."""

    query = models.CharField(max_length=200, unique=True)
    results = models.JSONField(default=list)
    fetched_at = models.DateTimeField()

    class Meta:
        ordering = ['-fetched_at']
        verbose_name_plural = 'search cache'

    def __str__(self):
        return f'"{self.query}" ({len(self.results)} results)'


class ApiUsage(models.Model):
    """How many GolfCourseAPI requests the app has made on a given day."""

    date = models.DateField(unique=True)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-date']
        verbose_name_plural = 'API usage'

    def __str__(self):
        return f'{self.date}: {self.count} requests'
