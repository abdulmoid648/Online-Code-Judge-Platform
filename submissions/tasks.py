"""Judging and deadline tasks.

Every task is idempotent: it locks the row it changes and checks it still has work to do, so
a redelivered message (``acks_late``) or a rejudge racing an old run cannot write twice.
"""

import logging
from datetime import timedelta
from decimal import Decimal

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from judge.runner_client import BatchResult, HttpRunner, RunnerUnavailable
from judge.verdicts import Verdict, case_verdict, execution_verdict, overall_verdict
from submissions.models import EXCERPT_CHARS, CaseResult, Submission
from submissions.scoring import execution_score, final_score

logger = logging.getLogger(__name__)
MAX_RUNNER_RETRIES = 3
STUCK_AFTER = timedelta(minutes=10)


def enqueue_judging(submission):
    """Queue judging once the current transaction commits."""
    generation = submission.judge_generation
    transaction.on_commit(lambda: judge_submission.delay(submission.pk, generation))


def _cases_for(submission):
    problem = submission.problem
    cases = list(problem.test_cases.all())
    if submission.kind == Submission.Kind.RUN:
        cases = [case for case in cases if case.visibility == "public"]
    return cases


@shared_task(bind=True, acks_late=True, max_retries=MAX_RUNNER_RETRIES)
def judge_submission(self, submission_id, generation):
    with transaction.atomic():
        submission = (
            Submission.objects.select_for_update().select_related("problem", "attempt__assessment")
            .filter(pk=submission_id).first()
        )
        if submission is None or submission.judge_generation != generation:
            return
        if submission.status == Submission.Status.FINISHED:
            return
        submission.status = Submission.Status.RUNNING
        submission.save(update_fields=["status"])

    problem = submission.problem
    cases = _cases_for(submission)
    stdins = [case.input_text for case in cases]
    custom = submission.kind == Submission.Kind.RUN and submission.use_custom_input
    if custom:
        stdins.append(submission.custom_input)
    stop_early = problem.stop_at_first_failure and submission.kind == Submission.Kind.SUBMIT
    try:
        batch = _run_until_failure(submission, cases) if stop_early and cases else _run(submission, stdins)
    except RunnerUnavailable as exc:
        if self.request.retries < MAX_RUNNER_RETRIES and not self.request.is_eager:
            logger.warning("submission %s: runner unavailable, retrying", submission_id)
            raise self.retry(countdown=2 ** (self.request.retries + 1)) from exc
        logger.error("submission %s: runner unavailable, giving up", submission_id)
        _finish(submission_id, generation, verdict=Verdict.INTERNAL_ERROR, rows=[], compile_output="")
        return

    if not batch.compile_ok:
        _finish(submission_id, generation, verdict=Verdict.COMPILATION_ERROR, rows=[],
                compile_output=batch.compile_output[:EXCERPT_CHARS],
                score=Decimal(0) if submission.kind == Submission.Kind.SUBMIT else None)
        return

    rows, verdicts, scored = [], [], []
    limits = {"time_limit_ms": problem.time_limit_ms, "memory_limit_mb": problem.memory_limit_mb}
    for position, case in enumerate(cases):
        if position >= len(batch.runs):  # stopped at the first failure: this case was never run
            scored.append((case.visibility, case.points, False))
            rows.append(_row(position, {}, "", test_case=case, visibility=case.visibility))
            continue
        verdict = _case_verdict(problem, case, batch.runs[position])
        verdicts.append(verdict)
        scored.append((case.visibility, case.points, verdict == Verdict.ACCEPTED))
        rows.append(_row(position, batch.runs[position], verdict, test_case=case, visibility=case.visibility))
    if custom and len(batch.runs) == len(cases) + 1:
        facts = batch.runs[-1]
        verdict = execution_verdict(facts, **limits) or ""
        rows.append(_row(len(cases), facts, verdict, test_case=None, visibility="public", is_custom=True))

    if not verdicts and custom:
        overall = rows[-1].verdict or ""
    else:
        overall = overall_verdict(verdicts)
    assessment = submission.attempt.assessment
    score = None
    if submission.kind == Submission.Kind.SUBMIT:
        score = execution_score(scored, scoring_mode=assessment.scoring_mode,
                                score_public_cases=problem.score_public_cases)
    _finish(submission_id, generation, verdict=overall, rows=rows, compile_output=batch.compile_output[:EXCERPT_CHARS],
            passed=sum(v == Verdict.ACCEPTED for v in verdicts), total=len(cases), score=score)


def _limits(problem):
    return {"time_limit_ms": problem.time_limit_ms, "memory_limit_mb": problem.memory_limit_mb}


def _case_verdict(problem, case, facts):
    return case_verdict(facts, expected_output=case.expected_output, comparison_mode=problem.comparison_mode,
                        float_tolerance=problem.float_tolerance, **_limits(problem))


def _run(submission, stdins):
    """One runner call. Any platform fault raises RunnerUnavailable so the whole job is retried."""
    batch = HttpRunner().execute(language=submission.language, source=submission.code, stdins=stdins,
                                 **_limits(submission.problem))
    if batch.compile_internal_error:
        raise RunnerUnavailable("compile step failed inside the runner")
    if batch.compile_ok:
        # A platform fault on any case is retried like an outage: it must never cost the student marks.
        if len(batch.runs) < len(stdins):
            raise RunnerUnavailable(f"runner returned {len(batch.runs)} results for {len(stdins)} inputs")
        if any(facts.get("internal_error") for facts in batch.runs[:len(stdins)]):
            raise RunnerUnavailable("runner reported an internal error on a test case")
    return batch


