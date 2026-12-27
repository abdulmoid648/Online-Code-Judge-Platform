"""An Internal Error is a platform fault: it is retried and never costs the student marks (PBL 3.4)."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from celery.exceptions import Retry
from django.utils import timezone

from assessments.services import create_submission
from judge.runner_client import BatchResult
from submissions.models import Submission
from submissions.scoring import pick_counted
from submissions.tasks import MAX_RUNNER_RETRIES, judge_submission
from submissions.tests_judging import JudgingFixture, run_in_worker

OK = {"stdout": "1\n", "exit_code": 0, "cpu_ms": 5, "memory_kb": 1000}
FAULT = {"internal_error": True}


class InternalErrorTests(JudgingFixture):
    def setUp(self):
        super().setUp()
        for position in (1, 2):
            self.problem.test_cases.create(name=f"h{position}", input_text="1", expected_output="1",
                                           visibility="hidden", position=position)

    def judge(self, submission, runs, retries=0):
        with mock.patch("submissions.tasks.HttpRunner") as client, \
                mock.patch.object(judge_submission, "retry", side_effect=Retry()) as retry:
            client.return_value.execute.return_value = BatchResult(compile_ok=True, runs=runs)
            try:
                run_in_worker(judge_submission, submission.pk, submission.judge_generation, retries=retries)
            except Retry:
                pass
        submission.refresh_from_db()
        return retry

    def assert_platform_fault(self, submission):
        self.assertEqual((submission.status, submission.verdict), ("finished", "IE"))
        self.assertIsNone(submission.exec_score)
        self.assertIsNone(submission.final_score)
        self.assertTrue(submission.needs_review)
        self.assertFalse(submission.case_results.exists())

    def test_a_fault_on_some_cases_is_retried_not_scored(self):
        submission = self.submission()
        retry = self.judge(submission, [OK, FAULT, OK])
        retry.assert_called_once()
        self.assertEqual((submission.status, submission.verdict), ("running", ""))
        self.assertIsNone(submission.exec_score)

    def test_a_lasting_fault_on_some_cases_ends_as_internal_error_never_wrong_answer(self):
        submission = self.submission()
        self.judge(submission, [OK, FAULT, OK], retries=MAX_RUNNER_RETRIES).assert_not_called()
        self.assert_platform_fault(submission)

    def test_a_fault_on_every_case_is_retried_then_an_internal_error(self):
        submission = self.submission()
        self.judge(submission, [FAULT] * 3).assert_called_once()
        self.judge(submission, [FAULT] * 3, retries=MAX_RUNNER_RETRIES).assert_not_called()
        self.assert_platform_fault(submission)

    def test_a_short_reply_from_the_runner_is_never_accepted(self):
        submission = self.submission()
        self.judge(submission, [OK]).assert_called_once()  # three cases, one result
        self.assertNotEqual(submission.verdict, "AC")
        self.judge(submission, [OK], retries=MAX_RUNNER_RETRIES)
        self.assert_platform_fault(submission)

    def test_a_clean_run_is_still_judged_normally(self):
        submission = self.submission()
        self.judge(submission, [OK] * 3).assert_not_called()
        self.assertEqual((submission.verdict, submission.exec_score, submission.needs_review),
                         ("AC", Decimal(1), False))


class InternalErrorScoringTests(JudgingFixture):
    def finished(self, verdict, score, seconds, **fields):
        submission = self.submission(status="finished", verdict=verdict, final_score=score, **fields)
        Submission.objects.filter(pk=submission.pk).update(created_at=timezone.now() + timedelta(seconds=seconds))
        return Submission.objects.get(pk=submission.pk)

    def test_an_internal_error_never_replaces_a_real_result(self):
        earlier = self.finished("WA", Decimal(40), 0)
        later = self.finished("IE", None, 1)
        for policy in ("best", "last"):
            self.assertEqual(pick_counted([earlier, later], policy), earlier, policy)
        self.assertIsNone(pick_counted([later], "last"))

    def test_an_internal_error_counts_once_a_teacher_sets_a_mark(self):
        earlier = self.finished("WA", Decimal(40), 0)
        overridden = self.finished("IE", None, 1, override_score=Decimal(90))
        self.assertEqual(pick_counted([earlier, overridden], "last"), overridden)

    def test_an_internal_error_does_not_use_up_a_submission(self):
        self.assessment.max_submissions_per_problem = 1
        self.assessment.save()
        self.finished("IE", None, 0)
        with mock.patch("submissions.tasks.enqueue_judging"):
            create_submission(self.attempt, self.problem, kind="submit", language="python", code="print(1)")
        self.assertEqual(self.attempt.submissions.filter(kind="submit").count(), 2)
