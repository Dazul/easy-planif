from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from accounts.models import CustomUser
from django.db import IntegrityError

from .models import Tasks, Authorizations, CommentType, Comment

class TasksTest(TestCase):
    def setUp(self):
        Tasks.objects.create(task_name="T1")
        Tasks.objects.create(task_name="T2")

    def test_tasks(self):
        t1 = Tasks.objects.get(task_name="T1")
        t2 = Tasks.objects.get(task_name="T2")
        self.assertEqual(t1.task_name, "T1")
        self.assertEqual(t2.task_name, "T2")


class TaskRoleGroupManagementTest(TestCase):
    def setUp(self):
        self.staff = CustomUser.objects.create_user(
            username="staff", password="secret", is_staff=True
        )
        self.task = Tasks.objects.create(task_name="Base")
        self.client.force_login(self.staff)

    def test_staff_can_assign_role_group_when_creating_task(self):
        response = self.client.post(
            reverse("tasks:add_task"),
            {"task_name": "Rack", "role_group": "Drivers"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Tasks.objects.filter(task_name="Rack", role_group="Drivers").exists()
        )

    def test_staff_can_change_role_group_for_existing_task(self):
        response = self.client.post(
            reverse("tasks:edit_task", args=[self.task.pk]),
            {
                "task_name": "Base",
                "role_group": "Drivers",
                "counts_independently": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.task.refresh_from_db()
        self.assertEqual(self.task.role_group, "Drivers")
        self.assertTrue(self.task.counts_independently)


class AuthorizationsTest(TestCase):
    def setUp(self):
        CustomUser.objects.create_superuser(username='u1', email='', password='')
        Tasks.objects.create(task_name="T1")
        u1 = CustomUser.objects.get(username='u1')
        t1 = Tasks.objects.get(task_name="T1")
        Authorizations.objects.create(user=u1, task=t1)

    def test_authorization(self):
        u1 = CustomUser.objects.get(username='u1')
        t1 = Tasks.objects.get(task_name="T1")
        with self.assertRaises(Exception) as context:
            Authorizations.objects.create(user=u1, task=t1)
        self.assertTrue(isinstance(context.exception, IntegrityError))

class TrainerViewsTest(TestCase):
    """The tasks views require the tasks.Trainer permission (the
    permission_required strings previously used the wrong app label
    'task', so only superusers could pass)."""

    def setUp(self):
        self.trainer = CustomUser.objects.create_user(
            username="trainer", password="secret"
        )
        trainer_perm = Permission.objects.get(
            codename="Trainer", content_type__model="authorizations"
        )
        self.trainer.user_permissions.add(trainer_perm)
        self.task = Tasks.objects.create(task_name="T1")

    def test_trainer_can_list_authorizations(self):
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:authorizations"))
        self.assertEqual(response.status_code, 200)

    def _make_employee(self, user, number):
        from hr.models import Employee

        return Employee.objects.create(
            user=user,
            employee_number=number,
            hourly_rate=20,
            hired_on="2020-01-01",
        )

    def test_authorization_list_shows_employees_with_counts(self):
        employee = self._make_employee(self.trainer, "E1")
        other = CustomUser.objects.create_user(username="other", password="secret")
        self._make_employee(other, "E2")
        Authorizations.objects.create(user=other, task=self.task)

        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:authorizations"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "other")
        self.assertContains(response, "1 task")
        self.assertContains(response, "0 tasks")

    def test_authorization_list_filter(self):
        alice = CustomUser.objects.create_user(username="alice", password="secret")
        self._make_employee(alice, "E-alice")
        bob = CustomUser.objects.create_user(username="bob", password="secret")
        self._make_employee(bob, "E-bob")

        self.client.force_login(self.trainer)
        response = self.client.get(
            reverse("tasks:authorizations"), {"q": "alice"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "alice")
        self.assertNotContains(response, "bob")

    def test_employee_authorization_page_saves_checkboxes(self):
        employee = self._make_employee(self.trainer, "E1")
        task_b = Tasks.objects.create(task_name="T2")
        url = reverse("tasks:employee_authorizations", args=[employee.pk])

        self.client.force_login(self.trainer)
        response = self.client.post(url, {"tasks": [str(self.task.pk)]})
        self.assertRedirects(
            response, url, fetch_redirect_response=False
        )
        ids = set(self.trainer.authorizations_set.values_list("task_id", flat=True))
        self.assertEqual(ids, {self.task.pk})

        # swap task, then clear everything
        self.client.post(url, {"tasks": [str(task_b.pk)]})
        ids = set(self.trainer.authorizations_set.values_list("task_id", flat=True))
        self.assertEqual(ids, {task_b.pk})
        self.client.post(url, {})
        self.assertEqual(self.trainer.authorizations_set.count(), 0)

    def test_employee_authorization_invalid_ids_ignored(self):
        employee = self._make_employee(self.trainer, "E1")
        url = reverse("tasks:employee_authorizations", args=[employee.pk])
        self.client.force_login(self.trainer)
        self.client.post(url, {"tasks": ["abc", "99999"]})
        self.assertEqual(self.trainer.authorizations_set.count(), 0)

    def test_trainer_sees_add_authorization_form(self):
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:addAuthorization"))
        self.assertEqual(response.status_code, 200)

    def test_plain_user_forbidden(self):
        plain = CustomUser.objects.create_user(username="plain", password="secret")
        self.client.force_login(plain)
        response = self.client.get(reverse("tasks:authorizations"))
        self.assertEqual(response.status_code, 403)


class CommentsViewsTest(TestCase):
    """Comments: employee list with count/filter, per-employee detail."""

    def setUp(self):
        self.trainer = CustomUser.objects.create_user(
            username="trainer", password="secret"
        )
        trainer_perm = Permission.objects.get(
            codename="Trainer", content_type__model="authorizations"
        )
        self.trainer.user_permissions.add(trainer_perm)
        from hr.models import Employee

        self.employee = Employee.objects.create(
            user=self.trainer,
            employee_number="E1",
            hourly_rate=20,
            hired_on="2020-01-01",
        )
        self.comment_type = CommentType.objects.create(comment_type="note")
        Comment.objects.create(
            employee=self.trainer,
            comment="First",
            type=self.comment_type,
            instructor=self.trainer,
        )

    def test_comments_index_lists_employees_with_counts(self):
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:comments"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1 comment")

    def test_comments_index_filter(self):
        other = CustomUser.objects.create_user(username="other", password="secret")
        Comment.objects.create(
            employee=other,
            comment="About other",
            type=self.comment_type,
            instructor=self.trainer,
        )
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:comments"), {"q": "other"})
        self.assertContains(response, "other")
        self.assertNotContains(response, self.employee.employee_number)

    def test_employee_comments_detail_newest_first(self):
        second = Comment.objects.create(
            employee=self.trainer,
            comment="Second",
            type=self.comment_type,
            instructor=self.trainer,
        )
        self.client.force_login(self.trainer)
        response = self.client.get(
            reverse("tasks:employee_comments", args=[self.employee.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "First")
        self.assertContains(response, "Second")
        # newest first
        self.assertLess(
            response.content.decode().index("Second"),
            response.content.decode().index("First"),
        )

    def test_employee_comments_empty(self):
        other = CustomUser.objects.create_user(username="someone", password="secret")
        from hr.models import Employee

        employee = Employee.objects.create(
            user=other,
            employee_number="E2",
            hourly_rate=20,
            hired_on="2020-01-01",
        )
        self.client.force_login(self.trainer)
        response = self.client.get(
            reverse("tasks:employee_comments", args=[employee.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No comments yet.")

    def test_comments_require_trainer_permission(self):
        plain = CustomUser.objects.create_user(username="plain", password="secret")
        self.client.force_login(plain)
        response = self.client.get(reverse("tasks:comments"))
        self.assertEqual(response.status_code, 403)


class AddCommentContextTest(TestCase):
    """The Add-comment page accepts ?employee=<id> to preselect the
    employee, and redirects back to their comments after saving."""

    def setUp(self):
        self.trainer = CustomUser.objects.create_user(
            username="trainer", password="secret"
        )
        trainer_perm = Permission.objects.get(
            codename="Trainer", content_type__model="authorizations"
        )
        self.trainer.user_permissions.add(trainer_perm)
        from hr.models import Employee

        self.employee = Employee.objects.create(
            user=self.trainer,
            employee_number="E1",
            hourly_rate=20,
            hired_on="2020-01-01",
        )
        self.comment_type = CommentType.objects.create(comment_type="note")
        self.url = reverse("tasks:addComment") + f"?employee={self.employee.pk}"

    def test_employee_presselected_via_get_parameter(self):
        self.client.force_login(self.trainer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'<option value="{self.employee.user.pk}" selected>',
        )

    def test_submit_redirects_back_to_employee_comments(self):
        self.client.force_login(self.trainer)
        # make sure user id != employee id to catch user/employee mix-ups
        other = CustomUser.objects.create_user(username="other", password="x")
        from hr.models import Employee

        Employee.objects.create(
            user=other, employee_number="E-other",
            hourly_rate=1, hired_on="2020-01-01",
        )
        response = self.client.post(
            reverse("tasks:addComment"),
            {
                "employee": other.pk,
                "comment": "Hello",
                "type": self.comment_type.pk,
            },
        )
        employee = Employee.objects.get(user=other)
        self.assertRedirects(
            response,
            reverse("tasks:employee_comments", args=[employee.pk]),
            fetch_redirect_response=False,
        )
        comment = Comment.objects.get()
        self.assertEqual(comment.comment, "Hello")
        self.assertEqual(comment.instructor, self.trainer)

    def test_employee_detail_has_add_comment_button(self):
        self.client.force_login(self.trainer)
        response = self.client.get(
            reverse("tasks:employee_comments", args=[self.employee.pk])
        )
        self.assertContains(
            response,
            f'{reverse("tasks:addComment")}?employee={self.employee.pk}',
        )
