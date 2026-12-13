from calendar import HTMLCalendar
from datetime import date, datetime, timedelta

from django.db.models import Count, F, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.html import escape, format_html
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from tasks.models import Tasks, Authorizations
from accounts.models import CustomUser
from .models import Event, Booking, ReplacementRequest
from django.template.loader import render_to_string


def event_time_label(event):
    if event.start_time is None or event.end_time is None:
        return ""
    return (
        f' <small>{event.start_time.strftime("%H:%M")} - '
        f'{event.end_time.strftime("%H:%M")}</small>'
    )


class Calendar(HTMLCalendar):
    def __init__(self, current_user=None, year=None, month=None):
        self.year = year
        self.month = month
        self.current_user = current_user
        super().__init__()

    def formatmonthname(self, year, month, withyear=True):
        month_name = date_format(date(year, month, 1), "F")
        if withyear:
            month_name = f"{month_name} {year}"
        return format_html(
            '<tr><th colspan="7" class="month">{}</th></tr>',
            month_name,
        )

    # formats a day as a td
    # filter events by day
    def formatday(self, day, events):
        events_per_day = events.filter(date__day=day)
        d = ''
        event_found = False
        for event in events_per_day:
            if event.user == self.current_user:
                event_found = True
                if event.is_available:
                    label = _("Available") + (_(" (if needed)") if event.is_if_needed else "")
                    d += (
                        f'<li> <a href="toggle_if_needed?event_id={event.id}'
                        f'&month={self.year:04d}-{self.month:02d}">{label}</a> </li>'
                    )
                else:
                    rep = "(R)" if event.is_replaceable else ""
                    d += (
                        f'<li> <a href="toggle_replacement?event_id={event.id}'
                        f'&month={self.year:04d}-{self.month:02d}">'
                        f'{event.tasks}{event_time_label(event)} {rep}</a> </li>'
                    )
        if day == 0:
            return '<td></td>'
        if not event_found:
            # whole cell is clickable to create a standard availability
            return (
                f"<td class='free-day' onclick=\"createAvailableEvent('{day}-{self.month}-{self.year}')\">"
                f"<span class='date'>{day}</span><ul> {d} </ul></td>"
            )
        return f"<td><span class='date'>{day}</span><ul> {d} </ul></td>"

    # formats a week as a tr
    def formatweek(self, theweek, events):
        week = ''
        for d, weekday in theweek:
            week += self.formatday(d, events)
        return f'<tr> {week} </tr>'

    # formats a month as a table
    # filter events by year and month
    def formatmonth(self, withyear=True):
        events = Event.objects.filter(date__year=self.year, date__month=self.month)

        cal = '<table border="0" cellpadding="0" cellspacing="0" class="calendar">\n'
        cal += f'{self.formatmonthname(self.year, self.month, withyear=withyear)}\n'
        cal += f'{self.formatweekheader()}\n'
        for week in self.monthdays2calendar(self.year, self.month):
            cal += f'{self.formatweek(week, events)}\n'
        cal += '</table>'
        return cal

