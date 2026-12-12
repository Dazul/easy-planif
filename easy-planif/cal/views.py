from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseRedirect, HttpResponseForbidden
from django.urls import reverse
from urllib.parse import urlencode
from django.contrib import messages
from django.utils.translation import gettext as _
from django.contrib.auth.decorators import permission_required
from django.views.decorators.http import require_POST
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.views import generic
from django.utils.safestring import mark_safe
from django.utils import timezone
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from accounts.models import CustomUser

from .forms import (
    EventForm,
    PlanningEventEditForm,
    TaskAssignmentForm,
    AddBookingForm,
    AddBookingTypeForm,
)
from .models import Event, Booking, BookingType, ReplacementRequest
from .utils import Calendar, GlobalCalendar, PlanningCalendar, ReplacementCalendar, BookingsCalendar
from tasks.models import Tasks, Authorizations
from datetime import datetime, timedelta
from .helpers import get_date, prev_month, next_month, get_date_week, prev_week, next_week

class CalendarView(generic.ListView):
    model = Event
    template_name = 'cal/calendar.html'

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # use today's date for the calendar
        d = get_date(self.request.GET.get('month', None))

        # Instantiate our calendar class with today's year and date
        cal = Calendar(self.request.user, d.year, d.month)

        # Call the formatmonth method, which returns our calendar as a table
        html_cal = cal.formatmonth(withyear=True)
        context['calendar'] = mark_safe(html_cal)

        context['prev_month'] = prev_month(d)
        context['next_month'] = next_month(d)

        return context

class GlobalCalendarView(generic.ListView):
    model = Event
    template_name = 'cal/global_calendar.html'

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # use today's date for the calendar
        today = get_date_week(self.request.GET.get('week_date', None))
        monday = today - timedelta(days=today.weekday())

        week_dates = [monday + timedelta(days=i) for i in range(7)]

        cal = GlobalCalendar()
        # Call the formatmonth method, which returns our calendar as a table
        html_cal = cal.formatweek(week_dates)
        context['calendar'] = mark_safe(html_cal)

        context['prev_week'] = prev_week(today)
        context['next_week'] = next_week(today)

        return context

class ReplacementCalendarView(generic.ListView):
    model = Event
    template_name = 'cal/replacements.html'

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # use today's date for the calendar
        today = get_date_week(self.request.GET.get('week_date', None))
        monday = today - timedelta(days=today.weekday())

        week_dates = [monday + timedelta(days=i) for i in range(7)]

        # same anchor used by the calendar links, so the replace
        # action returns the user to the week they are viewing
        cal = ReplacementCalendar(self.request.user, today)
        # Call the formatmonth method, which returns our calendar as a table
        html_cal = cal.formatweek(week_dates)
        context['replacements'] = mark_safe(html_cal)

        context['prev_week'] = prev_week(today)
        context['next_week'] = next_week(today)

        return context

