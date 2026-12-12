from django import forms
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from accounts.models import CustomUser

from .models import Employee, WorkEntry


class EmployeeUpdateForm(forms.ModelForm):
    username = forms.CharField(
        max_length=150,
        validators=CustomUser._meta.get_field("username").validators,
    )
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=False)

    class Meta:
        model = Employee
        fields = [
            "employee_number",
            "physical_card_id",
            "hourly_rate",
            "hired_on",
            "left_on",
            "is_active",
        ]
        widgets = {
            "hired_on": forms.DateInput(attrs={"type": "date"}),
            "left_on": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        for field in ("username", "first_name", "last_name", "email"):
            self.fields[field].initial = getattr(user, field)
        self.fields["is_active"].label = _("Active employee")
        for field in self.fields.values():
            field.widget.attrs["class"] = (
                "form-check-input"
                if isinstance(field.widget, forms.CheckboxInput)
                else "form-control"
            )

    def clean_username(self):
        username = self.cleaned_data["username"]
        if (
            CustomUser.objects.filter(username__iexact=username)
            .exclude(pk=self.instance.user_id)
            .exists()
        ):
            raise forms.ValidationError(_("This username is already in use."))
        return username

    @transaction.atomic
    def save(self, commit=True):
        employee = super().save(commit=False)
        user = employee.user
        for field in ("username", "first_name", "last_name", "email"):
            setattr(user, field, self.cleaned_data[field])
        if commit:
            user.save(update_fields=["username", "first_name", "last_name", "email"])
            employee.save()
        return employee


class WorkEntryForm(forms.ModelForm):
    class Meta:
        model = WorkEntry
        fields = ["start_time", "end_time", "break_minutes", "notes"]
        widgets = {
            "start_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "end_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        }


class WorkEntryCreateForm(forms.ModelForm):
    break_minutes = forms.IntegerField(
        required=False,
        min_value=0,
        initial=30,
    )

    class Meta:
        model = WorkEntry
        fields = ["employee", "start_time", "end_time", "break_minutes", "notes"]
        widgets = {
            "start_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "end_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        }

    def clean_break_minutes(self):
        return self.cleaned_data["break_minutes"] or 30

