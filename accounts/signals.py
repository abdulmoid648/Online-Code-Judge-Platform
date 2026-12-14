from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from accounts.audit import record_event


@receiver(user_logged_in)
def audit_login_success(sender, request, user, **kwargs):
    record_event("login_succeeded", actor=user, target=user)


@receiver(user_logged_out)
def audit_logout(sender, request, user, **kwargs):
    if user is not None:
        record_event("logout", actor=user, target=user)


@receiver(user_login_failed)
def audit_login_failure(sender, credentials, request, **kwargs):
    email = credentials.get("email") or credentials.get("username") or ""
    record_event("login_failed", target_type="accounts.user", details={"email": str(email).strip().lower()[:254]})