class PlanningView(PermissionRequiredMixin, generic.ListView):
    model = Event
    template_name = 'cal/planning.html'
    permission_required = 'cal.assign_task'
    raise_exception = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # use today's date for the calendar
        today = get_date_week(self.request.GET.get('week_date', None))
        monday = today - timedelta(days=today.weekday())
        week_end = monday + timedelta(days=7)

        week_dates = [monday + timedelta(days=i) for i in range(7)]

        tasks = list(Tasks.objects.order_by("role_group", "task_name"))
        authorized_user_ids = {}
        for task_id, user_id in Authorizations.objects.values_list(
            "task_id", "user_id"
        ):
            authorized_user_ids.setdefault(task_id, []).append(user_id)
        for task in tasks:
            task.authorized_user_ids = authorized_user_ids.get(task.pk, [])
        filter_names = (
            "filter_user",
            "filter_task",
            "filter_role_group",
            "filter_day",
        )
        filters = {
            name: self.request.GET.get(name, "")
            for name in filter_names
        }
        selected_task = self.request.GET.get("task", "")
        quick_assign = self.request.GET.get("quick_assign") == "1"
        start_time = self.request.GET.get("start_time", "")
        end_time = self.request.GET.get("end_time", "")
        users = (
            CustomUser.objects.filter(
                event__date__gte=monday,
                event__date__lt=week_end,
            )
            .distinct()
            .order_by("username")
        )

        cal = PlanningCalendar()
        # Call the formatmonth method, which returns our calendar as a table
        html_cal = cal.formatweek(week_dates,  context['view'].request)
        context['calendar'] = mark_safe(html_cal)
        context['tasks'] = tasks
        context['planning_users'] = users
        context['planning_filters'] = filters
        context['planning_selected_task'] = selected_task
        context['planning_quick_assign'] = quick_assign
        context['planning_start_time'] = start_time
        context['planning_end_time'] = end_time
        context['week_start'] = monday
        context['day_choices'] = (
            ("0", "Monday"),
            ("1", "Tuesday"),
            ("2", "Wednesday"),
            ("3", "Thursday"),
            ("4", "Friday"),
            ("5", "Saturday"),
            ("6", "Sunday"),
        )

        def navigation_query(week_delta):
            anchor = today + timedelta(days=week_delta)
            query = {
                name: value
                for name, value in filters.items()
                if value
            }
            selected_task = self.request.GET.get("task")
            if selected_task:
                query["task"] = selected_task
            if quick_assign:
                query["quick_assign"] = "1"
            if start_time:
                query["start_time"] = start_time
            if end_time:
                query["end_time"] = end_time
            query["week_date"] = anchor.strftime("%Y-%m-%d")
            return urlencode(query)

        context['prev_week'] = navigation_query(-7)
        context['next_week'] = navigation_query(7)

        return context

@login_required
def replace(request):
    """Register interest in taking a replaceable event.

    Creates a pending ReplacementRequest instead of taking the event
    directly; an HR staff member then validates or refuses it (the
    validation applies the actual user swap).
    """
    event = get_object_or_404(Event, id=request.GET.get("event_id"))
    if event.user == request.user:
        return HttpResponseForbidden(_("You cannot replace yourself."))
    if not event.is_replaceable:
        return HttpResponseForbidden(_("This event is not replaceable."))
    if not Authorizations.objects.filter(
        user=request.user, task=event.tasks
    ).exists():
        return HttpResponseForbidden(_("You are not authorized for this task."))
    event_day = timezone.localtime(event.date).date()
    if Event.objects.filter(
        user=request.user,
        date__date=event_day,
        is_available=False,
    ).exists():
        messages.warning(
            request,
            _("You are already assigned on this date, so you cannot "
              "request another replacement."),
        )
        return_path = reverse("cal:replacements")
        week_date = request.GET.get("week_date")
        if week_date:
            return_path += "?" + urlencode({"week_date": week_date})
        return HttpResponseRedirect(return_path)
    # already requested by this user?
    if ReplacementRequest.objects.filter(
        event=event, replacement_user=request.user, status=ReplacementRequest.Status.PENDING
    ).exists():
        return_path = reverse("cal:replacements")
        week_date = request.GET.get("week_date")
        if week_date:
            return_path += f"?week_date={week_date}"
        return HttpResponseRedirect(return_path)
    # someone else already has a pending request on this event?
    if ReplacementRequest.objects.filter(
        event=event, status=ReplacementRequest.Status.PENDING
    ).exists():
        return HttpResponseForbidden(_("Someone already requested this replacement."))
    ReplacementRequest.objects.create(
        event=event, replacement_user=request.user
    )
    return_path = reverse("cal:replacements")
    week_date = request.GET.get("week_date")
    if week_date:
        return_path += f"?week_date={week_date}"
    return HttpResponseRedirect(return_path)

def create_event(request):
    instance = Event()
    form = EventForm(request.POST or None, instance=instance)
    if request.POST and form.is_valid():
        event = form.save(commit=False)
        event.user = request.user
        event.save()
        return HttpResponse(status=201)
    return HttpResponseBadRequest()

