"""Server-side rules for joining tests, saving drafts, and creating runs and submissions.

Views call these functions; every rule a student could bypass in the browser is enforced here.
"""

from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from assessments.emails import send_submission_received
from assessments.models import Assessment, Attempt, Draft, IntegrityEvent
from problems.models import MAX_CASE_TEXT_CHARS, MAX_CODE_CHARS
from siteconfig.services import language_enabled
from submissions.models import Submission

MAX_CUSTOM_INPUT_CHARS = 100_000


class RuleError(Exception):
    """A request broke a rule; the message is safe to show to the student."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def can_join(assessment, student, *, code_used):
    """Return None if the student may start the test, else the reason."""
    if student.role != "student":
        return "Only students can take tests."
    now = timezone.now()
    if now < assessment.starts_at:
        return "This test has not opened yet."
    if now >= assessment.ends_at:
        return "This test has closed."
    assigned = assessment.assigned_students.filter(pk=student.pk).exists()
    if not assigned and not (assessment.open_to_code and code_used):
        return "You are not assigned to this test."
    return None


def start_attempt(assessment, student, *, password, code_used):
    """Start (or resume) the student's attempt. Schedules the deadline auto-submit."""
    from submissions.tasks import finalize_attempt

    existing = Attempt.objects.filter(assessment=assessment, student=student).first()
    if existing is not None:
        return existing
    reason = can_join(assessment, student, code_used=code_used)
    if reason:
        raise RuleError(reason, status=403)
    if not assessment.check_password(password):
        raise RuleError("The test password is incorrect.", status=403)
    now = timezone.now()
    deadline = min(now + timedelta(minutes=assessment.duration_minutes), assessment.ends_at)
    try:
        with transaction.atomic():
            attempt = Attempt.objects.create(assessment=assessment, student=student, started_at=now, deadline=deadline)
    except IntegrityError:  # a second tab started it at the same moment
        return Attempt.objects.get(assessment=assessment, student=student)
    # Fires at the deadline whether or not a browser is open; the periodic sweep is the backstop.
    transaction.on_commit(lambda: finalize_attempt.apply_async((attempt.pk,), eta=deadline))
    return attempt


def find_by_code(code):
    return Assessment.objects.filter(access_code=(code or "").strip().upper()).first()


def require_active(attempt, problem):
    if not attempt.is_active():
        raise RuleError("Time is up for this test.", status=403)
    if not attempt.assessment.problem_links.filter(problem=problem).exists():
        raise RuleError("This problem is not part of the test.", status=404)


def check_language(attempt, language):
    if language not in attempt.assessment.allowed_languages:
        raise RuleError("That language is not allowed in this test.")
    if not language_enabled(language):
        raise RuleError("The administrator has turned that language off.")


def check_code(code):
    if not isinstance(code, str) or len(code) > MAX_CODE_CHARS:
        raise RuleError(f"Code must be text of at most {MAX_CODE_CHARS} characters.")
    return code.replace("\r\n", "\n").replace("\r", "\n")


def save_draft(attempt, problem, language, code):
    require_active(attempt, problem)
    check_language(attempt, language)
    code = check_code(code)
    draft, _ = Draft.objects.update_or_create(
        attempt=attempt, problem=problem, language=language, defaults={"code": code}
    )
    return draft


def _rate_limit(student):
    limit = settings.RUNS_PER_MINUTE
    key = f"runs:{student.pk}:{int(timezone.now().timestamp() // 60)}"
    cache.add(key, 0, 70)
    try:
        count = cache.incr(key)
    except ValueError:
        count = 1
    if count > limit:
        raise RuleError(f"Too many runs; wait a minute (limit {limit} per minute).", status=429)


def create_submission(attempt, problem, *, kind, language, code, custom_input=None, is_auto=False):
    """Create a Run or Submit and queue it for judging."""
    from submissions.tasks import enqueue_judging

    if not is_auto:
        require_active(attempt, problem)
    check_language(attempt, language)
    code = check_code(code)
    if not code.strip():
        raise RuleError("Write some code first.")
    use_custom = kind == Submission.Kind.RUN and custom_input is not None and custom_input != ""
    if use_custom:
        if not isinstance(custom_input, str) or len(custom_input) > min(MAX_CUSTOM_INPUT_CHARS, MAX_CASE_TEXT_CHARS):
            raise RuleError(f"Custom input must be at most {MAX_CUSTOM_INPUT_CHARS} characters.")
        custom_input = custom_input.replace("\r\n", "\n").replace("\r", "\n")
    with transaction.atomic():
        # Lock the attempt so two tabs cannot both pass the limits below.
        Attempt.objects.select_for_update().filter(pk=attempt.pk).first()
        same_kind = Submission.objects.filter(attempt=attempt, problem=problem, kind=kind)
        in_progress = same_kind.filter(status__in=[Submission.Status.QUEUED, Submission.Status.RUNNING])
        if not is_auto and in_progress.exists():
            raise RuleError("Wait for your previous one to finish.", status=409)
        if kind == Submission.Kind.SUBMIT:
            limit = attempt.assessment.max_submissions_per_problem
            if same_kind.exclude(verdict="IE").count() >= limit:  # platform faults never use one up
                raise RuleError(f"You have used all {limit} submissions for this problem.", status=403)
        elif not is_auto:
            _rate_limit(attempt.student)
        submission = Submission.objects.create(
            attempt=attempt, student=attempt.student, problem=problem, kind=kind, language=language, code=code,
            custom_input=custom_input if use_custom else "", use_custom_input=use_custom, is_auto=is_auto,
        )
        enqueue_judging(submission)
        if kind == Submission.Kind.SUBMIT:
            send_submission_received(submission)
    return submission


