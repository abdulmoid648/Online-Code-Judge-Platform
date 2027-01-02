import smtplib

from django.conf import settings
from django.contrib import messages
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from accounts.audit import record_event
from accounts.emails import html_version
from accounts.views import admin_required
from siteconfig.forms import PlatformSettingsForm
from siteconfig.services import current

FIELDS = ("enabled_languages", "max_time_limit_ms", "max_memory_limit_mb", "ai_enabled")


def _email_settings():
    """Mail server settings come from the environment. The password is never shown."""
    return {
        "Backend": settings.EMAIL_BACKEND, "Host": settings.EMAIL_HOST, "Port": settings.EMAIL_PORT,
        "From address": settings.DEFAULT_FROM_EMAIL,
        "User": getattr(settings, "EMAIL_HOST_USER", "") or "(none)",
        "Password": "set" if getattr(settings, "EMAIL_HOST_PASSWORD", "") else "not set",
        "TLS": getattr(settings, "EMAIL_USE_TLS", False), "SSL": getattr(settings, "EMAIL_USE_SSL", False),
    }


@admin_required
@require_http_methods(["GET", "POST"])
@never_cache
def platform_settings(request):
    config = current()
    before = {name: getattr(config, name) for name in FIELDS}
    form = PlatformSettingsForm(request.POST or None, instance=config)
    if request.method == "POST" and form.is_valid():
        config = form.save(commit=False)
        config.updated_by = request.user
        config.save()
        changed = {name: {"before": before[name], "after": getattr(config, name)} for name in FIELDS
                   if before[name] != getattr(config, name)}
        record_event("platform_settings_updated", actor=request.user, target=config, details=changed)
        messages.success(request, "Platform settings saved.")
        return redirect("accounts:platform_settings")
    return render(request, "siteconfig/platform_settings.html", {
        "form": form, "config": config, "server_ai": settings.AI_ENABLED, "email": _email_settings(),
    })


@admin_required
@require_POST
def send_test_email(request):
    """Check the mail server: send one message to the signed-in administrator, now."""
    subject, body = "Code Judge test email", "This is a test email from the Code Judge platform settings page."
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [request.user.email], fail_silently=False,
                  html_message=html_version("test", subject, body))
    except (OSError, smtplib.SMTPException) as exc:
        record_event("test_email_failed", actor=request.user, details={"error": type(exc).__name__})
        messages.error(request, f"The test email could not be sent ({type(exc).__name__}). Check the mail settings.")
    else:
        record_event("test_email_sent", actor=request.user)
        messages.success(request, f"Test email sent to {request.user.email}.")
    return redirect("accounts:platform_settings")
