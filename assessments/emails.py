"""Emails about tests: assigned, reminder before the start, and submission received."""

from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from accounts.emails import queue_email


def _when(moment):
    return timezone.localtime(moment).strftime("%Y-%m-%d %H:%M %Z")


def send_test_assigned(assessment, students):
    for student in students:
        body = (
            f"Hello,\n\nYou have been assigned the test \"{assessment.title}\".\n"
            f"It opens {_when(assessment.starts_at)} and closes {_when(assessment.ends_at)}. "
            f"Once you start, you have {assessment.duration_minutes} minutes.\n"
            f"Sign in to the Code Judge and open My tests to take it.\n"
        )
        queue_email("test_assigned", student.email, f"Test assigned: {assessment.title}", body)


@shared_task
def send_test_reminders():
    """Run by Celery beat: remind assigned students of a test that opens soon. Each student gets one reminder."""
    from assessments.models import Assessment

    now = timezone.now()
    soon = now + timedelta(minutes=settings.TEST_REMINDER_MINUTES)
    sent = 0
    for assessment in Assessment.objects.filter(starts_at__gt=now, starts_at__lte=soon).prefetch_related(
            "assigned_students"):
        for student in assessment.assigned_students.all():
            body = (
                f"Hello,\n\nA reminder: the test \"{assessment.title}\" opens {_when(assessment.starts_at)} "
                f"and closes {_when(assessment.ends_at)}.\nSign in to the Code Judge and open My tests to take it.\n"
            )
            if queue_email("test_reminder", student.email, f"Reminder: {assessment.title} opens soon", body,
                           key=f"test_reminder:{assessment.pk}:{student.pk}"):
                sent += 1
    return sent


def send_submission_received(submission):
    """Confirm a submission (not a run) was received. No verdict, score or test data."""
    how = "was submitted automatically when your time ran out" if submission.is_auto else "was received"
    body = (
        f"Hello,\n\nYour {submission.language} submission for \"{submission.problem.title}\" in the test "
        f"\"{submission.attempt.assessment.title}\" {how} at {_when(submission.created_at)}.\n"
        f"It is being judged. Open the test in the Code Judge to see the result.\n"
    )
    queue_email("submission_received", submission.student.email,
                f"Submission received: {submission.problem.title}", body)
