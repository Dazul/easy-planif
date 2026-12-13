from django.forms import ModelForm, DateInput
from django import forms
from django.utils.translation import gettext_lazy as _
from tasks.models import Tasks
from .models import Event, BookingType, Booking


class TaskAssignmentForm(forms.Form):
  task_id = forms.ModelChoiceField(queryset=Tasks.objects.all())
  start_time = forms.TimeField(
    widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"})
  )
  end_time = forms.TimeField(
    widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"})
  )

  def clean(self):
    cleaned_data = super().clean()
    start_time = cleaned_data.get("start_time")
    end_time = cleaned_data.get("end_time")
    if start_time and end_time and end_time <= start_time:
      self.add_error("end_time", _("The end time must be after the start time."))
    return cleaned_data


class PlanningEventEditForm(forms.ModelForm):
  class Meta:
    model = Event
    fields = ["tasks", "start_time", "end_time"]
    widgets = {
      "start_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
      "end_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
    }

  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    self.fields["tasks"].label = _("Task")
    self.fields["tasks"].empty_label = _("Choose a task")
    self.fields["tasks"].required = True
    self.fields["start_time"].label = _("Start time")
    self.fields["end_time"].label = _("End time")
    self.fields["start_time"].required = True
    self.fields["end_time"].required = True

  def clean(self):
    cleaned_data = super().clean()
    task = cleaned_data.get("tasks")
    if task and self.instance.is_available:
      self.instance.assignment_was_if_needed = self.instance.is_if_needed
    if task:
      self.instance.is_available = False
      self.instance.is_if_needed = False

    return cleaned_data


class EventForm(ModelForm):
  class Meta:
    model = Event
    widgets = {
      'date': DateInput(format='%d-%m-%Y'),
    }
    fields = ['is_available', 'is_if_needed', 'date']

  def __init__(self, *args, **kwargs):
    super(EventForm, self).__init__(*args, **kwargs)
    self.fields['date'].input_formats = ('%d-%m-%Y',)
class AddBookingTypeForm(ModelForm):
    class Meta:
        model = BookingType
        fields = '__all__'
        labels = {
            "booking_type": _("Booking type"),
            "color": _("Color"),
        }
        widgets = {
            'color': forms.TextInput(attrs={'type': 'color'}),
        }

class AddBookingForm(ModelForm):
    class Meta:
        model = Booking
        labels = {
            "booking_name": _("Booking name"),
            "booking_type": _("Booking type"),
            "date": _("Date"),
            "date_report": _("Report date"),
            "come_all_weather": _("All-weather arrival"),
            "hour_start": _("Start time"),
            "hour_end": _("End time"),
            "group_leader_name": _("Group leader name"),
            "group_leader_address": _("Group leader address"),
            "group_leader_email": _("Group leader email"),
            "group_leader_phone": _("Group leader phone"),
            "nbr_adult": _("Number of adults"),
            "nbr_child": _("Number of children"),
            "nbr_wheelchair": _("Number of wheelchair users"),
            "price_adult": _("Adult price"),
            "price_child": _("Child price"),
            "meal_included": _("Meal included"),
            "meal_price_adult": _("Meal price per adult"),
            "meal_price_child": _("Meal price per child"),
            "price_total": _("Total price"),
            "comments": _("Comments"),
            "meal_comments": _("Meal comments"),
            "is_confirmed": _("Confirmed"),
            "is_cancelled": _("Cancelled"),
        }
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'date_report': forms.DateInput(attrs={'type': 'date'}),
            'hour_start': forms.TimeInput(attrs={'type':'time','step':60}),
            'hour_end': forms.TimeInput(attrs={'type':'time','step':60}),
            # hooks for the client-side price autocomputation
            'nbr_adult': forms.NumberInput(attrs={'data-price-part': 'adult'}),
            'nbr_child': forms.NumberInput(attrs={'data-price-part': 'child'}),
            'price_adult': forms.NumberInput(attrs={'data-price-part': 'price_adult'}),
            'price_child': forms.NumberInput(attrs={'data-price-part': 'price_child'}),
            'meal_included': forms.CheckboxInput(attrs={'data-price-part': 'meal_included'}),
            'meal_price_adult': forms.NumberInput(attrs={'data-price-part': 'meal_price_adult'}),
            'meal_price_child': forms.NumberInput(attrs={'data-price-part': 'meal_price_child'}),
            'price_total': forms.NumberInput(attrs={
                'data-price-total': 'true',
                # the field is autocomputed client-side; readonly in the
                # UI, and the server still validates it against the formula
                'readonly': 'readonly',
            }),
        }
        exclude = ['created_by', 'last_author']

    def clean(self):
        cleaned_data = super().clean()
        # server-side check of the autocomputed total (the client can
        # also fill it, but we never trust it)
        nbr_adult = cleaned_data.get('nbr_adult') or 0
        nbr_child = cleaned_data.get('nbr_child') or 0
        price_adult = cleaned_data.get('price_adult') or 0
        price_child = cleaned_data.get('price_child') or 0
        meal_included = cleaned_data.get('meal_included')
        meal_price_adult = cleaned_data.get('meal_price_adult') or 0
        meal_price_child = cleaned_data.get('meal_price_child') or 0
        price_total = cleaned_data.get('price_total') or 0

        expected = nbr_adult * price_adult + nbr_child * price_child
        formula = f"{nbr_adult}x{price_adult} + {nbr_child}x{price_child}"
        if meal_included:
            expected += nbr_adult * meal_price_adult + nbr_child * meal_price_child
            formula += f" + {nbr_adult}x{meal_price_adult} + {nbr_child}x{meal_price_child}"
        if cleaned_data.get('price_total') is not None and price_total != expected:
            self.add_error(
                'price_total',
                _("Total price must be %(expected)s (%(formula)s).")
                % {"expected": expected, "formula": formula},
            )
        return cleaned_data
