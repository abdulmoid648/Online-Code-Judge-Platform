"""Every email the platform sends goes through ``queue_email``.

The email is logged, then sent by a Celery worker with retries, so a slow or broken mail server never
blocks or fails the user's action. Each attempt's outcome is kept in ``EmailLog``.
"""

import logging
import re
import smtplib

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from kombu.exceptions import OperationalError

from accounts.audit import record_event
from accounts.models import EmailLog

logger = logging.getLogger(__name__)
MAX_RETRIES = 3
RETRY_SECONDS = 30  # 30 s, then 60 s, then 90 s
LINK = re.compile(r"^https?://\S+$", re.MULTILINE)
BUTTONS = {"verification": "Verify my email", "invitation": "Activate my account", "password_reset": "Choose a new password"}


def html_version(kind, subject, body):
    """The same words as the plain text in the branded layout; a link on its own line becomes the button."""
    link = LINK.search(body)
    before, after = (body[:link.start()], body[link.end():]) if link else (body, "")
    return render_to_string("emails/message.html", {
        "subject": subject, "before": _paragraphs(before), "after": _paragraphs(after),
        "link": link.group(0) if link else "", "button": BUTTONS.get(kind, "Open Code Judge"),
    })


def _paragraphs(text):
    return [part.strip() for part in text.split("\n\n") if part.strip()]


def queue_email(kind, recipient, subject, body, *, key=None):
    """Log the email and hand it to the worker once the current transaction commits.

    With ``key``, an email already logged under that key is not sent again. Returns the log row, or None
    when the key was already used. Never raises for mail or queue problems."""
    try:
        with transaction.atomic():
            log = EmailLog.objects.create(kind=kind, recipient=recipient, subject=subject[:255], key=key)
    except IntegrityError:
        return None
    transaction.on_commit(lambda: _dispatch(log.pk, subject, body))
    return log


def _dispatch(log_id, subject, body):
    try:
        deliver_email.delay(log_id, subject, body)
    except (OperationalError, OSError) as exc:  # broker down: record it, never fail the request
        logger.error("could not queue email %s", log_id)
        _failed(EmailLog.objects.get(pk=log_id), f"queue unavailable: {type(exc).__name__}")


@shared_task(bind=True, max_retries=MAX_RETRIES)
def deliver_email(self, log_id, subject, body):
    log = EmailLog.objects.filter(pk=log_id).first()
    if log is None or log.status != EmailLog.Status.QUEUED:
        return
    log.attempts += 1
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [log.recipient], fail_silently=False,
                  html_message=html_version(log.kind, subject, body))
    except (OSError, smtplib.SMTPException) as exc:
        error = f"{type(exc).__name__}: {exc}"[:255]
        if self.request.retries < self.max_retries and not self.request.is_eager:
            log.error = error
            log.save(update_fields=["attempts", "error", "updated_at"])
            raise self.retry(countdown=RETRY_SECONDS * (self.request.retries + 1)) from exc
        logger.error("%s email %s failed after %s attempt(s)", log.kind, log_id, log.attempts)
        _failed(log, error)
        return
    log.status, log.error = EmailLog.Status.SENT, ""
    log.save(update_fields=["attempts", "status", "error", "updated_at"])
    record_event(f"{log.kind}_email_sent", target_type="accounts.emaillog", target_id=str(log.pk))


def _failed(log, error):
    log.status, log.error = EmailLog.Status.FAILED, error[:255]
    log.save(update_fields=["attempts", "status", "error", "updated_at"])
    record_event(f"{log.kind}_email_failed", target_type="accounts.emaillog", target_id=str(log.pk))
