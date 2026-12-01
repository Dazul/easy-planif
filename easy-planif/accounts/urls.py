from django.urls import path
from . import views

urlpatterns = [
    path('users/', views.UsersView.as_view(), name="users"),
    path(
        "users/<int:user_id>/password-reset/",
        views.StaffSendPasswordResetView.as_view(),
        name="user_password_reset",
    ),
]