class GlobalCalendar(Calendar):
    def __init__(self):
        super().__init__()

    def formatday(self, day, events, user_id):
        events_per_day = events.filter(date__day=day, user__id=user_id)
        d = ''
        if len(events_per_day) != 0:
            for event in events_per_day:
                if event.is_available:
                    label = _("Available") + (_(" (if needed)") if event.is_if_needed else "")
                    d += f'<li> {label} </li>'
                else:
                    d += f'<li> {event.tasks}{event_time_label(event)} </li>'
        return f'<td style="height:30px;"><ul> {d} </ul></td>'

    def weekheader(self, theweek, role_counts=None):
        w = '<tr><th>' + _("User") + '</th>'
        booking_totals = {
            row["date"]: row
            for row in Booking.objects.filter(
                date__range=(theweek[0], theweek[-1])
            )
            .values("date")
            .annotate(
                booking_count=Count("pk"),
                people_count=Sum(
                    F("nbr_adult")
                    + F("nbr_child")
                    + Coalesce(F("nbr_wheelchair"), Value(0))
                ),
            )
        }
        for day in theweek:
            totals = booking_totals.get(
                day,
                {"booking_count": 0, "people_count": 0},
            )
            w += (
                f'<th>{day.strftime("%Y-%m-%d")}<br>'
                f'<small>' + _('Bookings: %(count)s') % {'count': totals['booking_count']} + '<br>'
                + _('Expected people: %(count)s') % {'count': totals['people_count']}
            )
            if role_counts is not None:
                w += ''.join(
                    f'<br>{escape(group)}: {role_counts.get(day, {}).get(group, 0)}'
                    for group in role_counts["groups"]
                )
            w += '</small></th>'
        w += '</tr>'
        return w

    # formats a week as a tr
    def formatweek(self, theweek):
        events = Event.objects.filter(date__gte=theweek[0], date__lte=theweek[6])
        week = '<table border="0" cellpadding="0" cellspacing="0" class="calendar">\n'
        week += self.weekheader(theweek)
        users = {}
        for event in events:
            if event.user.id not in users.keys():
                users[event.user.id] = event.user
        for uid, user in users.items():
            week += f'<tr><td style="height:30px;">{user}</td>'
            for d in theweek:
                week += self.formatday(d.day, events, uid)
            week += '</tr>'
        return week

class ReplacementCalendar(Calendar):
    def __init__(self, current_user, week_date=None):
        super().__init__(current_user)
        # anchor date of the displayed week, so actions can send the
        # user back to the same week (and not the real current one).
        # get_date_week returns a datetime when no week_date was given;
        # links need a plain YYYY-MM-DD date, so normalize it.
        if isinstance(week_date, datetime):
            week_date = week_date.date()
        self.week_date = week_date

    def formatday(self, day, events, user_id):
        events_per_day = events.filter(date__day=day, user__id=user_id)
        d = ''
        if len(events_per_day) != 0:
            for event in events_per_day:
                pending = ReplacementRequest.objects.filter(
                    event=event, status=ReplacementRequest.Status.PENDING
                ).first()
                if pending:
                    # waiting for HR validation: not takeable anymore
                    d += (
                        f'<li> {event.tasks} '
                        f'{event_time_label(event)}'
                        + _('(requested by %(user)s)') % {'user': pending.replacement_user}
                        + '</li>'
                    )
                elif Event.objects.filter(
                    user=self.current_user,
                    date__date=timezone.localtime(event.date).date(),
                    is_available=False,
                ).exists():
                    d += (
                        f'<li> {event.tasks} '
                        + _('(already assigned)') + '</li>'
                    )
                elif Authorizations.objects.filter(user_id=self.current_user, task_id=event.tasks_id).exists():
                    link = f"replacements/replace?event_id={event.id}"
                    if self.week_date:
                        link += f"&week_date={self.week_date}"
                    d += (
                        f'<li>  <a href="{link}">{event.tasks}'
                        f'{event_time_label(event)}</a></li>'
                    )
                else:
                    d += f'<li> {event.tasks}{event_time_label(event)} </li>'
        return f'<td class="day"><ul> {d} </ul></td>'

    def weekheader(self, theweek):
        w = '<tr><th>' + _("User") + '</th>'
        for day in theweek:
            w += f'<th>{day.strftime("%Y-%m-%d")}</th>'
        w += '</tr>'
        return w

    # formats a week as a tr
    def formatweek(self, theweek):
        # exclude the current user's own row: nobody can replace
        # themselves, so their slots are irrelevant noise here
        events = Event.objects.filter(
            date__gte=theweek[0],
            date__lte=theweek[6],
            is_replaceable=True,
        ).exclude(user=self.current_user)
        week = '<table border="0" cellpadding="0" cellspacing="0" class="calendar replacements">\n'
        week += self.weekheader(theweek)
        users = {}
        for event in events:
            if event.user.id not in users.keys():
                users[event.user.id] = event.user
        for uid, user in users.items():
            week += f'<tr><td class="user-label">{user}</td>'
            for d in theweek:
                week += self.formatday(d.day, events, uid)
            week += '</tr>'
        return week

