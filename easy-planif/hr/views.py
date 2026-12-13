import calendar
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.timezone import localdate
from django.utils.translation import gettext as _
from django.views import View

from cal.models import ReplacementRequest

from .forms import EmployeeUpdateForm, WorkEntryCreateForm, WorkEntryForm
from .models import Employee, PayrollPayment, WorkEntry
from .services import (
    build_month_calendar,
    build_payroll_day_summary,
    build_payroll_summary,
    month_navigation,
    normalize_month,
    pay_work_entry,
)


class MonthRequestMixin:
    @staticmethod
    def get_month_value(request, name, default):
        try:
            return int(request.GET.get(name, default))
        except (TypeError, ValueError):
            return default


class StaffRequiredMixin:
    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied(_("Staff members only."))
        return super().dispatch(request, *args, **kwargs)


class HRView(View):

    def get(self, request):
        return render(request, "hr.html")


class EmployeeListView(StaffRequiredMixin, View):
    template_name = "hr.html"

    def get(self, request):
        employees = Employee.objects.select_related("user").all()
        return render(
            request,
            self.template_name,
            {
                "employees": employees,
                "show_employee_list": True,
            },
        )


class EmployeeUpdateView(StaffRequiredMixin, View):
    template_name = "hr.html"

    def get_employee(self, employee_id):
        return get_object_or_404(
            Employee.objects.select_related("user"),
            pk=employee_id,
        )

    def get(self, request, employee_id):
        employee = self.get_employee(employee_id)
        return render(
            request,
            self.template_name,
            {
                "show_employee_edit": True,
                "employee": employee,
                "employee_form": EmployeeUpdateForm(instance=employee),
            },
        )

    def post(self, request, employee_id):
        employee = self.get_employee(employee_id)
        form = EmployeeUpdateForm(
            request.POST,
            instance=employee,
        )
        if form.is_valid():
            form.save()
            return redirect("hr:employee_list")
        return render(
            request,
            self.template_name,
            {
                "show_employee_edit": True,
                "employee": employee,
                "employee_form": form,
            },
            status=400,
        )


