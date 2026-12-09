"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project
"""
from django import forms
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone

from accounts.fields import HandicapIndexField
from golfbuddies.forms import BootstrapFormMixin

from .formats import all_formats
from .models import Game
from .services import MAX_PLAYERS, TEAM_NAMES, FormatChoice, GameError, PlayerSpec, resolve_player_text


def option_field_name(fmt, option):
    return f'opt_{fmt.key}_{option.name}'


def _option_field(option):
    if option.kind == 'choice':
        return forms.ChoiceField(label=option.label, choices=option.choices, initial=option.default,
                                 required=False, help_text=option.help)
    if option.kind == 'int':
        return forms.IntegerField(label=option.label, initial=option.default, required=False,
                                  min_value=option.min_value, max_value=option.max_value,
                                  help_text=option.help)
    return forms.BooleanField(label=option.label, initial=option.default, required=False,
                              help_text=option.help)


class GameSetupForm(BootstrapFormMixin, forms.Form):
    name = forms.CharField(max_length=100, required=False, label='Game name (optional)',
                           widget=forms.TextInput(attrs={'placeholder': 'e.g. Saturday skins'}))
    tee = forms.ModelChoiceField(queryset=None, empty_label=None)
    holes = forms.ChoiceField(choices=Game.HOLES_CHOICES, initial=Game.ALL_HOLES)
    date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    formats = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple, initial=['stroke'],
                                        error_messages={'required': 'Pick at least one game format.'})
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, course, saved_options=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.course = course
        # Men's tees first ('male' sorts after 'female'), longest first within each.
        self.fields['tee'].queryset = course.tees.order_by('-gender', 'position')
        self.fields['tee'].label_from_instance = lambda tee: tee.label
        self.fields['date'].initial = timezone.localdate()
        self.formats_available = all_formats()
        self.fields['formats'].choices = [(fmt.key, fmt.name) for fmt in self.formats_available]

        saved_options = saved_options or {}
        for fmt in self.formats_available:
            for option in fmt.options:
                field = _option_field(option)
                if option.name in saved_options.get(fmt.key, {}):
                    field.initial = saved_options[fmt.key][option.name]
                self.fields[option_field_name(fmt, option)] = field
                if isinstance(field.widget, forms.CheckboxInput):
                    field.widget.attrs['class'] = 'form-check-input'
                elif isinstance(field.widget, forms.Select):
                    field.widget.attrs['class'] = 'form-select form-select-sm'
                else:
                    field.widget.attrs['class'] = 'form-control form-control-sm'

    def format_groups(self):
        """For the template: each format with whether it's ticked and its option fields."""
        if self.is_bound:
            ticked = set(self.data.getlist('formats'))
        else:
            ticked = set(self.initial.get('formats', self.fields['formats'].initial))
        return [
            {
                'format': fmt,
                'checked': fmt.key in ticked,
                'options': [self[option_field_name(fmt, option)] for option in fmt.options],
            }
            for fmt in self.formats_available
        ]

    def format_choices(self):
        chosen = self.cleaned_data['formats']
        result = []
        for fmt in self.formats_available:
            if fmt.key in chosen:
                options = {}
                for option in fmt.options:
                    value = self.cleaned_data.get(option_field_name(fmt, option))
                    if value is not None and value != '':
                        options[option.name] = value
                result.append(FormatChoice(fmt.key, options))
        return result


class PlayerForm(BootstrapFormMixin, forms.Form):
    player = forms.CharField(
        max_length=61, label='Player',
        widget=forms.TextInput(attrs={
            'list': 'player-suggestions', 'autocomplete': 'off',
            'placeholder': '@username or guest name',
        }),
    )
    handicap_index = HandicapIndexField(label='Index')
    team = forms.ChoiceField(
        choices=[('', 'No team')] + [(name, f'Team {name}') for name in TEAM_NAMES], required=False,
    )
    player_id = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['handicap_index'].widget.attrs['placeholder'] = 'auto'

    def clean(self):
        cleaned = super().clean()
        text = cleaned.get('player')
        if text:
            try:
                cleaned['user'], cleaned['guest_name'] = resolve_player_text(text)
            except GameError as exc:
                self.add_error('player', exc.errors[0])
        return cleaned

    def to_spec(self):
        data = self.cleaned_data
        return PlayerSpec(
            user=data.get('user'),
            guest_name=data.get('guest_name', ''),
            handicap_index=data.get('handicap_index'),
            team=data.get('team') or '',
            existing_id=data.get('player_id'),
        )


class BasePlayerFormSet(BaseFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        if 'DELETE' in form.fields:
            form.fields['DELETE'].widget.attrs['class'] = 'form-check-input mt-2'

    def specs(self):
        return [
            form.to_spec()
            for form in self.forms
            if form.cleaned_data and form.cleaned_data.get('player')
            and not (self.can_delete and self._should_delete_form(form))
        ]


PlayerFormSet = formset_factory(
    PlayerForm, formset=BasePlayerFormSet, extra=2, can_delete=True,
    max_num=MAX_PLAYERS, validate_max=True, absolute_max=MAX_PLAYERS,
)