class PlanningCalendar(GlobalCalendar):
    def __init__(self):
        super().__init__()

    @staticmethod
    def planning_filters(request):
        return {
            name: request.GET.get(name, "")
            for name in (
                "filter_user",
                "filter_task",
                "filter_role_group",
                "filter_day",
            )
        }

    @staticmethod
    def eligible_users_for_task(events, task_id):
        assigned_users = set(
            events.filter(is_available=False, tasks_id=task_id)
            .values_list("user_id", flat=True)
        )
        available_users = set(
            events.filter(is_available=True).values_list("user_id", flat=True)
        )
        available_authorized_users = set(
            Authorizations.objects.filter(
                task_id=task_id,
                user_id__in=available_users,
            ).values_list("user_id", flat=True)
        )
        eligible_users = assigned_users | available_authorized_users

        if Tasks.objects.filter(pk=task_id, counts_independently=True).exists():
            working_users = set(
                events.filter(is_available=False).values_list("user_id", flat=True)
            )
            independently_authorized_users = set(
                Authorizations.objects.filter(
                    task_id=task_id,
                    user_id__in=working_users,
                ).values_list("user_id", flat=True)
            )
            eligible_users |= independently_authorized_users
        return eligible_users

    @staticmethod
    def eligible_users_for_role_group(events, role_group):
        group_task_ids = set(
            Tasks.objects.filter(role_group=role_group)
            .values_list("id", flat=True)
        )
        independent_task_ids = set(
            Tasks.objects.filter(
                role_group=role_group,
                counts_independently=True,
            ).values_list("id", flat=True)
        )
        assigned_users = set(
            events.filter(
                is_available=False,
                tasks__role_group=role_group,
            ).values_list("user_id", flat=True)
        )
        working_users = set(
            events.filter(is_available=False).values_list("user_id", flat=True)
        )
        independently_authorized_users = set(
            Authorizations.objects.filter(
                task_id__in=independent_task_ids,
                user_id__in=working_users,
            ).values_list("user_id", flat=True)
        )
        available_users = set(
            events.filter(is_available=True).values_list("user_id", flat=True)
        )
        available_authorized_users = set(
            Authorizations.objects.filter(
                task_id__in=group_task_ids,
                user_id__in=available_users,
            ).values_list("user_id", flat=True)
        )
        return (
            assigned_users
            | independently_authorized_users
            | available_authorized_users
        )

    def define_form(self, event_id, request):
        user = CustomUser.objects.get(id=Event.objects.get(id=event_id).user_id)
        auths = Authorizations.objects.all().filter(user=user)
        week_date = request.GET.get('week_date')
        selected_task_id = request.GET.get('task')
        context = {
            'event_id': event_id,
            'week_date': week_date,
            'selected_task': selected_task_id,
            'planning_filters': self.planning_filters(request),
            'planning_quick_assign': request.GET.get("quick_assign", ""),
            'start_time': request.GET.get("start_time", ""),
            'end_time': request.GET.get("end_time", ""),
        }
        if selected_task_id:
            # A task is chosen in the header: replace the dropdown with a
            # one-click quick-assign box for that task.
            for auth in auths:
                if str(auth.task_id) == selected_task_id:
                    context['task'] = Tasks.objects.get(id=auth.task_id)
                    return render_to_string(
                        "cal/quick_assign.html", context, request=request
                    )
            # Selected task is not among the user's authorized tasks
            return '---'
        return '---'

    @staticmethod
    def event_detail_button(event):
        if event.is_available:
            label = _("Available")
            if event.is_if_needed:
                label += _(" (if needed)")
        else:
            label = str(event.tasks)
        if event.start_time and event.end_time:
            label = format_html(
                "{} <small>{} - {}</small>",
                label,
                event.start_time.strftime("%H:%M"),
                event.end_time.strftime("%H:%M"),
            )
        return format_html(
            '<button type="button" class="btn btn-link p-0 planning-event-detail" '
            'data-bs-toggle="modal" data-bs-target="#planningEventModal" '
            'data-event-id="{}" data-user-id="{}" data-event-date="{}" '
            'data-user-name="{}" '
            'data-start-time="{}" data-end-time="{}" data-task-id="{}" '
            'data-is-available="{}">{}</button>',
            event.pk,
            event.user_id,
            timezone.localtime(event.date).date().isoformat(),
            str(event.user),
            event.start_time.strftime("%H:%M") if event.start_time else "",
            event.end_time.strftime("%H:%M") if event.end_time else "",
            event.tasks_id or "",
            "true" if event.is_available else "false",
            label,
        )

    @staticmethod
    def remove_form(event_id, request):
        context = {
            "event_id": event_id,
            "week_date": request.GET.get("week_date"),
            "task": request.GET.get("task"),
            "planning_filters": PlanningCalendar.planning_filters(request),
            "quick_assign": request.GET.get("quick_assign", ""),
            "start_time": request.GET.get("start_time", ""),
            "end_time": request.GET.get("end_time", ""),
        }
        return render_to_string(
            "cal/remove_planning_day.html",
            context,
            request=request,
        )

    def formatday(self, day, events, user_id, request):
        events_per_day = events.filter(date__day=day, user__id=user_id)
        d = ''
        pre = ''
        quick_assign = request.GET.get("quick_assign") == "1"
        if len(events_per_day) != 0:
            for event in events_per_day:
                if quick_assign and not event.is_available:
                    pre += self.remove_form(event.id, request)
                if not quick_assign:
                    d += f'<li>{self.event_detail_button(event)}</li>'
                elif event.is_available:
                    if event.is_if_needed:
                        d += '<li class="if-needed-info">' + _("If needed") + ' </li>'
                    rendered = self.define_form(event.id, request)
                    if '<form' in rendered:
                        # a quick-assign button renders outside the ul,
                        # otherwise its text overflows the button
                        pre += rendered
                    else:
                        d += rendered
                else:
                    d += f'<li> {event.tasks}{event_time_label(event)} </li>'
        return f'<td style="height:30px;">{pre}<ul> {d} </ul></td>'

    @staticmethod
    def user_stats(user, month_date):
        """
        Return "(assigned days)/(bookable days)" for the calendar month
        of month_date, where bookable days are days with an availability
        (standard or if needed) or an assigned task.
        """
        assigned = 0
        bookable = 0
        events = Event.objects.filter(
            user=user,
            date__year=month_date.year,
            date__month=month_date.month,
        )
        for event in events:
            bookable += 1
            if not event.is_available:
                assigned += 1
        if bookable == 0:
            return ""
        return f"{assigned}/{bookable}"

    def formatweek(self, theweek, request):
        events = Event.objects.filter(
            date__gte=theweek[0],
            date__lt=theweek[-1] + timedelta(days=1),
        ).select_related("user", "tasks")
        role_groups = sorted(set(Tasks.objects.values_list("role_group", flat=True)))
        role_users = {day: {} for day in theweek}
        assigned_user_ids = set()
        for event in events:
            if not event.is_available and event.tasks_id:
                day = timezone.localtime(event.date).date()
                group = event.tasks.role_group or "Other"
                if day in role_users:
                    role_users[day].setdefault(group, set()).add(event.user_id)
                    assigned_user_ids.add(event.user_id)

        independent_groups_by_user = {}
        if assigned_user_ids:
            independent_authorizations = Authorizations.objects.filter(
                user_id__in=assigned_user_ids,
                task__counts_independently=True,
            ).values_list("user_id", "task__role_group")
            for user_id, group in independent_authorizations:
                independent_groups_by_user.setdefault(user_id, set()).add(group)

        for event in events:
            if not event.is_available and event.tasks_id:
                day = timezone.localtime(event.date).date()
                if day in role_users:
                    for group in independent_groups_by_user.get(event.user_id, ()):
                        role_users[day].setdefault(group, set()).add(event.user_id)

        role_counts = {"groups": role_groups}
        for day in theweek:
            role_counts[day] = {
                group: len(role_users[day].get(group, set()))
                for group in role_groups
            }

        filter_sets = []
        filter_user = request.GET.get("filter_user", "")
        if filter_user:
            if filter_user.isdigit():
                filter_sets.append({int(filter_user)})
            else:
                filter_sets.append(set())

        filter_task = request.GET.get("filter_task", "")
        if filter_task:
            if filter_task.isdigit():
                filter_sets.append(
                    self.eligible_users_for_task(events, int(filter_task))
                )
            else:
                filter_sets.append(set())

        filter_role_group = request.GET.get("filter_role_group", "")
        if filter_role_group:
            filter_sets.append(
                self.eligible_users_for_role_group(events, filter_role_group)
            )

        if filter_sets:
            visible_user_ids = set.intersection(*filter_sets)
            display_events = events.filter(user_id__in=visible_user_ids)
        else:
            display_events = events

        filter_day = request.GET.get("filter_day", "")
        if filter_day in {str(day) for day in range(7)}:
            visible_days = [
                day for day in theweek if str(day.weekday()) == filter_day
            ]
        else:
            visible_days = theweek

        week = '<table border="0" cellpadding="0" cellspacing="0" class="calendar">\n'
        week += self.weekheader(visible_days, role_counts)
        users = {}
        for event in display_events:
            if event.user.id not in users.keys():
                users[event.user.id] = event.user
        for uid, user in users.items():
            stats = self.user_stats(user, theweek[0])
            name_cell = f"{user}"
            if stats:
                name_cell += f' <span class="user-stats">({stats})</span>'
            week += f'<tr><td style="height:30px;">{name_cell}</td>'
            for d in visible_days:
                week += self.formatday(d.day, display_events, uid, request)
            week += '</tr>'
        return week

