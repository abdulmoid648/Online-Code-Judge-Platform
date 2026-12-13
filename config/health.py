import smtplib

from django.conf import settings
from django.db import connections
from django.http import JsonResponse
from redis import Redis

from config.celery import app as celery_app


def health(request):
    checks = {}

    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"

    try:
        Redis.from_url(settings.CELERY_BROKER_URL).ping()
        checks["queue"] = "ok"
    except Exception:
        checks["queue"] = "unavailable"

    try:
        checks["worker"] = "ok" if celery_app.control.ping(timeout=1) else "unavailable"
    except Exception:
        checks["worker"] = "unavailable"

    try:
        with smtplib.SMTP(settings.EMAIL_HOST, settings.EMAIL_PORT, timeout=1) as mail_server:
            checks["mail"] = "ok" if mail_server.noop()[0] == 250 else "unavailable"
    except Exception:
        checks["mail"] = "unavailable"

    is_healthy = all(value == "ok" for value in checks.values())
    return JsonResponse(
        {"status": "ok" if is_healthy else "unavailable", "checks": checks},
        status=200 if is_healthy else 503,
    )
