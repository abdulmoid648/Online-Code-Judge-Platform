import json

from django.contrib import messages
from django.db.models import Count, Q
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.audit import record_event
from accounts.views import role_required
from aijudge.providers import ai_enabled
from assessments.emails import send_test_assigned
from assessments.forms import AssessmentForm, JoinForm
from assessments.hints import hints_available, hints_left, request_hint, student_hints
from assessments.models import Assessment, Attempt, Draft
from assessments.rendering import render_markdown
from assessments.services import (
    STATUS_LABELS,
    RuleError,
    create_submission,
    find_by_code,
    problem_statuses,
    record_integrity_events,
    save_draft,
    start_attempt,
)
from problems.languages import SUPPORTED_LANGUAGES
from problems.models import Problem
from siteconfig.services import enabled_languages
from submissions.models import Submission
from submissions.scoring import counted_score, pick_counted
from submissions.serializers import student_view
from submissions.standings import leaderboard_visible

teacher_or_admin = role_required("teacher", "admin")
student_only = role_required("student")
LANGUAGE_LABELS = dict(SUPPORTED_LANGUAGES)
MAX_JSON_BODY = 200_000


# ---------------------------------------------------------------- teacher side

def _owned_assessment(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk)
    if request.user.role != "admin" and assessment.owner_id != request.user.pk:
        return None
    return assessment


@teacher_or_admin
@require_GET
def manage_list(request):
    assessments = Assessment.objects.annotate(attempt_count=Count("attempts", distinct=True),
                                              problem_count=Count("problem_links", distinct=True))
    if request.user.role != "admin":
        assessments = assessments.filter(owner=request.user)
    return render(request, "assessments/manage_list.html", {"assessments": assessments, "now": timezone.now()})


@teacher_or_admin
@require_http_methods(["GET", "POST"])
@never_cache
def manage_create(request):
    form = AssessmentForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        assessment = form.save(commit=False)
        assessment.owner = request.user
        assessment.save()
        form.save_m2m()
        form.save_problems(assessment)
        send_test_assigned(assessment, assessment.assigned_students.all())
        record_event("assessment_created", actor=request.user, target=assessment)
        messages.success(request, f"Test created. Access code: {assessment.access_code}")
        return redirect("assessments:manage_detail", pk=assessment.pk)
    return render(request, "assessments/manage_form.html", {"form": form, "title": "New test"})


@teacher_or_admin
@require_http_methods(["GET", "POST"])
@never_cache
def manage_edit(request, pk):
    assessment = _owned_assessment(request, pk)
    if assessment is None:
        return HttpResponseForbidden("You do not have permission to access this test.")
    form = AssessmentForm(request.POST or None, instance=assessment, user=request.user)
    if request.method == "POST" and form.is_valid():
        already = set(assessment.assigned_students.values_list("pk", flat=True))
        form.save()
        send_test_assigned(assessment, assessment.assigned_students.exclude(pk__in=already))
        record_event("assessment_updated", actor=request.user, target=assessment)
        messages.success(request, "Test saved.")
        return redirect("assessments:manage_detail", pk=assessment.pk)
    return render(request, "assessments/manage_form.html", {"form": form, "title": "Edit test", "assessment": assessment})


@teacher_or_admin
@require_GET
@never_cache
def manage_detail(request, pk):
    assessment = _owned_assessment(request, pk)
    if assessment is None:
        return HttpResponseForbidden("You do not have permission to access this test.")
    attempts = assessment.attempts.select_related("student").annotate(
        submit_count=Count("submissions", filter=Q(submissions__kind=Submission.Kind.SUBMIT))
    ).order_by("student__email")
    return render(request, "assessments/manage_detail.html", {
        "assessment": assessment, "problems": assessment.ordered_problems(), "attempts": attempts,
        "assigned": assessment.assigned_students.order_by("email"), "now": timezone.now(),
        "languages": [LANGUAGE_LABELS[code] for code in assessment.allowed_languages],
    })


# ---------------------------------------------------------------- student side

def _own_attempt(request, attempt_id):
    """The student's own attempt or 404: another student's attempt id reveals nothing."""
    return get_object_or_404(Attempt.objects.select_related("assessment"), pk=attempt_id, student=request.user)


@student_only
@require_GET
@never_cache
def student_home(request):
    now = timezone.now()
    attempts = {attempt.assessment_id: attempt for attempt in request.user.attempts.select_related("assessment")}
    assigned = request.user.assigned_assessments.filter(ends_at__gt=now).order_by("starts_at")
    return render(request, "assessments/student_home.html", {
        "assigned": [(assessment, attempts.get(assessment.pk)) for assessment in assigned],
        "attempts": sorted(attempts.values(), key=lambda attempt: attempt.started_at, reverse=True),
        "join_form": JoinForm(), "now": now,
        "submissions": (request.user.submissions.filter(kind=Submission.Kind.SUBMIT)
                        .select_related("problem", "attempt__assessment").order_by("-created_at")[:50]),
    })