class PayrollSummaryView(StaffRequiredMixin, MonthRequestMixin, View):
    template_name = "hr.html"

    def get(self, request):
        work_date_value = request.GET.get("date")
        if work_date_value is not None:
            try:
                work_date = date.fromisoformat(work_date_value)
            except (TypeError, ValueError):
                return self.render_summary(
                    request,
                    payment_error="Invalid payroll date.",
                    status=400,
                )
            return self.render_day_summary(request, work_date)
        return self.render_summary(request)

    def post(self, request):
        employee = get_object_or_404(
            Employee,
            pk=request.POST.get("employee_id"),
        )
        try:
            amount = Decimal(request.POST["amount"])
        except (KeyError, TypeError, ValueError, ArithmeticError):
            return self.render_summary(
                request,
                payment_error="Invalid payroll payment data.",
                status=400,
            )

        entry_id = request.POST.get("entry_id")
        try:
            entry = WorkEntry.objects.select_related("employee").get(
                pk=entry_id,
                employee=employee,
                status=WorkEntry.Status.APPROVED,
            )
        except (WorkEntry.DoesNotExist, TypeError, ValueError):
            return self.render_summary(
                request,
                payment_error="Invalid work entry.",
                status=400,
            )

        try:
            pay_work_entry(
                employee=employee,
                entry_id=entry.pk,
                amount=amount,
                payment_date=entry.work_date,
                approved_by=request.user,
                notes=request.POST.get("notes", ""),
            )
        except ValueError as error:
            return self.render_summary(
                request,
                payment_error=str(error),
                status=400,
            )

        period_month = date(entry.work_date.year, entry.work_date.month, 1)
        filter_employee_id = request.POST.get("filter_employee_id")
        redirect_url = (
            f"{request.path}?year={period_month.year}&month={period_month.month}"
        )
        if filter_employee_id:
            redirect_url += f"&employee_id={filter_employee_id}"
        return redirect(redirect_url)

    def render_summary(self, request, payment_error=None, status=200):
        today = localdate()
        year = self.get_month_value(request, "year", today.year)
        month = self.get_month_value(request, "month", today.month)
        year, month = normalize_month(year, month, today.year, today.month)

        period_month = date(year, month, 1)
        selected_employee_id = request.GET.get("employee_id")
        selected_employee = None
        if selected_employee_id:
            try:
                selected_employee = Employee.objects.select_related("user").get(
                    pk=int(selected_employee_id)
                )
            except (Employee.DoesNotExist, TypeError, ValueError):
                selected_employee = None

        summary = build_payroll_summary(year, month, selected_employee)
        employees = Employee.objects.select_related("user").all()

        return render(
            request,
            self.template_name,
            {
                "show_payroll_summary": True,
                "payroll_month": summary["period_month"],
                "payroll_previous": month_navigation(year, month, -1),
                "payroll_next": month_navigation(year, month, 1),
                "payroll_rows": summary["rows"],
                "payroll_total_hours": summary["total_hours"],
                "payroll_total_due": summary["total_due"],
                "payroll_total_paid": summary["total_paid"],
                "payroll_balance": summary["total_due"] - summary["total_paid"],
                "payroll_remaining": summary["total_remaining"],
                "payroll_employees": employees,
                "payroll_selected_employee": selected_employee,
                "payroll_payment_error": payment_error,
            },
            status=status,
        )

    def render_day_summary(self, request, work_date):
        selected_employee_id = request.GET.get("employee_id")
        selected_employee = None
        if selected_employee_id:
            try:
                selected_employee = Employee.objects.select_related("user").get(
                    pk=int(selected_employee_id)
                )
            except (Employee.DoesNotExist, TypeError, ValueError):
                selected_employee = None

        summary = build_payroll_day_summary(work_date, selected_employee)
        employees = Employee.objects.select_related("user").all()
        return render(
            request,
            self.template_name,
            {
                "show_payroll_day": True,
                "payroll_day": work_date,
                "payroll_day_previous": work_date - timedelta(days=1),
                "payroll_day_next": work_date + timedelta(days=1),
                "payroll_day_rows": summary["rows"],
                "payroll_day_total_hours": summary["total_hours"],
                "payroll_day_total_due": summary["total_due"],
                "payroll_employees": employees,
                "payroll_selected_employee": selected_employee,
            },
        )


class EmployeePayrollView(MonthRequestMixin, View):
    template_name = "hr.html"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        employee = (
            Employee.objects.select_related("user")
            .filter(user=request.user)
            .first()
        )
        today = localdate()
        year = self.get_month_value(request, "year", today.year)
        month = self.get_month_value(request, "month", today.month)
        year, month = normalize_month(year, month, today.year, today.month)

        period_month = date(year, month, 1)
        if employee is None:
            return render(
                request,
                self.template_name,
                {
                    "employee_payroll_profile_missing": True,
                    "employee_payroll_month": period_month,
                },
            )

        entries = WorkEntry.objects.filter(
            employee=employee,
            work_date__year=year,
            work_date__month=month,
            status=WorkEntry.Status.APPROVED,
        )
        payments = PayrollPayment.objects.filter(
            employee=employee,
            period_month=period_month,
            approved_by__isnull=False,
        )
        total_hours = sum(
            (entry.duration_hours for entry in entries),
            Decimal("0.00"),
        )
        total_due = (total_hours * employee.hourly_rate).quantize(
            Decimal("0.01")
        )
        total_paid = sum(
            (payment.amount for payment in payments),
            Decimal("0.00"),
        )

        return render(
            request,
            self.template_name,
            {
                "show_employee_payroll": True,
                "employee_payroll_month": period_month,
                "employee_payroll_previous": month_navigation(year, month, -1),
                "employee_payroll_next": month_navigation(year, month, 1),
                "employee_hourly_rate": employee.hourly_rate,
                "employee_payments": payments,
                "employee_total_hours": total_hours,
                "employee_total_due": total_due,
                "employee_total_paid": total_paid,
                "employee_balance": total_due - total_paid,
            },
        )