class BookingsCalendar(HTMLCalendar):
    def __init__(self, year=None, month=None):
        self.year = year
        self.month = month
        super().__init__()

    def formatmonthname(self, year, month, withyear=True):
        month_name = date_format(date(year, month, 1), "F")
        if withyear:
            month_name = f"{month_name} {year}"
        return format_html(
            '<tr><th colspan="7" class="month">{}</th></tr>',
            month_name,
        )

    # formats a day as a td
    # filter bookings by day
    def formatday(self, day, bookings):
        bookings_per_day = bookings.filter(date__day=day)
        d = ''
        for booking in bookings_per_day:
            if booking.is_cancelled:
                entry_style = (
                    "background-color: #e0e0e0; color: #666666; "
                    "text-decoration: line-through;"
                )
            elif booking.booking_type and booking.booking_type.color:
                # Color code per booking type as entry background (issue #36).
                color = booking.booking_type.color
                entry_style = f'background-color: {color};'
            else:
                entry_style = 'background-color: #eeeeee;'
            rep = ''
            if booking.date_report:
                rep = ' (' + _('report: %(date)s') % {'date': booking.date_report} + ')'
            status = " (" + _("cancelled") + ")" if booking.is_cancelled else ""
            d += (
                f'<li>'
                f'<a class="booking-entry" href="bookings/{booking.id}" '
                f'style="{entry_style}">'
                f' {booking.booking_name} ({booking.hour_start} -> {booking.hour_end})'
                f'{rep}{status}'
                f'</a></li>'
            )
        if day != 0:
            date_link = (
                f"<a href='bookings/day/"
                f"{self.year:04d}-{self.month:02d}-{day:02d}'>"
                f"<span class='date'>{day}</span></a>"
            )
            return f"<td>{date_link}<ul> {d} </ul></td>"
        return '<td></td>'

    # formats a week as a tr
    def formatweek(self, theweek, bookings):
        week = ''
        for d, weekday in theweek:
            week += self.formatday(d, bookings)
        return f'<tr> {week} </tr>'

    # formats a month as a table
    # filter bookings by year and month
    def formatmonth(self, withyear=True):
        bookings = Booking.objects.filter(date__year=self.year, date__month=self.month)

        cal = '<table border="0" cellpadding="0" cellspacing="0" class="calendar bookings">\n'
        cal += f'{self.formatmonthname(self.year, self.month, withyear=withyear)}\n'
        cal += f'{self.formatweekheader()}\n'
        for week in self.monthdays2calendar(self.year, self.month):
            cal += f'{self.formatweek(week, bookings)}\n'
        cal += '</table>'
        return cal