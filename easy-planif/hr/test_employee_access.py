from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from accounts.models import CustomUser
from cal.models import Event
from hr.models import Employee
from tasks.models import Tasks


def get_perm(codename, app="tasks"):
    return Permission.objects.get(content_type__app_label=app, codename=codename)


class EmployeeAccessViewTest(TestCase):
    """Per-employee access page: 3-level status + task authorizations,
    managed by HR staff without the Django admin."""

    def setUp(self):
        self.staff = CustomUser.objects.create_user(
            username="staff", password="secret", is_staff=True
        )
        self.target_user = CustomUser.objects.create_user(
            username="target", password="secret"
        )
        self.employee = Employee.objects.create(
            user=self.target_user,
            employee_number="E1",
            hourly_rate=20,
            hired_on="2020-01-01",
        )
        self.task_a = Tasks.objects.create(task_name="A")
        self.task_b = Tasks.objects.create(task_name="B")

    def url(self):
        return reverse("hr:employee_access", args=[self.employee.pk])

    # --- access control ---

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_non_staff_forbidden(self):
        plain = CustomUser.objects.create_user(username="plain", password="secret")
        self.client.force_login(plain)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 403)

    def test_staff_gets_page(self):
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "target")
        self.assertContains(response, "Reservation")
        self.assertContains(response, "Formateur")
        self.assertContains(response, ">A</label>")
        self.assertContains(response, ">B</label>")

    def test_employee_list_links_to_access_page(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("hr:employee_list"))
        self.assertContains(response, self.url())

    # --- level changes ---

    def post_level(self, level, **extra):
        self.client.force_login(self.staff)
        return self.client.post(self.url(), {"access_level": level, **extra})

    def test_promote_to_formateur(self):
        response = self.post_level("formateur")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_staff)
        self.assertTrue(self.target_user.has_perm("tasks.Trainer"))
        self.assertFalse(self.target_user.has_perm("cal.bookings_view"))
        self.assertFalse(self.target_user.has_perm("cal.bookings_manager"))
        self.assertFalse(self.target_user.has_perm("cal.assign_task"))

    def test_promote_to_reservation(self):
        response = self.post_level("reservation")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_staff)
        self.assertTrue(self.target_user.has_perm("cal.bookings_view"))
        self.assertTrue(self.target_user.has_perm("cal.bookings_manager"))
        self.assertFalse(self.target_user.has_perm("tasks.Trainer"))
        self.assertFalse(self.target_user.has_perm("cal.assign_task"))

    def test_promote_to_admin(self):
        response = self.post_level("admin")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertTrue(self.target_user.is_staff)
        self.assertTrue(self.target_user.has_perm("tasks.Trainer"))
        self.assertTrue(self.target_user.has_perm("cal.assign_task"))
        self.assertTrue(self.target_user.has_perm("cal.bookings_view"))

    def test_demote_to_utilisateur_strips_everything(self):
        # start from admin
        self.post_level("admin")
        response = self.post_level("utilisateur")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_staff)
        for perm in ("tasks.Trainer", "cal.bookings_view", "cal.bookings_manager"):
            self.assertFalse(self.target_user.has_perm(perm))
        # page reflects the derived level
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        self.assertContains(response, 'id="level-utilisateur"')

    # --- self-protection ---

    def test_staff_cannot_change_own_level(self):
        # give the staff user an employee profile so the URL exists
        Employee.objects.create(
            user=self.staff, employee_number="E-staff",
            hourly_rate=20, hired_on="2020-01-01",
        )
        url = reverse(
            "hr:employee_access",
            args=[Employee.objects.get(user=self.staff).pk],
        )
        self.client.force_login(self.staff)
        response = self.client.post(url, {"access_level": "utilisateur"})
        self.assertEqual(response.status_code, 403)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_staff)

    def test_superuser_protected(self):
        superuser = CustomUser.objects.create_superuser(
            username="root", password="secret"
        )
        Employee.objects.create(
            user=superuser, employee_number="E-root",
            hourly_rate=0, hired_on="2020-01-01",
        )
        url = reverse("hr:employee_access", args=[Employee.objects.get(user=superuser).pk])
        self.client.force_login(self.staff)
        response = self.client.post(url, {"access_level": "utilisateur"})
        self.assertEqual(response.status_code, 403)
        superuser.refresh_from_db()
        self.assertTrue(superuser.is_superuser)

    def test_unknown_level_rejected(self):
        response = self.post_level("boss")
        self.assertEqual(response.status_code, 403)

    def test_derived_level_displayed(self):
        # grant bookings perms directly; the page must show the
        # reservation level as current
        self.target_user.user_permissions.add(
            Permission.objects.get(content_type__app_label="cal", codename="bookings_view")
        )
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        html = response.content.decode()
        import re

        m = re.search(
            r'id="level-reservation"[^>]*value="reservation"[^>]*checked', html
        )
        self.assertIsNotNone(m, "reservation radio should be the checked one")

    # --- authorizations editing ---

    def test_authorization_checkboxes_toggle_rows(self):
        response = self.post_level(
            "utilisateur", tasks=[str(self.task_a.pk)]
        )
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        ids = set(self.target_user.authorizations_set.values_list("task_id", flat=True))
        self.assertEqual(ids, {self.task_a.pk})

        # swap to task B
        self.post_level("utilisateur", tasks=[str(self.task_b.pk)])
        ids = set(self.target_user.authorizations_set.values_list("task_id", flat=True))
        self.assertEqual(ids, {self.task_b.pk})

        # unchecked all -> nothing left
        self.post_level("utilisateur")
        self.assertEqual(self.target_user.authorizations_set.count(), 0)

    def test_invalid_task_ids_ignored(self):
        self.post_level("utilisateur", tasks=["not-a-number", "99999"])
        self.assertEqual(self.target_user.authorizations_set.count(), 0)

    def test_authorization_visible_on_page_when_granted(self):
        from tasks.models import Authorizations

        Authorizations.objects.create(user=self.target_user, task=self.task_a)
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        self.assertContains(response, f'task-{self.task_a.pk}')
