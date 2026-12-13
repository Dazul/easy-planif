from django.views import generic
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.translation import gettext as _
from django.contrib.auth import views as auth_views
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.auth.views import PasswordChangeView
from django.http import HttpResponseBadRequest
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic.base import TemplateView
from .forms import (
    SiteSettingsForm,
    StaffPasswordResetForm,
    ThemePreferenceForm,
    UserEmployeeCreationForm,
)
from .models import CustomUser, SiteSettings
# Create your views here.


class RequiredPasswordChangeView(PasswordChangeView):
    template_name = "registration/password_change_form.html"
    success_url = reverse_lazy("password_change_done")

    def form_valid(self, form):
        response = super().form_valid(form)
        self.request.user.must_change_password = False
        self.request.user.save(update_fields=["must_change_password"])
        return response


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    def form_valid(self, form):
        user = form.user
        response = super().form_valid(form)
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])
        return response


class RequiredPasswordChangeDoneView(TemplateView):
    template_name = "registration/password_change_done.html"

class UsersView(generic.ListView):
    model = CustomUser
    template_name = 'users.html'

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied(_("Staff members only."))
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["users"] = CustomUser.objects.all().order_by("username")
        context["user_creation_form"] = kwargs.get(
            "user_creation_form",
            UserEmployeeCreationForm(),
        )
        return context

    def post(self, request, *args, **kwargs):
        self.object_list = self.get_queryset()
        form = UserEmployeeCreationForm(request.POST)
        if form.is_valid():
            try:
                form.save()
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return redirect("users")
        context = self.get_context_data(
            object_list=self.get_queryset(),
            user_creation_form=form,
        )
        return self.render_to_response(context, status=400)


class StaffSendPasswordResetView(View):
    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied(_("Staff members only."))
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, user_id):
        user = get_object_or_404(CustomUser, pk=user_id)
        if not user.email:
            messages.error(request, _("%(username)s does not have an email address.") % {"username": user.username})
        elif not user.is_active or not user.has_usable_password():
            messages.error(
                request,
                _("A password reset email cannot be sent to %(username)s.") % {"username": user.username},
            )
        else:
            form = StaffPasswordResetForm(
                data={"email": user.email},
                user=user,
            )
            if form.is_valid():
                form.save(
                    request=request,
                    use_https=request.is_secure(),
                    extra_email_context={
                        "username": user.get_username(),
                        "protocol": "https" if request.is_secure() else "http",
                    },
                )
                messages.success(
                    request,
                    _("A password reset email was sent to %(email)s.") % {"email": user.email},
                )
            else:
                messages.error(
                    request,
                    _("A password reset email cannot be sent to %(username)s.") % {"username": user.username},
                )
        return redirect("users")


class AdminOptionsView(View):
    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied(_("Staff members only."))
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        site_settings = SiteSettings.get_solo()
        return self.render_form(SiteSettingsForm(instance=site_settings))

    def post(self, request):
        site_settings = SiteSettings.get_solo()
        form = SiteSettingsForm(
            request.POST,
            request.FILES,
            instance=site_settings,
        )
        if form.is_valid():
            form.save()
            messages.success(request, _("Site settings have been updated."))
            return redirect("admin_options")
        return self.render_form(form, status=400)

    def render_form(self, form, status=200):
        return render(
            self.request,
            "accounts/admin_options.html",
            {"form": form, "site_settings": form.instance},
            status=status,
        )


class ThemePreferenceView(View):
    http_method_names = ["post", "options"]

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def post(self, request):
        form = ThemePreferenceForm(request.POST)
        if not form.is_valid():
            return HttpResponseBadRequest(_("Invalid theme preference."))

        request.user.theme_preference = form.cleaned_data["theme"]
        request.user.save(update_fields=["theme_preference"])

        next_url = form.cleaned_data["next"]
        if not url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            next_url = reverse("home")
        return redirect(next_url)