@permission_required('cal.assign_task', raise_exception=True)
@require_POST
def update_event(request):
    event = get_object_or_404(Event, id=request.POST.get('event_id'))
    if request.POST.get("action") == "delete":
        if event.is_available:
            return HttpResponseForbidden(
                _("Availability events cannot be removed from planning.")
            )
        event.is_available = True
        event.is_if_needed = event.assignment_was_if_needed
        event.assignment_was_if_needed = False
        event.is_replaceable = False
        event.tasks = None
        event.start_time = None
        event.end_time = None
        event.save()
        return_path = reverse("cal:planning")
        query = {}
        week_date = request.POST.get("week_date")
        task = request.POST.get("task")
        if week_date and week_date != "None":
            query["week_date"] = week_date
        if task and task != "None":
            query["task"] = task
        for filter_name in (
            "filter_user",
            "filter_task",
            "filter_role_group",
            "filter_day",
        ):
            filter_value = request.POST.get(filter_name)
            if filter_value:
                query[filter_name] = filter_value
        if request.POST.get("quick_assign") == "1":
            query["quick_assign"] = "1"
            for time_name in ("start_time", "end_time"):
                time_value = request.POST.get(time_name)
                if time_value:
                    query[time_name] = time_value
        if query:
            return_path += "?" + urlencode(query)
        return HttpResponseRedirect(return_path)

    if request.POST.get("action") == "edit":
        form = PlanningEventEditForm(request.POST, instance=event)
        if not form.is_valid():
            return HttpResponseBadRequest(form.errors.as_json())
        form.save()
        return_path = reverse("cal:planning")
        query = {}
        week_date = request.POST.get("week_date")
        selected_task = request.POST.get("task")
        if week_date and week_date != "None":
            query["week_date"] = week_date
        if selected_task and selected_task != "None":
            query["task"] = selected_task
        for filter_name in (
            "filter_user",
            "filter_task",
            "filter_role_group",
            "filter_day",
        ):
            filter_value = request.POST.get(filter_name)
            if filter_value:
                query[filter_name] = filter_value
        if request.POST.get("quick_assign") == "1":
            query["quick_assign"] = "1"
            for time_name in ("start_time", "end_time"):
                time_value = request.POST.get(time_name)
                if time_value:
                    query[time_name] = time_value
        if query:
            return_path += "?" + urlencode(query)
        return HttpResponseRedirect(return_path)

    assignment_form = TaskAssignmentForm(request.POST)
    if not assignment_form.is_valid():
        return HttpResponseBadRequest(_("Valid task and start/end times are required."))

    task = assignment_form.cleaned_data["task_id"]
    if event.is_available:
        event.assignment_was_if_needed = event.is_if_needed
    event.is_available = False
    event.is_if_needed = False
    event.tasks = task
    event.start_time = assignment_form.cleaned_data["start_time"]
    event.end_time = assignment_form.cleaned_data["end_time"]
    event.save()
    return_path = reverse("cal:planning")
    query = {}
    week_date = request.POST.get("week_date")
    selected_task = request.POST.get("task")
    if week_date and week_date != "None":
        query["week_date"] = week_date
    if selected_task and selected_task != "None":
        query["task"] = selected_task
    for filter_name in (
        "filter_user",
        "filter_task",
        "filter_role_group",
        "filter_day",
    ):
        filter_value = request.POST.get(filter_name)
        if filter_value:
            query[filter_name] = filter_value
    if request.POST.get("quick_assign") == "1":
        query["quick_assign"] = "1"
        for time_name in ("start_time", "end_time"):
            time_value = request.POST.get(time_name)
            if time_value:
                query[time_name] = time_value
    if query:
        return_path += "?" + urlencode(query)
    return HttpResponseRedirect(return_path)

