from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from accounts.models import CustomUser
from django.db import IntegrityError

from .models import Tasks, Authorizations

class TasksTest(TestCase):
    def setUp(self):
        Tasks.objects.create(task_name="T1")
        Tasks.objects.create(task_name="T2")

    def test_tasks(self):
        t1 = Tasks.objects.get(task_name="T1")
        t2 = Tasks.objects.get(task_name="T2")
        self.assertEqual(t1.task_name, "T1")
        self.assertEqual(t2.task_name, "T2")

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

    def test_authorization_matrix_shows_cells_and_saves(self):
        from hr.models import Employee

        employee = Employee.objects.create(
            user=self.trainer,
            employee_number="E1",
            hourly_rate=20,
            hired_on="2020-01-01",
        )
        other = CustomUser.objects.create_user(username="other", password="secret")
        Employee.objects.create(
            user=other,
            employee_number="E2",
            hourly_rate=20,
            hired_on="2020-01-01",
        )
        Authorizations.objects.create(user=other, task=self.task)

        # GET: matrix renders one row per employee, checked cells for
        # existing authorizations
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:authorizations"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'value="{other.id}-{self.task.id}"')
        self.assertContains(response, "checked")

        # POST: re-check the full set of boxes to save
        response = self.client.post(
            reverse("tasks:authorizations"),
            {
                "authorizations": [
                    f"{employee.user.id}-{self.task.id}",
                ]
            },
        )
        self.assertRedirects(response, "/authorizations", fetch_redirect_response=False)
        self.assertEqual(
            list(
                Authorizations.objects.values_list("user_id", "task_id")
            ),
            [(employee.user.id, self.task.id)],
        )

    def test_post_clears_unchecked_boxes(self):
        from hr.models import Employee

        employee = Employee.objects.create(
            user=self.trainer,
            employee_number="E1",
            hourly_rate=20,
            hired_on="2020-01-01",
        )
        Authorizations.objects.create(user=self.trainer, task=self.task)

        self.client.force_login(self.trainer)
        response = self.client.post(reverse("tasks:authorizations"), {})
        self.assertRedirects(response, "/authorizations", fetch_redirect_response=False)
        self.assertEqual(Authorizations.objects.count(), 0)

    def test_trainer_sees_add_authorization_form(self):
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:addAuthorization"))
        self.assertEqual(response.status_code, 200)

    def test_plain_user_forbidden(self):
        plain = CustomUser.objects.create_user(username="plain", password="secret")
        self.client.force_login(plain)
        response = self.client.get(reverse("tasks:authorizations"))
        self.assertEqual(response.status_code, 403)