class WorkEntryEmployeeFilterMixin:
    employee_only = False

    def get_selected_employee(self, request):
        if self.employee_only:
            return None
        employee_id = request.GET.get("employee_id") or request.POST.get(
            "filter_employee_id"
        )
        if not employee_id:
            return None
        try:
            return Employee.objects.select_related("user").get(pk=employee_id)
        except (Employee.DoesNotExist, TypeError, ValueError):
            return None

    def get_filtered_entries_queryset(self, request):
        entries = self.get_entries_queryset(request)
        selected_employee = self.get_selected_employee(request)
        if selected_employee is not None:
            entries = entries.filter(employee=selected_employee)
        return entries


class WorkCalendarView(
    StaffRequiredMixin,
    MonthRequestMixin,
    WorkEntryEmployeeFilterMixin,
    View,
):
    template_name = "hr.html"
    employee_only = False

    def get(self, request):
        today = localdate()
        selected_employee = self.get_selected_employee(request)
        if request.GET.get("view") == "week":
            week_date_value = request.GET.get("week_date")
            try:
                week_date = (
                    date.fromisoformat(week_date_value)
                    if week_date_value
                    else today
                )
            except ValueError:
                week_date = today
            week_start = week_date - timedelta(days=week_date.weekday())
            week_end = week_start + timedelta(days=6)
            entries = self.get_filtered_entries_queryset(request).filter(
                work_date__gte=week_start,
                work_date__lte=week_end,
            ).select_related("employee", "employee__user")
            entries_by_date = {}
            for entry in entries:
                entries_by_date.setdefault(entry.work_date, []).append(entry)

            return render(
                request,
                self.template_name,
                {
                    "show_work_calendar": True,
                    "employee_calendar": self.employee_only,
                    "calendar_is_week": True,
                    "calendar_week_start": week_start,
                    "calendar_week_end": week_end,
                    "calendar_week_previous": week_start - timedelta(days=7),
                    "calendar_week_next": week_start + timedelta(days=7),
                    "calendar_weeks": [[
                        {
                            "date": week_start + timedelta(days=offset),
                            "entries": entries_by_date.get(
                                week_start + timedelta(days=offset),
                                [],
                            ),
                            "is_current_month": True,
                            "day_state": (
                                "past"
                                if week_start + timedelta(days=offset) < today
                                else "today"
                                if week_start + timedelta(days=offset) == today
                                else "future"
                            ),
                        }
                        for offset in range(7)
                    ]],
                    "calendar_month": date(week_start.year, week_start.month, 1),
                    "work_employees": (
                        Employee.objects.select_related("user").all()
                        if not self.employee_only
                        else ()
                    ),
                    "work_selected_employee": selected_employee,
                },
            )

        year = self.get_month_value(request, "year", today.year)
        month = self.get_month_value(request, "month", today.month)
        year, month = normalize_month(year, month, today.year, today.month)

        first_day = date(year, month, 1)
        month_calendar = calendar.Calendar(firstweekday=0)
        visible_weeks = month_calendar.monthdatescalendar(year, month)
        visible_start = visible_weeks[0][0]
        visible_end = visible_weeks[-1][-1]
        entries = self.get_filtered_entries_queryset(request).filter(
            work_date__gte=visible_start,
            work_date__lte=visible_end,
        ).select_related("employee", "employee__user")
        entries_by_date = {}
        for entry in entries:
            entries_by_date.setdefault(entry.work_date, []).append(entry)

        _, _, weeks = build_month_calendar(
            year,
            month,
            entries_by_date,
            today,
        )
        previous_year, previous_month = month_navigation(year, month, -1)
        next_year, next_month = month_navigation(year, month, 1)
        week_anchor = (
            today
            if today.year == year and today.month == month
            else first_day
        )
        week_anchor -= timedelta(days=week_anchor.weekday())

        return render(
            request,
            self.template_name,
            {
                "show_work_calendar": True,
                "employee_calendar": self.employee_only,
                "calendar_weeks": weeks,
                "calendar_month": first_day,
                "calendar_week_anchor": week_anchor,
                "previous_year": previous_year,
                "previous_month": previous_month,
                "next_year": next_year,
                "next_month": next_month,
                "work_employees": (
                    Employee.objects.select_related("user").all()
                    if not self.employee_only
                    else ()
                ),
                "work_selected_employee": selected_employee,
            },
        )

    def get_entries_queryset(self, request):
        return WorkEntry.objects.all()