def toggle_replacement(request):
    event = Event.objects.filter(id=request.GET.get('event_id'))[0]
    if event.user == request.user and not event.is_available:
        event.is_replaceable = not event.is_replaceable
        event.save()
        month = request.GET.get("month")
        if month:
            try:
                month = datetime.strptime(month, "%Y-%m").strftime("%Y-%m")
            except ValueError:
                month = event.date.strftime("%Y-%m")
        else:
            month = event.date.strftime("%Y-%m")
        return HttpResponseRedirect(f"{reverse('cal:calendar')}?month={month}")
    return HttpResponseForbidden()

def toggle_if_needed(request):
    event = get_object_or_404(Event, id=request.GET.get('event_id'))
    if event.user == request.user and event.is_available:
        month = request.GET.get("month")
        if month:
            try:
                month = datetime.strptime(month, "%Y-%m").strftime("%Y-%m")
            except ValueError:
                month = event.date.strftime("%Y-%m")
        else:
            month = event.date.strftime("%Y-%m")

        # cycle: available -> available if needed -> removed
        if event.is_if_needed:
            event.delete()
        else:
            event.is_if_needed = True
            event.save()
        return HttpResponseRedirect(f"{reverse('cal:calendar')}?month={month}")
    return HttpResponseForbidden()
class BookingsView(PermissionRequiredMixin, generic.ListView):
    model = Booking
    template_name = 'cal/bookings.html'
    permission_required = 'cal.bookings_view'
    raise_exception = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # use today's date for the calendar
        d = get_date(self.request.GET.get('month', None))

        # Instantiate our calendar class with today's year and date
        cal = BookingsCalendar(d.year, d.month)

        # Call the formatmonth method, which returns our calendar as a table
        html_cal = cal.formatmonth(withyear=True)
        context['bookings'] = mark_safe(html_cal)

        context['prev_month'] = prev_month(d)
        context['next_month'] = next_month(d)

        return context

@permission_required('cal.bookings_manager', raise_exception=True)
def add_booking(request):
    if request.method == "POST":
        form = AddBookingForm(request.POST)
        if form.is_valid():
            booking = form.save(commit=False)
            booking.save_with_audit(request.user)
            return HttpResponseRedirect("/bookings")
    else:
        form = AddBookingForm()
    return render(request, "cal/add_booking.html", {"form": form})

class BookingTypeView(generic.ListView):
    model = BookingType
    template_name = 'cal/booking_type.html'

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied(_("Staff members only."))
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        d = '<ul class="list-group">'
        for t in BookingType.objects.all():
            color = f' <span style="color:{t.color};">&#9632;</span>' if t.color else ''
            d += f'<li class="list-group-item"> {t.booking_type} {color} </li>'
        d += '</ul>'
        context['booking_types'] = mark_safe(d)
        return context

@staff_member_required
def add_booking_type(request):
    if request.method == "POST":
        form = AddBookingTypeForm(request.POST)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect("/bookingTypes")
    else:
        form = AddBookingTypeForm()
    return render(request, "cal/add_booking_type.html", {"form": form})

class BookingDetailView(PermissionRequiredMixin, generic.DetailView):
    model = Booking
    template_name = 'cal/booking_detail.html'
    permission_required = 'cal.bookings_view'
    raise_exception = True
    context_object_name = 'booking'

@permission_required('cal.bookings_manager', raise_exception=True)
def edit_booking(request, pk):
    booking = Booking.objects.get(pk=pk)
    if request.method == "POST":
        form = AddBookingForm(request.POST, instance=booking)
        if form.is_valid():
            booking = form.save(commit=False)
            booking.save_with_audit(request.user)
            return HttpResponseRedirect(
                reverse("cal:booking_detail", args=[booking.id])
            )
    else:
        form = AddBookingForm(instance=booking)
    return render(request, "cal/booking_edit.html", {"form": form})

class BookingDayView(PermissionRequiredMixin, generic.ListView):
    model = Booking
    template_name = 'cal/booking_day.html'
    permission_required = 'cal.bookings_view'
    raise_exception = True
    context_object_name = 'bookings_list'

    def get_queryset(self):
        day = self.kwargs['day']
        qs = Booking.objects.filter(date=day).order_by('hour_start')
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['day'] = self.kwargs['day']
        return context