@student_only
@require_POST
def join(request):
    form = JoinForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter the test's access code.")
        return redirect("assessments:student_home")
    assessment = find_by_code(form.cleaned_data["access_code"])
    if assessment is None:
        messages.error(request, "No test has that access code.")
        return redirect("assessments:student_home")
    return _start(request, assessment, form.cleaned_data["password"], code_used=True)


@student_only
@require_POST
def start_assigned(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk, assigned_students=request.user)
    return _start(request, assessment, request.POST.get("password", ""), code_used=False)


def _start(request, assessment, password, *, code_used):
    try:
        attempt = start_attempt(assessment, request.user, password=password, code_used=code_used)
    except RuleError as exc:
        record_event("assessment_join_refused", actor=request.user, target=assessment, details={"reason": str(exc)})
        messages.error(request, str(exc))
        return redirect("assessments:student_home")
    record_event("assessment_joined", actor=request.user, target=assessment, details={"attempt_id": attempt.pk})
    return redirect("assessments:attempt", attempt_id=attempt.pk)


@student_only
@require_GET
@never_cache
def attempt_overview(request, attempt_id):
    attempt = _own_attempt(request, attempt_id)
    problems = _with_status(attempt)
    latest, grouped = {}, {}
    for submission in attempt.submissions.filter(kind=Submission.Kind.SUBMIT).order_by("created_at"):
        latest[submission.problem_id] = submission
        grouped.setdefault(submission.problem_id, []).append(submission)
    released = attempt.assessment.results_released_at is not None
    rows, total = [], 0
    for problem in problems:
        items = grouped.get(problem.pk, [])
        counted = pick_counted(items, attempt.assessment.score_policy) if released else None
        score = counted_score(counted, items, penalty_percent=attempt.assessment.wrong_attempt_penalty_percent,
                              marks=problem.marks)
        if score is not None:
            total += score
        ai = getattr(counted, "ai_review", None) if counted and attempt.assessment.show_ai_feedback else None
        rows.append((problem, latest.get(problem.pk), counted, ai, score))
    return render(request, "assessments/attempt.html", {
        "attempt": attempt, "assessment": attempt.assessment, "rows": rows, "released": released,
        "total": total, "max_total": sum(problem.marks for problem in problems),
        "active": attempt.is_active(), "server_now": timezone.now(), "ai_judging": ai_enabled(),
        "leaderboard": leaderboard_visible(attempt.assessment),
    })


@student_only
@require_POST
def finish_attempt(request, attempt_id):
    from submissions.tasks import finalize_attempt

    attempt = _own_attempt(request, attempt_id)
    finalize_attempt(attempt.pk, force=True)
    messages.success(request, "Test finished. Your latest saved code was submitted where needed.")
    return redirect("assessments:attempt", attempt_id=attempt.pk)


def _attempt_problem(request, attempt_id, problem_id):
    attempt = _own_attempt(request, attempt_id)
    if not attempt.assessment.problem_links.filter(problem_id=problem_id).exists():
        return attempt, None
    return attempt, get_object_or_404(Problem, pk=problem_id)


def _with_status(attempt):
    statuses = problem_statuses(attempt)
    problems = attempt.assessment.ordered_problems()
    for problem in problems:
        problem.status = statuses[problem.pk]
        problem.status_label = STATUS_LABELS[problem.status]
    return problems


@student_only
@require_GET
@never_cache
def solve(request, attempt_id, problem_id):
    attempt, problem = _attempt_problem(request, attempt_id, problem_id)
    if problem is None:
        raise Http404("Problem not in this test.")
    drafts = {draft.language: draft.code for draft in Draft.objects.filter(attempt=attempt, problem=problem)}
    latest_draft = Draft.objects.filter(attempt=attempt, problem=problem).order_by("-updated_at").first()
    enabled = {code for code, _ in enabled_languages()}
    languages = [(code, LANGUAGE_LABELS[code]) for code in attempt.assessment.allowed_languages if code in enabled]
    if not languages:
        raise Http404("No language of this test is enabled.")
    initial_language = latest_draft.language if latest_draft else languages[0][0]
    starters = {code: (problem.starter_code or {}).get(code, "") for code, _ in languages}
    return render(request, "assessments/solve.html", {
        "attempt": attempt, "assessment": attempt.assessment, "problem": problem,
        "statement_html": render_markdown(problem.statement),
        "input_html": render_markdown(problem.input_format),
        "output_html": render_markdown(problem.output_format),
        "constraints_html": render_markdown(problem.constraints),
        # Public examples only: hidden cases are never queried for this page.
        "examples": problem.test_cases.filter(visibility="public"),
        "languages": languages,
        "editor_state": {"drafts": drafts, "starters": starters, "language": initial_language},
        "active": attempt.is_active(), "server_now": timezone.now(), "ai_judging": ai_enabled(),
        "problems": _with_status(attempt),
        "remaining_submits": max(0, attempt.assessment.max_submissions_per_problem - attempt.submissions.filter(
            problem=problem, kind=Submission.Kind.SUBMIT).exclude(verdict="IE").count()),
        "hints_available": hints_available(attempt.assessment), "hints_left": hints_left(attempt),
    })