class WorkDayView(
    StaffRequiredMixin,
    WorkEntryEmployeeFilterMixin,
    View,
):
    template_name = "hr.html"
    employee_only = False

    def get(self, request, work_date):
        try:
            parsed_work_date = date.fromisoformat(work_date)
        except ValueError as error:
            raise Http404("Invalid work date.") from error
        entries = self.get_filtered_entries_queryset(request).filter(
            work_date=parsed_work_date,
        ).select_related("employee", "employee__user")
        selected_employee = self.get_selected_employee(request)
        entry_rows = [
            {
                "entry": entry,
                "form": self._entry_form(entry),
                "form_id": f"entry-form-{entry.pk}",
            }
            for entry in entries
        ]
        return render(
            request,
            self.template_name,
            {
                "show_work_day": True,
                "employee_day": self.employee_only,
                "work_date": parsed_work_date,
                "work_calendar_view": request.POST.get("calendar_view"),
                "work_calendar_week_date": request.POST.get(
                    "calendar_week_date",
                    "",
                ),
                "work_calendar_view": request.GET.get("view"),
                "work_calendar_week_date": request.GET.get("week_date", ""),
                "work_entries": entries,
                "entry_rows": entry_rows,
                "new_entry_form": (
                    WorkEntryCreateForm() if not self.employee_only else None
                ),
                "work_employees": (
                    Employee.objects.select_related("user").all()
                    if not self.employee_only
                    else ()
                ),
                "work_selected_employee": selected_employee,
            },
        )

    def post(self, request, work_date):
        parsed_work_date = date.fromisoformat(work_date)
        if not request.POST.get("entry_id"):
            form = WorkEntryCreateForm(
                request.POST,
                instance=WorkEntry(work_date=parsed_work_date),
            )
            if form.is_valid():
                entry = form.save(commit=False)
                entry.work_date = parsed_work_date
                entry.save()
                return self.redirect_to_day(request, work_date)
            return render(
                request,
                self.template_name,
                {
                    "show_work_day": True,
                    "employee_day": self.employee_only,
                    "work_date": parsed_work_date,
                    "work_entries": self.get_filtered_entries_queryset(request).filter(
                        work_date=work_date,
                    ),
                    "entry_rows": [],
                    "new_entry_form": form,
                    "work_employees": Employee.objects.select_related("user").all(),
                    "work_selected_employee": self.get_selected_employee(request),
                },
                status=400,
            )

        entry = get_object_or_404(
            self.get_entries_queryset(request),
            pk=request.POST.get("entry_id"),
            work_date=work_date,
        )
        if entry.is_paid:
            raise PermissionDenied(
                _("A paid work entry cannot be modified or approved.")
            )

        action = request.POST.get("action", "approve")
        if action == "delete":
            entry.delete()
            return self.redirect_to_day(request, work_date)

        if action == "modify":
            try:
                entry.reopen_for_modification()
                entry.save(update_fields=["status", "approved_by"])
            except ValidationError as error:
                raise PermissionDenied(error.message) from error
            return self.redirect_to_day(request, work_date)

        if entry.status == WorkEntry.Status.APPROVED:
            raise PermissionDenied(
                _("Approved work entries cannot be changed. Use Modify first.")
            )

        if action == "approve":
            if "start_time" not in request.POST:
                entry.approve(request.user)
                entry.save(update_fields=["status", "approved_by"])
                return self.redirect_to_day(request, work_date)

            form = WorkEntryForm(request.POST, instance=entry)
            if not form.is_valid():
                for field in form.fields.values():
                    field.widget.attrs["form"] = f"entry-form-{entry.pk}"
                entries = self.get_filtered_entries_queryset(request).filter(
                    work_date=work_date,
                ).select_related("employee", "employee__user")
                entry_rows = [
                    {
                        "entry": current_entry,
                        "form": (
                            form
                            if current_entry.pk == entry.pk
                            else self._entry_form(current_entry)
                        ),
                        "form_id": f"entry-form-{current_entry.pk}",
                    }
                    for current_entry in entries
                ]
                return render(
                    request,
                    self.template_name,
                    {
                        "show_work_day": True,
                        "employee_day": self.employee_only,
                        "work_date": date.fromisoformat(work_date),
                        "work_calendar_view": request.POST.get("calendar_view"),
                        "work_calendar_week_date": request.POST.get(
                            "calendar_week_date",
                            "",
                        ),
                        "work_entries": entries,
                        "entry_rows": entry_rows,
                        "work_employees": Employee.objects.select_related("user").all(),
                        "work_selected_employee": self.get_selected_employee(request),
                    },
                    status=400,
                )

            entry = form.save(commit=False)
            entry.approve(request.user)
            entry.save()
            return self.redirect_to_day(request, work_date)

        raise PermissionDenied(_("Unsupported work entry action."))

    @staticmethod
    def _entry_form(entry):
        form = WorkEntryForm(instance=entry)
        for field in form.fields.values():
            field.widget.attrs["form"] = f"entry-form-{entry.pk}"
            if entry.is_paid or entry.status == WorkEntry.Status.APPROVED:
                field.disabled = True
        return form

    def get_entries_queryset(self, request):
        return WorkEntry.objects.all()

    def redirect_to_day(self, request, work_date):
        url = reverse("hr:work_day", kwargs={"work_date": work_date})
        query = {}
        selected_employee = self.get_selected_employee(request)
        if selected_employee is not None:
            query["employee_id"] = selected_employee.pk
        if request.POST.get("calendar_view") == "week":
            query["view"] = "week"
            query["week_date"] = request.POST.get("calendar_week_date")
        if query:
            url += "?" + urlencode(query)
        return redirect(url)


