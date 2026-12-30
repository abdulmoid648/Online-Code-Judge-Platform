from django import forms
from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm

from accounts.models import User
from accounts.security import login_is_rate_limited


class AdminLoginForm(AdminAuthenticationForm):
    """Django's admin login form, plus "Remember me" and a clear message when sign-in is locked.

    Who may sign in is still decided by Django and VerifiedEmailBackend; this only changes the wording.
    """

    remember_me = forms.BooleanField(label="Remember me", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.input_type = "email"

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            for name in ("username", "password"):
                self.fields[name].widget.attrs["aria-describedby"] = "login-alert"
            raise

    def get_invalid_login_error(self):
        ip_address = self.request.META.get("REMOTE_ADDR", "") if self.request is not None else ""
        # The lock counts attempts for any address, so this never reveals whether an account exists.
        if login_is_rate_limited(self.cleaned_data.get("username", ""), ip_address):
            return forms.ValidationError("Too many failed attempts. Try again in 15 minutes.", code="rate_limited")
        return super().get_invalid_login_error()


class RoleRestrictedAdminSite(AdminSite):
    site_header = "Online Code Judge Administration"
    site_title = "Code Judge Admin"
    index_title = "Accounts and platform administration"
    login_form = AdminLoginForm
    login_template = "accounts/admin_login.html"

    def has_permission(self, request):
        user = request.user
        return (
            user.is_active
            and user.is_staff
            and user.is_superuser
            and user.role == User.Role.ADMIN
        )

    def login(self, request, extra_context=None):
        response = super().login(request, extra_context)
        if request.method == "POST" and response.status_code == 302:
            # Unticked: the session ends with the browser. Ticked: the normal session length (SESSION_COOKIE_AGE).
            request.session.set_expiry(None if request.POST.get("remember_me") else 0)
        return response