def auto_submit_drafts(attempt):
    """Submit the most recent draft of each problem, unless that exact code was already submitted.

    Called with the attempt row locked, once per attempt (see ``finalize_attempt``).
    """
    created = []
    for problem in attempt.assessment.ordered_problems():
        draft = Draft.objects.filter(attempt=attempt, problem=problem).order_by("-updated_at").first()
        if draft is None or not draft.code.strip():
            continue
        if draft.language not in attempt.assessment.allowed_languages:
            continue
        submits = Submission.objects.filter(attempt=attempt, problem=problem, kind=Submission.Kind.SUBMIT)
        if submits.filter(language=draft.language, code=draft.code).exists():
            continue
        if submits.exclude(verdict="IE").count() >= attempt.assessment.max_submissions_per_problem:
            continue
        try:
            created.append(create_submission(attempt, problem, kind=Submission.Kind.SUBMIT, language=draft.language,
                                             code=draft.code, is_auto=True))
        except RuleError:
            continue
    return created


MAX_EVENTS_PER_BATCH = 50
MAX_EVENTS_PER_PROBLEM = 500
EVENT_BATCHES_PER_MINUTE = 20


def record_integrity_events(attempt, problem, events):
    """Store paste, tab, window and fullscreen events sent by the solve view. Returns the number stored.

    The client is untrusted: kinds are allow-listed, details are reduced to a pasted length,
    and batch size, total per problem and batches per minute are capped.
    """
    require_active(attempt, problem)
    if not isinstance(events, list):
        raise RuleError("Malformed request.")
    if len(events) > MAX_EVENTS_PER_BATCH:
        raise RuleError(f"Too many events in one request (limit {MAX_EVENTS_PER_BATCH}).", status=413)
    key = f"events:{attempt.pk}:{int(timezone.now().timestamp() // 60)}"
    cache.add(key, 0, 70)
    try:
        batches = cache.incr(key)
    except ValueError:
        batches = 1
    if batches > EVENT_BATCHES_PER_MINUTE:
        raise RuleError("Too many requests; wait a minute.", status=429)
    room = MAX_EVENTS_PER_PROBLEM - IntegrityEvent.objects.filter(attempt=attempt, problem=problem).count()
    rows = []
    for event in events[:max(room, 0)]:
        if not isinstance(event, dict) or event.get("kind") not in IntegrityEvent.Kind.values:
            continue
        detail = {}
        if event["kind"] == IntegrityEvent.Kind.PASTE:
            length = event.get("length")
            if isinstance(length, int) and not isinstance(length, bool) and 0 <= length <= 10_000_000:
                detail["length"] = length
        rows.append(IntegrityEvent(attempt=attempt, problem=problem, kind=event["kind"], detail=detail))
    IntegrityEvent.objects.bulk_create(rows)
    return len(rows)


SOLVED, ATTEMPTED, NOT_ATTEMPTED = "solved", "attempted", "not_attempted"
STATUS_LABELS = {SOLVED: "Solved", ATTEMPTED: "Attempted", NOT_ATTEMPTED: "Not attempted"}


def problem_statuses(attempt):
    """Each problem's status for this attempt: solved (a submission was accepted), attempted (any run or
    submission), or not attempted. The student already sees every submission's verdict, so nothing new leaks."""
    statuses = {problem.pk: NOT_ATTEMPTED for problem in attempt.assessment.ordered_problems()}
    for problem_id, kind, verdict in attempt.submissions.values_list("problem_id", "kind", "verdict"):
        if problem_id not in statuses:
            continue
        if kind == Submission.Kind.SUBMIT and verdict == "AC":
            statuses[problem_id] = SOLVED
        elif statuses[problem_id] != SOLVED:
            statuses[problem_id] = ATTEMPTED
    return statuses