class EmployeeWorkCalendarView(WorkCalendarView):
    employee_only = True

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return View.dispatch(self, request, *args, **kwargs)

    def get_entries_queryset(self, request):
        return WorkEntry.objects.filter(employee__user=request.user)

class EmployeeWorkDayView(WorkDayView):
    employee_only = True

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return View.dispatch(self, request, *args, **kwargs)

    def get_entries_queryset(self, request):
        return WorkEntry.objects.filter(employee__user=request.user)

    def post(self, request, work_date):
        raise PermissionDenied(_("Employees cannot approve work entries."))


class ReplacementRequestListView(StaffRequiredMixin, View):
    """HR page listing replacement requests with validate/refuse."""

    template_name = "hr.html"

    def get(self, request):
        requests = (
            ReplacementRequest.objects.select_related(
                "event", "event__user", "event__tasks", "replacement_user"
            )
            .order_by("-created_at")
        )
        status_filter = request.GET.get("status", "pending")
        if status_filter not in ("all", "pending"):
            status_filter = "pending"
        if status_filter == "pending":
            requests = requests.filter(status=ReplacementRequest.Status.PENDING)
        return render(
            request,
            self.template_name,
            {
                "replacement_requests": requests,
                "status_filter": status_filter,
                "show_replacement_requests": True,
            },
        )

    def post(self, request):
        action = request.POST.get("action")
        request_obj = get_object_or_404(
            ReplacementRequest.objects.select_related(
                "event", "event__user", "event__tasks", "replacement_user"
            ),
            pk=request.POST.get("request_id"),
            status=ReplacementRequest.Status.PENDING,
        )
        try:
            if action == "validate":
                request_obj.validate_replacement(request.user)
                messages.success(request, _("Replacement validated."))
            elif action == "refuse":
                request_obj.refuse_replacement(request.user)
                messages.success(request, _("Replacement request refused."))
            else:
                raise PermissionDenied(_("Unknown action."))
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        return redirect("hr:replacement_requests")
