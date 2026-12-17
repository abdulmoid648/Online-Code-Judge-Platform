import logging
import smtplib

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail

from accounts.audit import record_event

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def send_results_released(self, assessment_id, student_id):
    """Tell a student their results are ready. Retries on mail errors; never includes test data."""
    from assessments.models import Assessment

    assessment = Assessment.objects.filter(pk=assessment_id).first()
    student = get_user_model().objects.filter(pk=student_id).first()
    if assessment is None or student is None:
        return
    body = (
        f"Hello,\n\nResults for \"{assessment.title}\" have been released.\n"
        f"Sign in to the Code Judge and open My tests to see your score and feedback.\n"
    )
    try:
        send_mail(f"Results released: {assessment.title}", body, settings.DEFAULT_FROM_EMAIL, [student.email])
    except (OSError, smtplib.SMTPException) as exc:
        if self.request.retries < self.max_retries and not self.request.is_eager:
            raise self.retry(countdown=30 * (self.request.retries + 1)) from exc
        logger.error("results email failed for student %s", student_id)
        record_event("results_email_failed", target=student, details={"assessment_id": assessment_id})
        return
    record_event("results_email_sent", target=student, details={"assessment_id": assessment_id})