def _json_body(request):
    if len(request.body) > MAX_JSON_BODY:
        raise RuleError("Request too large.", status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuleError("Malformed request.") from None
    if not isinstance(body, dict):
        raise RuleError("Malformed request.")
    return body


def _json_error(exc):
    return JsonResponse({"error": str(exc)}, status=exc.status)


@student_only
@require_POST
def api_draft(request, attempt_id, problem_id):
    attempt, problem = _attempt_problem(request, attempt_id, problem_id)
    if problem is None:
        return JsonResponse({"error": "not found"}, status=404)
    try:
        body = _json_body(request)
        draft = save_draft(attempt, problem, body.get("language"), body.get("code", ""))
    except RuleError as exc:
        return _json_error(exc)
    return JsonResponse({"saved_at": draft.updated_at.isoformat()})


@student_only
@require_POST
def api_events(request, attempt_id, problem_id):
    """Paste and focus events from the solve view, kept for the judge (never shown to students)."""
    attempt, problem = _attempt_problem(request, attempt_id, problem_id)
    if problem is None:
        return JsonResponse({"error": "not found"}, status=404)
    try:
        body = _json_body(request)
        stored = record_integrity_events(attempt, problem, body.get("events"))
    except RuleError as exc:
        return _json_error(exc)
    return JsonResponse({"stored": stored})


@student_only
@require_http_methods(["GET", "POST"])
@never_cache
def api_hints(request, attempt_id, problem_id):
    """GET lists the student's hints for this problem; POST asks for a new one."""
    attempt, problem = _attempt_problem(request, attempt_id, problem_id)
    if problem is None:
        return JsonResponse({"error": "not found"}, status=404)
    if request.method == "POST":
        try:
            body = _json_body(request)
            request_hint(attempt, problem, body.get("language"), body.get("code", ""))
        except RuleError as exc:
            return _json_error(exc)
    return JsonResponse(student_hints(attempt, problem), status=202 if request.method == "POST" else 200)


@student_only
@require_POST
def api_run(request, attempt_id, problem_id):
    return _create(request, attempt_id, problem_id, Submission.Kind.RUN)


@student_only
@require_POST
def api_submit(request, attempt_id, problem_id):
    return _create(request, attempt_id, problem_id, Submission.Kind.SUBMIT)


def _create(request, attempt_id, problem_id, kind):
    attempt, problem = _attempt_problem(request, attempt_id, problem_id)
    if problem is None:
        return JsonResponse({"error": "not found"}, status=404)
    try:
        body = _json_body(request)
        language, code = body.get("language"), body.get("code", "")
        save_draft(attempt, problem, language, code)
        submission = create_submission(
            attempt, problem, kind=kind, language=language, code=code,
            custom_input=body.get("custom_input") if kind == Submission.Kind.RUN else None,
        )
    except RuleError as exc:
        return _json_error(exc)
    return JsonResponse(student_view(submission, include_results=False), status=202)


@student_only
@require_GET
@never_cache
def api_submissions(request, attempt_id, problem_id):
    attempt, problem = _attempt_problem(request, attempt_id, problem_id)
    if problem is None:
        return JsonResponse({"error": "not found"}, status=404)
    submissions = attempt.submissions.filter(problem=problem).order_by("-created_at")[:50]
    return JsonResponse({"submissions": [student_view(item, include_results=False) for item in submissions]})


@student_only
@require_GET
@never_cache
def api_submission(request, submission_id):
    submission = get_object_or_404(
        Submission.objects.select_related("problem"), pk=submission_id, student=request.user
    )
    return JsonResponse(student_view(submission))


@student_only
@require_GET
@never_cache
def submission_page(request, submission_id):
    """One of the student's own submissions: code, verdict and the same case details the solve view shows."""
    submission = get_object_or_404(Submission.objects.select_related("problem", "attempt__assessment"),
                                   pk=submission_id, student=request.user, kind=Submission.Kind.SUBMIT)
    assessment = submission.attempt.assessment
    released = assessment.results_released_at is not None
    review = getattr(submission, "ai_review", None) if released and assessment.show_ai_feedback else None
    return render(request, "assessments/submission.html", {
        "submission": submission, "assessment": assessment, "problem": submission.problem, "released": released,
        # Everything about the cases comes through the student allowlist: a hidden case is its verdict, nothing else.
        "result": student_view(submission), "language": LANGUAGE_LABELS.get(submission.language, submission.language),
        "ai_feedback": review.result.get("reasoning") if review and review.result else "",
    })
