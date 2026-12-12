from django.contrib.auth.decorators import login_required  # noqa: F401
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator  # noqa: F401
from django.utils.translation import gettext_lazy as _
from django.views import View

from .models import Employee
from tasks.models import Tasks, Authorizations
from .views import StaffRequiredMixin


# Access flags, mapped onto the primitives the app already uses.
# They are NOT mutually exclusive: a user can be reservation and
# formateur at the same time (client requirement). Admin is a
# superset: it includes the formateur and reservation rights.
#   admin      -> is_staff + assign_task + Trainer + bookings
#   formateur  -> tasks.Trainer (manages authorizations and comments)
#   reservation -> cal.bookings_view + cal.bookings_manager
#                 (sees and creates bookings)
#   utilisateur -> nothing checked (implicit)
LEVEL_FLAGS = [
    ("reservation", _("Reservation"), _("Sees and creates bookings")),
    ("formateur", _("Formateur"), _("Manages authorizations and comments")),
    ("admin", _("Admin"), _("HR and setup management")),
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


def _current_flags(user):
    """Derive the checked access flags from a user's grants."""
    return {
        "admin": user.is_staff,
        "formateur": user.has_perm("tasks.Trainer"),
        "reservation": user.has_perm("cal.bookings_view"),
    }


def _apply_flags(user, selected):
    """Set is_staff and the permissions according to the checked
    access flags. Flags are independent; nothing checked means plain
    utilisateur. Admin is a superset (formateur + reservation)."""
    perms = _permission_codenames()
    booking_perms = [
        p
        for p in (perms["bookings_view"], perms["bookings_manager"])
        if p
    ]
    trainer_perms = [p for p in (perms["trainer"],) if p]
    assign_task = perms["assign_task"]

    if "admin" in selected:
        user.is_staff = True
        if assign_task:
            user.user_permissions.add(assign_task)
    else:
        user.is_staff = False
        if assign_task:
            user.user_permissions.remove(assign_task)

    if "formateur" in selected or "admin" in selected:
        for p in trainer_perms:
            user.user_permissions.add(p)
    else:
        for p in trainer_perms:
            user.user_permissions.remove(p)

    if "reservation" in selected or "admin" in selected:
        for p in booking_perms:
            user.user_permissions.add(p)
    else:
        for p in booking_perms:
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
                "level_flags": LEVEL_FLAGS,
                "current_flags": [
                    flag
                    for flag, enabled in _current_flags(employee.user).items()
                    if enabled
                ],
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
            raise PermissionDenied(_("You cannot change your own access level."))
        if user.is_superuser:
            raise PermissionDenied(_("Superuser access is managed in the admin."))

        level = request.POST.getlist("access_flags")
        for flag in level:
            if flag not in ("reservation", "formateur", "admin"):
                raise PermissionDenied(_("Unknown access flag."))
        _apply_flags(user, set(level))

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
