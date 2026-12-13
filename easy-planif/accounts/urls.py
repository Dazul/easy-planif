from django.urls import path
from . import views

urlpatterns = [
    path('users/', views.UsersView.as_view(), name="users"),
    path(
        "users/<int:user_id>/password-reset/",
        views.StaffSendPasswordResetView.as_view(),
        name="user_password_reset",
    ),
    path(
        "admin-options/",
        views.AdminOptionsView.as_view(),
        name="admin_options",
    ),
    path(
        "preferences/theme/",
        views.ThemePreferenceView.as_view(),
        name="set_theme_preference",
    ),
]
