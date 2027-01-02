"""Teacher review (submissions, rejudge, override, results release) and the admin queue page."""

import csv
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Min
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.audit import record_event
from accounts.views import admin_required, role_required
from assessments.models import Assessment, Draft, Hint, IntegrityEvent
from config.celery import app as celery_app
from judge.runner_client import HttpRunner
from judge.verdicts import Verdict
from submissions.emails import send_results_released
from submissions.models import Submission
from submissions.reports import analytics as test_analytics
from submissions.reports import results_csv_rows
from submissions.scoring import counted_score, pick_counted
from submissions.similarity import DEFAULT_THRESHOLD, MIN_TOKENS
from submissions.standings import leaderboard_visible, masked, standings
from submissions.tasks import STUCK_AFTER, check_similarity, enqueue_judging

teacher_or_admin = role_required("teacher", "admin")


def _owned(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk)
    if request.user.role != "admin" and assessment.owner_id != request.user.pk:
        return None
    return assessment


def _forbidden():
    return HttpResponseForbidden("You do not have permission to access this test.")


@teacher_or_admin
@require_GET
@never_cache
def assessment_submissions(request, pk):
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    submissions = (Submission.objects.filter(attempt__assessment=assessment, kind=Submission.Kind.SUBMIT)
                   .select_related("student", "problem"))
    filters = {key: request.GET.get(key, "").strip()[:200] for key in ("problem", "student", "verdict", "review")}
    if filters["problem"].isdigit():
        submissions = submissions.filter(problem_id=int(filters["problem"]))
    if filters["student"]:
        submissions = submissions.filter(student__email__icontains=filters["student"])
    if filters["verdict"] in Verdict.values:
        submissions = submissions.filter(verdict=filters["verdict"])
    if filters["review"] == "1":
        submissions = submissions.filter(needs_review=True)
    return render(request, "submissions/teacher_list.html", {
        "assessment": assessment, "submissions": submissions[:500], "filters": filters,
        "problems": assessment.ordered_problems(), "verdicts": Verdict.choices,
    })


def _owned_submission(request, submission_id):
    submission = get_object_or_404(
        Submission.objects.select_related("student", "problem", "attempt__assessment"), pk=submission_id
    )
    assessment = submission.attempt.assessment
    if request.user.role != "admin" and assessment.owner_id != request.user.pk:
        return None
    return submission


@teacher_or_admin
@require_GET
@never_cache
def submission_detail(request, submission_id):
    submission = _owned_submission(request, submission_id)
    if submission is None:
        return _forbidden()
    results = submission.case_results.select_related("test_case")
    events = IntegrityEvent.objects.filter(attempt=submission.attempt, problem=submission.problem)
    counts = dict(events.order_by().values_list("kind").annotate(n=Count("id")))  # clear Meta ordering for GROUP BY
    activity = [(label, counts.get(kind, 0)) for kind, label in IntegrityEvent.Kind.choices]
    pasted = sum(event.detail.get("length", 0) for event in events.filter(kind=IntegrityEvent.Kind.PASTE))
    return render(request, "submissions/teacher_detail.html", {
        "submission": submission, "assessment": submission.attempt.assessment, "results": results,
        "ai": getattr(submission, "ai_review", None), "activity": activity, "pasted_chars": pasted,
        "hints": Hint.objects.filter(attempt=submission.attempt, problem=submission.problem),
    })


def _rejudge(submission):
    """Start a new judging generation; any result from an older run is ignored."""
    with transaction.atomic():
        locked = Submission.objects.select_for_update().get(pk=submission.pk)
        locked.judge_generation += 1
        locked.status = Submission.Status.QUEUED
        locked.save(update_fields=["judge_generation", "status"])
        enqueue_judging(locked)


@teacher_or_admin
@require_POST
def rejudge(request, submission_id):
    submission = _owned_submission(request, submission_id)
    if submission is None:
        return _forbidden()
    _rejudge(submission)
    record_event("submission_rejudged", actor=request.user, target=submission)
    messages.success(request, "Rejudge queued.")
    return redirect("submissions:detail", submission_id=submission.pk)


@teacher_or_admin
@require_POST
def rejudge_problem(request, pk, problem_id):
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    items = Submission.objects.filter(attempt__assessment=assessment, problem_id=problem_id,
                                      kind=Submission.Kind.SUBMIT)
    for submission in items:
        _rejudge(submission)
    record_event("problem_rejudged", actor=request.user, target=assessment,
                 details={"problem_id": problem_id, "count": len(items)})
    messages.success(request, f"Rejudge queued for {len(items)} submission(s).")
    return redirect("submissions:assessment_list", pk=assessment.pk)


