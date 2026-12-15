from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CustomUser


class CustomUserStrTest(TestCase):
    def test_str_returns_username(self):
        user = CustomUser.objects.create_user(username="alice")
        self.assertEqual(str(user), "alice")


class UsersViewTest(TestCase):
    def setUp(self):
        CustomUser.objects.create_user(username="plain", password="secret")
        self.staff = CustomUser.objects.create_user(
            username="staff", password="secret", is_staff=True
        )

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse("users"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_non_staff_forbidden(self):
        plain = CustomUser.objects.get(username="plain")
        self.client.force_login(plain)
        response = self.client.get(reverse("users"))
        self.assertEqual(response.status_code, 403)

    def test_staff_can_list_users(self):
        plain = CustomUser.objects.get(username="plain")
        plain.email = "plain@example.com"
        plain.save(update_fields=["email"])
        self.client.force_login(self.staff)
        response = self.client.get(reverse("users"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "plain")
        self.assertContains(response, "staff")
        self.assertContains(response, "Send password reset")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_staff_can_send_a_password_reset_email_for_a_user(self):
        user = CustomUser.objects.create_user(
            username="reset-target",
            email="reset-target@example.com",
            password="initial-password",
        )
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("user_password_reset", kwargs={"user_id": user.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("reset-target@example.com", mail.outbox[0].to)
        self.assertIn("/accounts/reset/", mail.outbox[0].body)

    def test_staff_cannot_send_reset_without_user_email(self):
        user = CustomUser.objects.create_user(
            username="no-reset-email",
            password="initial-password",
        )
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("user_password_reset", kwargs={"user_id": user.pk}),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "does not have an email address")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_flow_changes_password(self):
        user = CustomUser.objects.create_user(
            username="forgot-password",
            email="forgot@example.com",
            password="initial-password",
            must_change_password=True,
        )

        response = self.client.post(
            reverse("password_reset"),
            {"email": "forgot@example.com"},
        )

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        import re
        reset_url = next(
            line for line in mail.outbox[0].body.splitlines()
            if re.match(r"^https?://", line.strip())
        )
        response = self.client.get(reset_url, follow=True)
        self.assertEqual(response.status_code, 200)
        reset_url = response.request["PATH_INFO"]
        response = self.client.post(
            reset_url,
            {
                "new_password1": "New-secure-password-456",
                "new_password2": "New-secure-password-456",
            },
        )

        self.assertRedirects(response, reverse("password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password("New-secure-password-456"))
        self.assertFalse(user.must_change_password)

    def test_password_reset_does_not_disclose_unknown_email(self):
        response = self.client.post(
            reverse("password_reset"),
            {"email": "unknown@example.com"},
        )

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertContains(
            self.client.get(reverse("password_reset_done")),
            "If an active account uses that email address",
        )
from io import BytesIO
import os
import tempfile
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils.translation import override
from django.urls import reverse
from PIL import Image

from hr.models import Employee

from .models import CustomUser, SiteSettings


class UserEmployeeCreationViewTest(TestCase):
    def setUp(self):
        self.staff = CustomUser.objects.create_user(
            username="setup-admin",
            password="password",
            is_staff=True,
        )

    def test_employee_fields_use_french_labels(self):
        from .forms import UserEmployeeCreationForm

        with override("fr"):
            form = UserEmployeeCreationForm()
            self.assertEqual(form["employee_number"].label, "Numéro d'employé")
            self.assertEqual(form["hourly_rate"].label, "Taux horaire")
            self.assertEqual(form["hired_on"].label, "Embauché(e) le")
            self.assertEqual(form["left_on"].label, "Parti(e) le")

    def test_staff_can_create_user_and_employee_together(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            "/users/",
            {
                "username": "new-employee",
                "email": "new@example.com",
                "first_name": "New",
                "last_name": "Employee",
                "password1": "Strong-password-123",
                "password2": "Strong-password-123",
                "employee_number": "NEW001",
                "hourly_rate": "25.50",
                "hired_on": "2026-01-05",
                "left_on": "",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, "/users/")
        user = CustomUser.objects.get(username="new-employee")
        employee = Employee.objects.get(user=user)
        self.assertEqual(employee.employee_number, "NEW001")
        self.assertEqual(employee.hired_on, date(2026, 1, 5))
        self.assertTrue(user.must_change_password)

    def test_new_employee_is_redirected_to_password_change(self):
        user = CustomUser.objects.create_user(
            username="must-change",
            password="initial-password",
            must_change_password=True,
        )
        self.client.force_login(user)

        response = self.client.get("/hr/my-payroll/")

        self.assertRedirects(
            response,
            "/accounts/password_change/",
            fetch_redirect_response=False,
        )

    def test_password_change_clears_must_change_password(self):
        user = CustomUser.objects.create_user(
            username="change-password",
            password="initial-password",
            must_change_password=True,
        )
        self.client.force_login(user)

        response = self.client.post(
            "/accounts/password_change/",
            {
                "old_password": "initial-password",
                "new_password1": "New-strong-password-123",
                "new_password2": "New-strong-password-123",
            },
        )

        self.assertRedirects(
            response,
            "/accounts/password_change/done/",
            fetch_redirect_response=False,
        )
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)

    def test_non_staff_cannot_create_user_and_employee(self):
        user = CustomUser.objects.create_user(
            username="regular-user",
            password="password",
        )
        self.client.force_login(user)

        response = self.client.post("/users/", {})

        self.assertEqual(response.status_code, 403)

    def test_duplicate_employee_number_returns_form_error(self):
        existing_user = CustomUser.objects.create_user(
            username="existing-user",
            password="test-password",
        )
        Employee.objects.create(
            user=existing_user,
            employee_number="DUP001",
            hourly_rate="25.50",
            hired_on=date(2026, 1, 5),
        )
        self.client.force_login(self.staff)

        response = self.client.post(
            "/users/",
            {
                "username": "duplicate-employee",
                "email": "duplicate@example.com",
                "password1": "Strong-password-123",
                "password2": "Strong-password-123",
                "employee_number": "DUP001",
                "hourly_rate": "25.50",
                "hired_on": "2026-01-05",
                "left_on": "",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "An employee with this number already exists.",
            status_code=400,
        )
        self.assertFalse(
            CustomUser.objects.filter(username="duplicate-employee").exists()
        )

    def test_invalid_employee_dates_return_form_error(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            "/users/",
            {
                "username": "invalid-dates",
                "email": "invalid@example.com",
                "password1": "Strong-password-123",
                "password2": "Strong-password-123",
                "employee_number": "DATE001",
                "hourly_rate": "25.50",
                "hired_on": "2026-03-01",
                "left_on": "2026-02-01",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "The end date cannot be before the hire date.",
            status_code=400,
        )
        self.assertFalse(
            CustomUser.objects.filter(username="invalid-dates").exists()
        )


class SiteSettingsAndThemeViewTests(TestCase):
    def setUp(self):
        self.staff = CustomUser.objects.create_user(
            username="site-admin",
            password="password",
            is_staff=True,
        )
        self.employee = CustomUser.objects.create_user(
            username="theme-user",
            password="password",
        )

    def test_admin_options_are_staff_only(self):
        response = self.client.get(reverse("admin_options"))
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.employee)
        response = self.client.get(reverse("admin_options"))
        self.assertEqual(response.status_code, 403)

    def test_staff_can_upload_site_logo(self):
        image_buffer = BytesIO()
        Image.new("RGBA", (1, 1)).save(image_buffer, format="PNG")
        self.client.force_login(self.staff)

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    reverse("admin_options"),
                    {
                        "logo": SimpleUploadedFile(
                            "logo.png",
                            image_buffer.getvalue(),
                            "image/png",
                        )
                    },
                    follow=True,
                )

                self.assertEqual(response.status_code, 200)
                site_settings = SiteSettings.objects.get()
                self.assertTrue(site_settings.logo.name.startswith("site-logo/"))
                self.assertTrue(os.path.isfile(site_settings.logo.path))
                self.assertContains(response, site_settings.logo.url)

    def test_admin_rejects_non_image_logo(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            reverse("admin_options"),
            {
                "logo": SimpleUploadedFile(
                    "logo.png",
                    b"not an image",
                    "image/png",
                )
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Upload a valid image", status_code=400)
        self.assertFalse(SiteSettings.objects.filter(logo__gt="").exists())

    def test_employee_can_save_theme_and_return_to_current_page(self):
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("set_theme_preference"),
            {"theme": "dark", "next": "/calendar/"},
        )

        self.assertRedirects(response, "/calendar/", fetch_redirect_response=False)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.theme_preference, "dark")

    def test_dark_theme_is_set_on_document_before_application_styles(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            reverse("set_theme_preference"),
            {"theme": "dark", "next": reverse("admin_options")},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-theme="dark"')
        self.assertContains(response, 'data-bs-theme="dark"')
        self.assertContains(response, 'href="/static/css/styles.css?v=white-logo-background"')
        self.assertContains(
            response,
            'class="navbar navbar-expand-lg app-navbar text-bg-dark rounded-4 shadow"',
        )
        self.assertContains(
            response,
            "navbar-nav flex-row flex-nowrap app-navbar__links "
            "bg-white bg-opacity-10 rounded-3",
        )
        response_html = response.content.decode()
        self.assertLess(
            response_html.index("app-brand"),
            response_html.index("app-navbar__links"),
        )
        self.assertLess(
            response_html.index("app-navbar__links"),
            response_html.index("app-navbar__account"),
        )
        self.assertNotIn(
            "<svg",
            response_html[response_html.index("app-navbar__account"):],
        )
        self.assertIn(
            'class="nav-link app-nav-link app-menu-item text-white theme-toggle"',
            response_html,
        )
        self.assertIn('class="nav-link app-nav-link app-menu-item text-white"', response_html)
        self.assertIn(
            'class="nav-link app-nav-link app-menu-item text-white app-action-button"',
            response_html,
        )
        self.assertLess(
            response_html.index("bootstrap.min.css"),
            response_html.index("css/styles.css"),
        )

    def test_theme_change_rejects_invalid_values_and_external_redirects(self):
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("set_theme_preference"),
            {"theme": "system", "next": "/calendar/"},
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            reverse("set_theme_preference"),
            {"theme": "light", "next": "https://example.com/"},
        )
        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
