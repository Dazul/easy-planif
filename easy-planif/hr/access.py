from django.contrib.auth.decorators import login_required  # noqa: F401
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator  # noqa: F401
from django.views import View

from .models import Employee
from tasks.models import Tasks, Authorizations
from .views import StaffRequiredMixin


# Access levels, mapped onto the primitives the app already uses:
#   admin     -> is_staff (HR + setup menus, staff-gated pages)
#                + formateur permissions (trainer, bookings, tasks)
#   formateur -> tasks.Trainer (manages authorizations and comments)
#   reservation -> cal.bookings_view + cal.bookings_manager
#                (sees and creates bookings, no trainer/staff rights)
#   utilisateur -> none of the above, personal area only
ACCESS_LEVELS = [
    ("utilisateur", "Utilisateur"),
    ("reservation", "Reservation"),
    ("formateur", "Formateur"),
    ("admin", "Admin"),
]


def _permission_codenames():
    """Trainer (pick one row: two models define it, any grants the perm)."""
    return {
        "trainer": Permission.objects.filter(codename="Trainer").first(),
        "bookings_view": Permission.objects.get(
            content_type__app_label="cal", codename="bookings_view"
        ),
        "bookings_manager": Permission.objects.get(
            content_type__app_label="cal", codename="bookings_manager"
        ),
        "assign_task": Permission.objects.get(
            content_type__app_label="cal", codename="assign_task"
        ),
    }


def _current_access_level(user):
    """Derive the display level from a user's current grants."""
    if user.is_staff:
        return "admin"
    if user.has_perm("tasks.Trainer"):
        return "formateur"
    if user.has_perm("cal.bookings_view"):
        return "reservation"
    return "utilisateur"


def _apply_level(user, level):
    """Set is_staff and the level permissions according to level."""
    perms = _permission_codenames()
    booking_perms = [
        p
        for p in (perms["bookings_view"], perms["bookings_manager"])
        if p
    ]
    trainer_perms = [p for p in (perms["trainer"],) if p]
    assign_task = perms["assign_task"]

    if level == "admin":
        user.is_staff = True
        for p in booking_perms + trainer_perms + [assign_task]:
            user.user_permissions.add(p)
    elif level == "formateur":
        user.is_staff = False
        for p in trainer_perms:
            user.user_permissions.add(p)
        user.user_permissions.remove(assign_task)
    elif level == "reservation":
        user.is_staff = False
        for p in booking_perms:
            user.user_permissions.add(p)
        for p in trainer_perms + [assign_task]:
            user.user_permissions.remove(p)
    else:  # utilisateur
        user.is_staff = False
        for p in booking_perms + trainer_perms + [assign_task]:
            user.user_permissions.remove(p)
    user.save()


class EmployeeAccessView(StaffRequiredMixin, View):
    """Per-employee page: access level + task authorizations, both
    editable by HR staff without the Django admin."""

    template_name = "hr.html"

    def get(self, request, employee_id):
        employee = get_object_or_404(
            Employee.objects.select_related("user"), pk=employee_id
        )
        return render(
            request,
            self.template_name,
            {
                "employee": employee,
                "access_levels": ACCESS_LEVELS,
                "current_level": _current_access_level(employee.user),
                "all_tasks": Tasks.objects.all(),
                "authorized_task_ids": list(
                    employee.user.authorizations_set.values_list("task_id", flat=True)
                ),
                "show_employee_access": True,
            },
        )

    def post(self, request, employee_id):
        employee = get_object_or_404(
            Employee.objects.select_related("user"), pk=employee_id
        )
        user = employee.user

        if user == request.user:
            raise PermissionDenied("You cannot change your own access level.")
        if user.is_superuser:
            raise PermissionDenied("Superuser access is managed in the admin.")

        level = request.POST.get("access_level")
        if level not in ("utilisateur", "reservation", "formateur", "admin"):
            raise PermissionDenied("Unknown access level.")

        _apply_level(user, level)

        # re-grant task authorizations from the checkboxes
        selected_ids = set()
        for value in request.POST.getlist("tasks"):
            try:
                selected_ids.add(int(value))
            except ValueError:
                continue
        valid_ids = set(Tasks.objects.values_list("id", flat=True))

        user.authorizations_set.exclude(task_id__in=selected_ids & valid_ids).delete()
        for task_id in selected_ids & valid_ids:
            Authorizations.objects.get_or_create(user=user, task_id=task_id)

        return redirect("hr:employee_access", employee_id=employee.pk)