@teacher_or_admin
@require_POST
def override(request, submission_id):
    submission = _owned_submission(request, submission_id)
    if submission is None:
        return _forbidden()
    raw = request.POST.get("score", "").strip()
    feedback = request.POST.get("feedback", "")[:5000]
    if raw == "":
        score = None
    else:
        try:
            score = Decimal(raw)
        except InvalidOperation:
            score = Decimal(-1)
        if not score.is_finite() or score < 0 or score > submission.problem.marks:
            messages.error(request, f"Enter a score from 0 to {submission.problem.marks}, or leave it blank.")
            return redirect("submissions:detail", submission_id=submission.pk)
        score = score.quantize(Decimal("0.01"))
    before = submission.override_score
    submission.override_score = score
    submission.feedback = feedback
    submission.needs_review = False
    submission.save(update_fields=["override_score", "feedback", "needs_review"])
    record_event("submission_overridden", actor=request.user, target=submission,
                 details={"before": str(before) if before is not None else None,
                          "after": str(score) if score is not None else None})
    messages.success(request, "Marks and feedback saved.")
    return redirect("submissions:detail", submission_id=submission.pk)


def gradebook(assessment):
    """Rows of (attempt, [(problem, counted submission or None, score)], total) using the test's policy."""
    problems = assessment.ordered_problems()
    rows = []
    attempts = assessment.attempts.select_related("student").order_by("student__email")
    submits = Submission.objects.filter(attempt__assessment=assessment, kind=Submission.Kind.SUBMIT)
    grouped = {}
    for submission in submits:
        grouped.setdefault((submission.attempt_id, submission.problem_id), []).append(submission)
    for attempt in attempts:
        cells, total = [], Decimal(0)
        for problem in problems:
            items = grouped.get((attempt.pk, problem.pk), [])
            counted = pick_counted(items, assessment.score_policy)
            score = counted_score(counted, items, penalty_percent=assessment.wrong_attempt_penalty_percent,
                                  marks=problem.marks)
            cells.append((problem, counted, score))
            if score is not None:
                total += score
        rows.append((attempt, cells, total))
    return problems, rows


@teacher_or_admin
@require_GET
@never_cache
def results(request, pk):
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    problems, rows = gradebook(assessment)
    return render(request, "submissions/results.html", {
        "assessment": assessment, "problems": problems, "rows": rows,
        "max_total": sum(problem.marks for problem in problems),
        "pending": Submission.objects.filter(attempt__assessment=assessment).exclude(
            status=Submission.Status.FINISHED).count(),
    })


@login_required
@require_GET
@never_cache
def leaderboard(request, pk):
    """The owner and admins always see the standings; a student who took the test sees them only after
    release and when the teacher switched them on, with other students' addresses masked."""
    assessment = get_object_or_404(Assessment, pk=pk)
    user = request.user
    staff = user.role == "admin" or (user.role == "teacher" and assessment.owner_id == user.pk)
    if not staff and not (user.role == "student" and leaderboard_visible(assessment)
                          and assessment.attempts.filter(student=user).exists()):
        return _forbidden()
    problems, rows = gradebook(assessment)
    entries = standings(rows)
    for entry in entries:
        entry["name"] = entry["student"].email if staff or entry["student"].pk == user.pk else masked(
            entry["student"].email)
        entry["is_me"] = entry["student"].pk == user.pk
    return render(request, "submissions/leaderboard.html", {
        "assessment": assessment, "entries": entries, "staff": staff, "problem_count": len(problems),
        "max_total": sum(problem.marks for problem in problems), "visible": leaderboard_visible(assessment),
    })


@teacher_or_admin
@require_GET
@never_cache
def results_csv(request, pk):
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    problems, rows = gradebook(assessment)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="results-test-{assessment.pk}.csv"'
    response.write("\ufeff")  # so Excel reads the file as UTF-8
    csv.writer(response).writerows(results_csv_rows(problems, rows))
    record_event("results_exported", actor=request.user, target=assessment, details={"students": len(rows)})
    return response


@teacher_or_admin
@require_GET
@never_cache
def analytics(request, pk):
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    problems, rows = gradebook(assessment)
    return render(request, "submissions/analytics.html", {
        "assessment": assessment, "stats": test_analytics(assessment, problems, rows),
    })