def _run_until_failure(submission, cases):
    """Run the cases one at a time, in order, and stop at the first that fails: later cases never run."""
    result = None
    for case in cases:
        part = _run(submission, [case.input_text])
        if result is None:
            result = BatchResult(compile_ok=part.compile_ok, compile_output=part.compile_output)
        if not part.compile_ok:
            return part
        result.runs.extend(part.runs)
        if _case_verdict(submission.problem, case, part.runs[0]) != Verdict.ACCEPTED:
            break
    return result


def _row(position, facts, verdict, *, test_case, visibility, is_custom=False):
    return CaseResult(
        test_case=test_case, position=position, visibility=visibility, is_custom=is_custom, verdict=verdict,
        time_ms=facts.get("cpu_ms") or 0, memory_kb=facts.get("memory_kb") or 0,
        stdout_excerpt=(facts.get("stdout") or "")[:EXCERPT_CHARS],
        stderr_excerpt=(facts.get("stderr") or "")[-EXCERPT_CHARS:],
    )


def _finish(submission_id, generation, *, verdict, rows, compile_output, passed=0, total=0, score=None):
    with transaction.atomic():
        submission = Submission.objects.select_for_update().filter(pk=submission_id).first()
        if submission is None or submission.judge_generation != generation:
            return  # a rejudge started meanwhile; its own run will write the result
        submission.case_results.all().delete()
        for row in rows:
            row.submission = submission
        CaseResult.objects.bulk_create(rows)
        submission.status = Submission.Status.FINISHED
        submission.verdict = verdict
        submission.compile_output = compile_output
        submission.passed_count, submission.total_count = passed, total
        submission.max_time_ms = max((row.time_ms for row in rows), default=0)
        submission.max_memory_kb = max((row.memory_kb for row in rows), default=0)
        submission.exec_score = score
        if verdict == Verdict.INTERNAL_ERROR:
            submission.needs_review = True  # a platform fault: a teacher should rejudge it
        if score is not None:
            problem = submission.problem
            submission.final_score, submission.needs_review = final_score(
                exec_score=score, marks=problem.marks, ai_weight_percent=problem.ai_weight_percent,
                ai_score=submission.ai_score,
            )
        submission.judged_at = timezone.now()
        submission.save()
        transaction.on_commit(lambda: after_judging(submission_id))
    logger.info("submission %s judged: %s", submission_id, verdict or "ran")


def after_judging(submission_id):
    """Queue the AI review for a finished Submit. The verdict and test score already stand."""
    from aijudge.tasks import ai_review_submission

    submission = Submission.objects.filter(pk=submission_id).only("kind", "verdict").first()
    if submission and submission.kind == Submission.Kind.SUBMIT and submission.verdict != Verdict.INTERNAL_ERROR:
        ai_review_submission.delay(submission_id)


@shared_task
def requeue_stuck_submissions(older_than_s=None):
    """Re-queue submissions left queued or running by a crashed worker. Safe to run any time."""
    age = STUCK_AFTER if older_than_s is None else timedelta(seconds=older_than_s)
    cutoff = timezone.now() - age
    stuck = Submission.objects.filter(status__in=[Submission.Status.QUEUED, Submission.Status.RUNNING],
                                      created_at__lt=cutoff)
    count = 0
    for submission in stuck:
        judge_submission.delay(submission.pk, submission.judge_generation)
        count += 1
    if count:
        logger.warning("re-queued %s stuck submissions", count)
    return count


@shared_task(acks_late=True)
def finalize_attempt(attempt_id, force=False):
    """Close an attempt and auto-submit the latest draft of each unsubmitted problem.

    Runs at the deadline (scheduled with ``eta``), from the periodic sweep, and when the student
    finishes early (``force``). Exactly-once: ``finalized_at`` is set under a row lock.
    """
    from assessments.models import Attempt
    from assessments.services import auto_submit_drafts

    with transaction.atomic():
        attempt = Attempt.objects.select_for_update().select_related("assessment").filter(pk=attempt_id).first()
        if attempt is None or attempt.finalized_at is not None:
            return 0
        now = timezone.now()
        if now < attempt.deadline and not force:
            return 0
        attempt.finalized_at = now
        attempt.save(update_fields=["finalized_at"])
        created = auto_submit_drafts(attempt)
    logger.info("attempt %s finalized; %s auto-submissions", attempt_id, len(created))
    return len(created)


@shared_task
def sweep_expired_attempts():
    """Finalize every attempt whose deadline passed, even if no browser is open."""
    from assessments.models import Attempt

    expired = Attempt.objects.filter(finalized_at__isnull=True, deadline__lte=timezone.now()).values_list("pk", flat=True)
    total = 0
    for attempt_id in list(expired):
        total += finalize_attempt(attempt_id) or 0
    return total


@shared_task(acks_late=True)
def check_similarity(assessment_id, threshold=None):
    """Recompute code-similarity matches for one test (started by its teacher)."""
    from assessments.models import Assessment
    from submissions.similarity import DEFAULT_THRESHOLD, check_assessment

    assessment = Assessment.objects.filter(pk=assessment_id).first()
    if assessment is None:
        return 0
    count = check_assessment(assessment, DEFAULT_THRESHOLD if threshold is None else threshold)
    logger.info("Similarity check for test %s stored %s matches", assessment_id, count)
    return count
