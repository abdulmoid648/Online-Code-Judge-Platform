from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from accounts.security import clear_login_failures, login_is_rate_limited, record_failed_login


class VerifiedEmailBackend(ModelBackend):
    def get_user(self, user_id):
        user = super().get_user(user_id)
        if user is not None and not user.email_verified:
            return None
        return user

    def authenticate(self, request, username=None, password=None, **kwargs):
        email = kwargs.get("email") or username
        if not email or not password:
            return None
        email = email.strip().lower()
        ip_address = request.META.get("REMOTE_ADDR", "") if request is not None else ""
        if login_is_rate_limited(email, ip_address):
            return None

        user_model = get_user_model()
        try:
            user = user_model.objects.get(email__iexact=email.strip())
        except user_model.DoesNotExist:
            user_model().set_password(password)
            record_failed_login(email, ip_address)
            return None
        if user.check_password(password) and self.user_can_authenticate(user) and user.email_verified:
            clear_login_failures(email, ip_address)
            return user
        record_failed_login(email, ip_address)
        return None
