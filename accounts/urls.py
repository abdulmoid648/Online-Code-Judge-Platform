from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from accounts.forms import AccountPasswordResetForm
from accounts.views import (
    AuditedPasswordResetConfirmView,
    activate_invitation,
    admin_portal,
    dashboard,
    import_students_csv,
    login_view,
    logout_view,
    password_reset_complete,
    register,
    student_portal,
    teacher_portal,
    verify_email,
)
from siteconfig.views import platform_settings, send_test_email

app_name = "accounts"
urlpatterns = [
    path("login/", login_view, name="login"),
    path("logout/", logout_view, name="logout"),
    path("register/", register, name="register"),
    path("verify/<uidb64>/<token>/", verify_email, name="verify_email"),
    path("activate/<uidb64>/<token>/", activate_invitation, name="activate"),
    path("dashboard/", dashboard, name="dashboard"),
    path("teacher/", teacher_portal, name="teacher_portal"),
    path("student/", student_portal, name="student_portal"),
    path("admin/", admin_portal, name="admin_portal"),
    path("admin/import-students/", import_students_csv, name="import_students"),
    path("admin/settings/", platform_settings, name="platform_settings"),
    path("admin/settings/test-email/", send_test_email, name="send_test_email"),
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            form_class=AccountPasswordResetForm,
            template_name="accounts/password_reset_form.html",
            email_template_name="accounts/password_reset_email.html",
            subject_template_name="accounts/password_reset_subject.txt",
            success_url=reverse_lazy("accounts:password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "password-reset/confirm/<uidb64>/<token>/",
        AuditedPasswordResetConfirmView.as_view(success_url=reverse_lazy("accounts:password_reset_complete")),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/complete/",
        password_reset_complete,
        name="password_reset_complete",
    ),
]
