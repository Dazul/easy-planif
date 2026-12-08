from django.conf import settings
from django.db import migrations


def create_missing_employee_profiles(apps, schema_editor):
    """Give every user without an Employee profile one, so the HR
    pages (access management, authorizations, payroll, ...) cover
    every account. Existing profiles are left untouched."""
    CustomUser = apps.get_model("accounts", "CustomUser")
    Employee = apps.get_model("hr", "Employee")

    existing_numbers = set(
        Employee.objects.values_list("employee_number", flat=True)
    )
    created = 0
    for i, user in enumerate(CustomUser.objects.filter(employee_profile=None)):
        number = f"E-{user.pk}"
        while number in existing_numbers:
            number = f"E-{user.pk}-{len(existing_numbers)}"
        Employee.objects.create(
            user=user,
            employee_number=number,
            hourly_rate=0,
            hired_on=user.date_joined.date(),
        )
        existing_numbers.add(number)
        created += 1
    if created:
        print(f"Created {created} missing employee profile(s).")


def remove_created_profiles(apps, schema_editor):
    """Reverse: delete the auto-generated profiles (hourly_rate=0,
    number starting with E-). Profiles that existed before the
    migration are kept."""
    Employee = apps.get_model("hr", "Employee")
    Employee.objects.filter(
        employee_number__startswith="E-",
        hourly_rate=0,
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("hr", "0006_payrollpayment_work_entry_workentry_is_paid"),
        ("accounts", "0004_customuser_must_change_password"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(create_missing_employee_profiles, remove_created_profiles),
    ]
