from django.contrib.auth.forms import (
    AdminUserCreationForm,
    PasswordResetForm,
    UserChangeForm,
    UserCreationForm,
)
from django import forms
from django.db import transaction
from django.db import IntegrityError
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from hr.models import Employee
from .models import CustomUser, SiteSettings


class StaffPasswordResetForm(PasswordResetForm):
    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def get_users(self, email):
        email_field_name = CustomUser.get_email_field_name()
        user_email = getattr(self.user, email_field_name)
        if (
            user_email.casefold() != email.casefold()
            or not self.user.is_active
            or not self.user.has_usable_password()
        ):
            return iter(())
        return iter((self.user,))


class CustomUserCreationForm(AdminUserCreationForm):

    class Meta:
        model = CustomUser
        fields = ("username", "email")

class CustomUserChangeForm(UserChangeForm):

    class Meta:
        model = CustomUser
        fields = ("username", "email")


class UserEmployeeCreationForm(UserCreationForm):
    employee_number = forms.CharField(
        max_length=30,
        label=_("Employee number"),
    )
    hourly_rate = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0,
        label=_("Hourly rate"),
    )
    hired_on = forms.DateField(
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        label=_("Hired on"),
    )
    left_on = forms.DateField(
        required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        label=_("Left on"),
    )
    is_active = forms.BooleanField(required=False, initial=True, label=_("Active employee"))

    class Meta:
        model = CustomUser
        fields = (
            "username",
            "email",
            "first_name",
            "last_name",
            "password1",
            "password2",
        )

    def clean_employee_number(self):
        employee_number = self.cleaned_data["employee_number"]
        if Employee.objects.filter(employee_number=employee_number).exists():
            raise forms.ValidationError(
                _("An employee with this number already exists.")
            )
        return employee_number

    def clean(self):
        cleaned_data = super().clean()
        if self.errors:
            return cleaned_data

        employee = Employee(
            employee_number=cleaned_data["employee_number"],
            hourly_rate=cleaned_data["hourly_rate"],
            hired_on=cleaned_data["hired_on"],
            left_on=cleaned_data["left_on"],
            is_active=cleaned_data["is_active"],
        )
        try:
            employee.full_clean(exclude=["user"])
        except forms.ValidationError as error:
            self.add_error(None, error)
        return cleaned_data

    @transaction.atomic
    def save(self, commit=True):
        if Employee.objects.filter(
            employee_number=self.cleaned_data["employee_number"]
        ).exists():
            raise ValidationError(
                _("An employee with this number already exists.")
            )

        user = super().save(commit=False)
        user.must_change_password = True
        if commit:
            user.save()
            try:
                Employee.objects.create(
                    user=user,
                    employee_number=self.cleaned_data["employee_number"],
                    hourly_rate=self.cleaned_data["hourly_rate"],
                    hired_on=self.cleaned_data["hired_on"],
                    left_on=self.cleaned_data["left_on"],
                    is_active=self.cleaned_data["is_active"],
                )
            except IntegrityError as error:
                raise ValidationError(
                    _("The user or employee could not be created.")
                ) from error
        return user


class SiteSettingsForm(forms.ModelForm):
    class Meta:
        model = SiteSettings
        fields = ("logo",)
        widgets = {
            "logo": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if not logo or getattr(logo, "_committed", False):
            return logo
        if logo.size > 2 * 1024 * 1024:
            raise forms.ValidationError(_("The logo must be 2 MB or smaller."))
        if logo.image.format not in {"PNG", "JPEG", "GIF", "WEBP"}:
            raise forms.ValidationError(
                _("Use a PNG, JPEG, GIF, or WebP image for the logo.")
            )
        if logo.image.width > 4096 or logo.image.height > 4096:
            raise forms.ValidationError(
                _("The logo dimensions must not exceed 4096 by 4096 pixels.")
            )
        return logo


class ThemePreferenceForm(forms.Form):
    theme = forms.ChoiceField(choices=CustomUser.THEME_CHOICES)
    next = forms.CharField(
        required=False,
        max_length=2048,
        widget=forms.HiddenInput,
    )
