"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

A form field for handicap indexes that understands golf notation, where a
plus handicap is written "+2.3" and is stored as -2.3.
"""
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .models import MAX_HANDICAP_INDEX, MIN_HANDICAP_INDEX, format_handicap


class HandicapIndexField(forms.DecimalField):
    widget = forms.TextInput
    default_error_messages = {
        'range': 'A handicap index must be between +10.0 and 54.0.',
        'minus': 'Write a plus handicap with a + sign, e.g. +2.3.',
    }

    def __init__(self, **kwargs):
        kwargs.setdefault('max_digits', 3)
        kwargs.setdefault('decimal_places', 1)
        kwargs.setdefault('required', False)
        kwargs.setdefault('help_text', 'e.g. 12.4. Enter a plus handicap with a + sign, e.g. +2.3.')
        super().__init__(**kwargs)

    def to_python(self, value):
        plus = False
        if isinstance(value, str):
            value = value.strip()
            if value.startswith('-'):
                raise ValidationError(self.error_messages['minus'], code='minus')
            if value.startswith('+'):
                plus = True
                value = value[1:].strip()
        result = super().to_python(value)
        if result is not None and plus:
            result = -result
        return result

    def validate(self, value):
        super().validate(value)
        if value is not None and not (MIN_HANDICAP_INDEX <= value <= MAX_HANDICAP_INDEX):
            raise ValidationError(self.error_messages['range'], code='range')

    def prepare_value(self, value):
        # Raw text typed by the user is shown back exactly as typed; stored
        # numbers are shown in golf notation (+2.3 for a plus handicap).
        if isinstance(value, (Decimal, int, float)):
            return format_handicap(value)
        return value

    def widget_attrs(self, widget):
        attrs = super().widget_attrs(widget)
        attrs.update({'inputmode': 'decimal', 'autocomplete': 'off', 'placeholder': 'e.g. 12.4'})
        return attrs
