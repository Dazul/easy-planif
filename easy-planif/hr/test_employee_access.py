from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from accounts.models import CustomUser
from hr.models import Employee
from tasks.models import Tasks


def get_perm(codename, app="tasks"):
    return Permission.objects.get(content_type__app_label=app, codename=codename)


class EmployeeAccessViewTest(TestCase):
    """Per-employee access page: access flags + task authorizations,
    managed by HR staff without the Django admin. Flags are
    independent checkboxes (reservation / formateur / admin)."""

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
        self.assertContains(response, "Admin")
        self.assertContains(response, ">A</label>")
        self.assertContains(response, ">B</label>")

    def test_employee_list_links_to_access_page(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("hr:employee_list"))
        self.assertContains(response, self.url())

    # --- access flag changes (independent checkboxes) ---

    def post_flags(self, *flags, **extra):
        self.client.force_login(self.staff)
        return self.client.post(
            self.url(), {"access_flags": list(flags), **extra}
        )

    def test_promote_to_formateur(self):
        response = self.post_flags("formateur")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_staff)
        self.assertTrue(self.target_user.has_perm("tasks.Trainer"))
        self.assertFalse(self.target_user.has_perm("cal.bookings_view"))
        self.assertFalse(self.target_user.has_perm("cal.bookings_manager"))
        self.assertFalse(self.target_user.has_perm("cal.assign_task"))

    def test_promote_to_reservation(self):
        response = self.post_flags("reservation")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_staff)
        self.assertTrue(self.target_user.has_perm("cal.bookings_view"))
        self.assertTrue(self.target_user.has_perm("cal.bookings_manager"))
        self.assertFalse(self.target_user.has_perm("tasks.Trainer"))
        self.assertFalse(self.target_user.has_perm("cal.assign_task"))

    def test_flags_combine(self):
        """Reservation and formateur are not mutually exclusive."""
        response = self.post_flags("reservation", "formateur")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_staff)
        self.assertTrue(self.target_user.has_perm("tasks.Trainer"))
        self.assertTrue(self.target_user.has_perm("cal.bookings_view"))
        self.assertTrue(self.target_user.has_perm("cal.bookings_manager"))
        self.assertFalse(self.target_user.has_perm("cal.assign_task"))

    def test_promote_to_admin(self):
        response = self.post_flags("admin")
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertTrue(self.target_user.is_staff)
        self.assertTrue(self.target_user.has_perm("tasks.Trainer"))
        self.assertTrue(self.target_user.has_perm("cal.assign_task"))

    def test_demote_strips_everything(self):
        # start from admin
        self.post_flags("admin")
        response = self.post_flags()
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_staff)
        for perm in ("tasks.Trainer", "cal.bookings_view", "cal.bookings_manager"):
            self.assertFalse(self.target_user.has_perm(perm))
        # page reflects the derived flags: no checkbox is checked
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        html = response.content.decode()
        import re

        self.assertIsNone(
            re.search(r'<input[^>]*type="checkbox"[^>]*checked', html, re.S),
            "no checkbox should be checked after demotion",
        )

    # --- self-protection ---

    def test_staff_cannot_change_own_flags(self):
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
        response = self.client.post(url, {"access_flags": []})
        self.assertEqual(response.status_code, 403)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_staff)

    def test_own_access_change_returns_explicit_403_page(self):
        Employee.objects.create(
            user=self.staff, employee_number="E-staff",
            hourly_rate=20, hired_on="2020-01-01",
        )
        url = reverse(
            "hr:employee_access",
            args=[Employee.objects.get(user=self.staff).pk],
        )
        self.client.force_login(self.staff)
        response = self.client.post(url, {"access_flags": []})
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response,
            "You cannot change your own access level.",
            status_code=403,
        )
        self.assertContains(response, "Permission denied", status_code=403)

    def test_superuser_protected(self):
        superuser = CustomUser.objects.create_superuser(
            username="root", password="secret"
        )
        Employee.objects.create(
            user=superuser, employee_number="E-root",
            hourly_rate=0, hired_on="2020-01-01",
        )
        url = reverse(
            "hr:employee_access", args=[Employee.objects.get(user=superuser).pk]
        )
        self.client.force_login(self.staff)
        response = self.client.post(url, {"access_flags": []})
        self.assertEqual(response.status_code, 403)
        superuser.refresh_from_db()
        self.assertTrue(superuser.is_superuser)

    def test_unknown_flag_rejected(self):
        response = self.post_flags("boss")
        self.assertEqual(response.status_code, 403)

    def test_derived_flags_displayed(self):
        # grant bookings perms directly; the page must check reservation
        self.target_user.user_permissions.add(
            get_perm("bookings_view", app="cal")
        )
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        html = response.content.decode()
        import re

        m = re.search(
            r'id="flag-reservation"[^>]*value="reservation"[^>]*checked',
            html,
            re.S,
        )
        self.assertIsNotNone(m, "reservation checkbox should be checked")
        self.assertIsNone(
            re.search(r'id="flag-formateur"[^>]*checked', html, re.S),
            "formateur checkbox should not be checked",
        )

    # --- authorizations editing ---

    def test_authorization_checkboxes_toggle_rows(self):
        response = self.post_flags(tasks=[str(self.task_a.pk)])
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        ids = set(self.target_user.authorizations_set.values_list("task_id", flat=True))
        self.assertEqual(ids, {self.task_a.pk})

        # swap to task B
        self.post_flags(tasks=[str(self.task_b.pk)])
        ids = set(self.target_user.authorizations_set.values_list("task_id", flat=True))
        self.assertEqual(ids, {self.task_b.pk})

        # unchecked all -> nothing left
        self.post_flags()
        self.assertEqual(self.target_user.authorizations_set.count(), 0)

    def test_invalid_task_ids_ignored(self):
        self.post_flags(tasks=["not-a-number", "99999"])
        self.assertEqual(self.target_user.authorizations_set.count(), 0)

    def test_authorization_visible_on_page_when_granted(self):
        from tasks.models import Authorizations

        Authorizations.objects.create(user=self.target_user, task=self.task_a)
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        self.assertContains(response, f'task-{self.task_a.pk}')
