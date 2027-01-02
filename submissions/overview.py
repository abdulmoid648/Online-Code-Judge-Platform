"""Read-only counts and recent rows for the teacher and administrator dashboards."""

from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone

from accounts.models import AuditEvent, User
from assessments.models import Assessment
from config.celery import app as celery_app
from judge.runner_client import HttpRunner
from judge.verdicts import Verdict
from problems.models import Problem
from submissions.models import Submission

WORKER_CACHE_SECONDS = 15  # asking every worker takes a full second, so the dashboard reuses the answer


def teacher_overview(user):
    """Only this teacher's own problems, tests and their submissions."""
    now = timezone.now()
    problems = Problem.objects.filter(created_by=user)
    tests = Assessment.objects.filter(owner=user)
    submissions = (Submission.objects.filter(attempt__assessment__owner=user, kind=Submission.Kind.SUBMIT)
                   .select_related("student", "problem", "attempt__assessment").order_by("-created_at"))
    flagged = submissions.filter(needs_review=True)
    return {
        "now": now,
        "problems": problems.count(), "published": problems.filter(status=Problem.Status.PUBLISHED).count(),
        "tests": tests.count(), "open_tests": tests.filter(starts_at__lte=now, ends_at__gt=now).count(),
        "current_tests": tests.filter(ends_at__gt=now).order_by("starts_at")[:6],
        "in_progress": submissions.exclude(status=Submission.Status.FINISHED).count(),
        "flagged_count": flagged.count(), "flagged": flagged[:6], "recent": submissions[:10],
    }


def _worker_names():
    def ask():
        try:
            return sorted(celery_app.control.inspect(timeout=1).ping() or {})
        except Exception:  # noqa: BLE001 - the page must render even when the broker is down
            return []

    return cache.get_or_set("overview:workers", ask, WORKER_CACHE_SECONDS)


def admin_overview():
    now = timezone.now()
    status = Submission.Status
    counts = Submission.objects.aggregate(
        queued=Count("id", filter=Q(status=status.QUEUED)), running=Count("id", filter=Q(status=status.RUNNING)),
        failed=Count("id", filter=Q(status=status.FINISHED, verdict=Verdict.INTERNAL_ERROR)))
    people = User.objects.aggregate(students=Count("id", filter=Q(role=User.Role.STUDENT)),
                                    teachers=Count("id", filter=Q(role=User.Role.TEACHER)))
    return {
        "counts": counts, "failed": counts["failed"], **people,
        "problems": Problem.objects.count(), "tests": Assessment.objects.count(),
        "open_tests": Assessment.objects.filter(starts_at__lte=now, ends_at__gt=now).count(),
        "runner_ok": HttpRunner().healthy(timeout=2), "workers": _worker_names(),
        "events": AuditEvent.objects.select_related("actor")[:10],
    }