@teacher_or_admin
@require_GET
@never_cache
def drafts(request, pk):
    """Every student's autosaved code for this test, during and after it, marked when it was never submitted."""
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    found = (Draft.objects.filter(attempt__assessment=assessment).select_related("attempt__student", "problem")
             .order_by("attempt__student__email", "problem_id", "language"))
    filters = {key: request.GET.get(key, "").strip()[:200] for key in ("problem", "student", "unsubmitted")}
    if filters["problem"].isdigit():
        found = found.filter(problem_id=int(filters["problem"]))
    if filters["student"]:
        found = found.filter(attempt__student__email__icontains=filters["student"])
    submitted = set(Submission.objects.filter(attempt__assessment=assessment, kind=Submission.Kind.SUBMIT)
                    .values_list("attempt_id", "problem_id", "language", "code"))
    shown = []
    for draft in found[:500]:
        draft.submitted = (draft.attempt_id, draft.problem_id, draft.language, draft.code) in submitted
        if filters["unsubmitted"] != "1" or not draft.submitted:
            shown.append(draft)
    return render(request, "submissions/drafts.html", {
        "assessment": assessment, "drafts": shown, "filters": filters, "problems": assessment.ordered_problems(),
    })


@teacher_or_admin
@require_POST
def release(request, pk):
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    with transaction.atomic():
        locked = Assessment.objects.select_for_update().get(pk=assessment.pk)
        first_release = locked.results_released_at is None
        if first_release:
            locked.results_released_at = timezone.now()
            locked.save(update_fields=["results_released_at"])
            for attempt in locked.attempts.select_related("student"):
                send_results_released(locked, attempt.student)
    if first_release:
        record_event("results_released", actor=request.user, target=assessment)
        messages.success(request, "Results released. Students have been emailed.")
    else:
        messages.info(request, "Results were already released.")
    return redirect("submissions:results", pk=assessment.pk)


@admin_required
@require_GET
@never_cache
def queue_status(request):
    counts = dict(Submission.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n"))
    oldest = Submission.objects.filter(status=Submission.Status.QUEUED).aggregate(oldest=Min("created_at"))["oldest"]
    try:
        stats = celery_app.control.inspect(timeout=1).stats() or {}
    except Exception:  # noqa: BLE001 - the page must render even when the broker is down
        stats = {}
    failed = Submission.objects.filter(status=Submission.Status.FINISHED, verdict=Verdict.INTERNAL_ERROR)
    recent_failures = failed.select_related("student", "problem").order_by("-created_at")[:20]
    stuck_since = timezone.now() - STUCK_AFTER
    return render(request, "submissions/queue.html", {
        "counts": {status: counts.get(status, 0) for status in Submission.Status.values},
        # Failed: the platform could not judge it even after retries (an internal error, never the student's).
        "failed": failed.count(),
        "stuck": Submission.objects.filter(status__in=[Submission.Status.QUEUED, Submission.Status.RUNNING],
                                           created_at__lt=stuck_since).count(),
        "oldest_age": (timezone.now() - oldest) if oldest else None,
        "workers": [(name, (info.get("pool") or {}).get("max-concurrency")) for name, info in sorted(stats.items())],
        "runner_ok": HttpRunner().healthy(timeout=2),
        "recent_failures": recent_failures,
    })


@teacher_or_admin
@require_http_methods(["GET", "POST"])
@never_cache
def similarity(request, pk):
    """Code-similarity matches for a test; POST starts a new check."""
    assessment = _owned(request, pk)
    if assessment is None:
        return _forbidden()
    if request.method == "POST":
        raw = request.POST.get("threshold", "").strip()
        try:
            percent = int(raw) if raw else round(DEFAULT_THRESHOLD * 100)
        except ValueError:
            percent = -1
        if not 50 <= percent <= 100:
            messages.error(request, "Threshold must be a whole number from 50 to 100.")
            return redirect("submissions:similarity", pk=assessment.pk)
        check_similarity.delay(assessment.pk, percent / 100)
        record_event("similarity_check", actor=request.user, target=assessment, details={"threshold": percent})
        messages.success(request, "Similarity check started. Reload this page in a few seconds.")
        return redirect("submissions:similarity", pk=assessment.pk)
    matches = (assessment.similarity_matches.select_related("problem", "submission_a__student", "submission_b__student"))
    selected = None
    if request.GET.get("match", "").isdigit():
        selected = matches.filter(pk=int(request.GET["match"])).first()
    return render(request, "submissions/similarity.html", {
        "assessment": assessment, "matches": matches, "selected": selected,
        "default_threshold": round(DEFAULT_THRESHOLD * 100), "min_tokens": MIN_TOKENS,
    })
