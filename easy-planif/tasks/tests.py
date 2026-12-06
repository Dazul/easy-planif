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

    def test_trainer_sees_add_authorization_form(self):
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("tasks:addAuthorization"))
        self.assertEqual(response.status_code, 200)

    def test_plain_user_forbidden(self):
        plain = CustomUser.objects.create_user(username="plain", password="secret")
        self.client.force_login(plain)
        response = self.client.get(reverse("tasks:authorizations"))
        self.assertEqual(response.status_code, 403)
