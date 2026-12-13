from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.views import generic
from django.utils.safestring import mark_safe
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.db.models import Q
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.utils.translation import gettext as _
from accounts.models import CustomUser
from hr.models import Employee

from .models import Tasks, Authorizations, CommentType, Comment
from .forms import AddTaskForm, AddAuthorizationForm, AddCommentTypeForm, AddCommentForm

# Create your views here.

class TasksView(generic.ListView):
    model = Tasks
    template_name = 'tasks.html'

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied("Staff members only.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['tasks'] = Tasks.objects.order_by("role_group", "task_name")
        return context

class CommentsView(PermissionRequiredMixin, generic.View):
    """List of employees; clicking one opens their comments."""

    template_name = 'comments.html'
    permission_required = 'tasks.Trainer'
    raise_exception = True

    def get(self, request, *args, **kwargs):
        employees = (
            Employee.objects.select_related('user').order_by('user__username')
        )
        query = (request.GET.get('q') or '').strip()
        if query:
            employees = employees.filter(
                Q(user__username__icontains=query)
                | Q(user__first_name__icontains=query)
                | Q(user__last_name__icontains=query)
                | Q(employee_number__icontains=query)
            )
        context = {
            'employees': [
                {
                    'employee': e,
                    'comment_count': e.user.comment_employee.count(),
                }
                for e in employees
            ],
            'query': query,
        }
        return render(request, self.template_name, context)


class EmployeeCommentsView(PermissionRequiredMixin, generic.View):
    """All comments about one employee, newest first."""

    template_name = 'employee_comments.html'
    permission_required = 'tasks.Trainer'
    raise_exception = True

    def get(self, request, employee_id, *args, **kwargs):
        employee = get_object_or_404(
            Employee.objects.select_related('user'), pk=employee_id
        )
        comments = (
            Comment.objects.filter(employee=employee.user)
            .select_related('type', 'instructor')
            .order_by('-date', '-id')
        )
        context = {
            'employee': employee,
            'comments': comments,
        }
        return render(request, self.template_name, context)

class AuthorizationsView(PermissionRequiredMixin, generic.View):
    """List of employees; clicking one opens their task authorizations
    (matrix of a single user was unreadable with many employees)."""

    template_name = 'authorizations.html'
    permission_required = 'tasks.Trainer'
    raise_exception = True

    def get(self, request, *args, **kwargs):
        employees = (
            Employee.objects.select_related('user').order_by('user__username')
        )
        query = (request.GET.get('q') or '').strip()
        if query:
            employees = employees.filter(
                Q(user__username__icontains=query)
                | Q(user__first_name__icontains=query)
                | Q(user__last_name__icontains=query)
                | Q(employee_number__icontains=query)
            )
        context = {
            'employees': [
                {
                    'employee': e,
                    'authorization_count': e.user.authorizations_set.count(),
                }
                for e in employees
            ],
            'query': query,
        }
        return render(request, self.template_name, context)


class EmployeeAuthorizationsView(PermissionRequiredMixin, generic.View):
    """Task authorizations of a single employee, edited as checkboxes
    (same layout as the HR access page)."""

    template_name = 'employee_authorizations.html'
    permission_required = 'tasks.Trainer'
    raise_exception = True

    def get(self, request, employee_id, *args, **kwargs):
        employee = get_object_or_404(
            Employee.objects.select_related('user'), pk=employee_id
        )
        context = {
            'employee': employee,
            'all_tasks': list(Tasks.objects.order_by('task_name')),
            'authorized_task_ids': list(
                employee.user.authorizations_set.values_list('task_id', flat=True)
            ),
        }
        return render(request, self.template_name, context)

    def post(self, request, employee_id, *args, **kwargs):
        employee = get_object_or_404(
            Employee.objects.select_related('user'), pk=employee_id
        )
        user = employee.user

        selected_ids = set()
        for value in request.POST.getlist('tasks'):
            try:
                selected_ids.add(int(value))
            except ValueError:
                continue
        valid_ids = set(Tasks.objects.values_list('id', flat=True))
        selected_ids &= valid_ids

        user.authorizations_set.exclude(task_id__in=selected_ids).delete()
        for task_id in selected_ids:
            Authorizations.objects.get_or_create(user=user, task_id=task_id)
        return HttpResponseRedirect(
            reverse('tasks:employee_authorizations', args=[employee.pk])
        )

@permission_required('tasks.Trainer', raise_exception=True)
def add_authorization(request):
    if request.method == "POST":
        form = AddAuthorizationForm(request.POST)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect("/authorizations")
    else:
        form = AddAuthorizationForm()
    return render(request, "addAuthorization.html", {"form": form})

class CommentTypeView(generic.ListView):
    model = CommentType
    template_name = 'commentTypes.html'

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied("Staff members only.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        d = '<ul class="list-group">'
        for t in CommentType.objects.all():
            d += f'<li class="list-group-item"> {t.comment_type} </li>'
        d += '</ul>'
        context['comment_types'] = mark_safe(d)
        return context

@staff_member_required
def add_task(request):
    if request.method == "POST":
        form = AddTaskForm(request.POST)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect("/tasks")
    else:
        form = AddTaskForm()
    return render(request, "addTask.html", {"form": form})


@staff_member_required
def edit_task(request, pk):
    task = get_object_or_404(Tasks, pk=pk)
    if request.method == "POST":
        form = AddTaskForm(request.POST, instance=task)
        if form.is_valid():
            form.save()
            return redirect("tasks:tasks")
    else:
        form = AddTaskForm(instance=task)
    return render(
        request,
        "addTask.html",
        {
            "form": form,
            "page_title": _("Edit task"),
            "submit_label": _("Save changes"),
            "form_action": reverse("tasks:edit_task", args=[task.pk]),
        },
    )

@permission_required('tasks.Trainer', raise_exception=True)
def add_comment(request):
    employee_id = request.GET.get("employee")
    if request.method == "POST":
        form = AddCommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.instructor = request.user
            comment.save()
            # land back on the commented employee's page
            try:
                employee = Employee.objects.get(user=comment.employee)
            except Employee.DoesNotExist:
                return HttpResponseRedirect(reverse("tasks:comments"))
            return HttpResponseRedirect(
                reverse("tasks:employee_comments", args=[employee.pk])
            )
    else:
        initial = {}
        if employee_id:
            employee = get_object_or_404(Employee, pk=employee_id)
            initial["employee"] = employee.user
        form = AddCommentForm(initial=initial)
    return render(request, "addComment.html", {"form": form})

@staff_member_required
def add_comment_type(request):
    if request.method == "POST":
        form = AddCommentTypeForm(request.POST)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect("/commentTypes")
    else:
        form = AddCommentTypeForm()
    return render(request, "addCommentType.html", {"form": form})
