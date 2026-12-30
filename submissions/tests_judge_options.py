"""Per-problem "stop at the first failed case" (PBL 3.4) and the optional wrong-attempt penalty (PBL 3.5)."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from judge.runner_client import BatchResult
from submissions.models import Submission
from submissions.scoring import counted_score
from submissions.serializers import student_view
from submissions.tasks import judge_submission
from submissions.tests_judging import PASSWORD, JudgingFixture, run_in_worker

# The program "answers" 1 for every input except "2", so the second case fails.
ANSWERS = {"1": "1\n", "2": "wrong\n", "3": "3\n"}


def fake_execute(*, stdins, **_):
    return BatchResult(compile_ok=True, runs=[{"stdout": ANSWERS.get(stdin, ""), "exit_code": 0, "cpu_ms": 1,
                                               "memory_kb": 100} for stdin in stdins])


class StopAtFirstFailureTests(JudgingFixture):
    def setUp(self):
        super().setUp()
        self.problem.test_cases.all().delete()
        for position, value in enumerate(("1", "2", "3")):
            self.problem.test_cases.create(name=f"h{value}", input_text=value, expected_output=value,
                                           visibility="hidden", position=position)

    def judge(self, submission):
        with mock.patch("submissions.tasks.HttpRunner") as client:
            client.return_value.execute.side_effect = fake_execute
            run_in_worker(judge_submission, submission.pk, submission.judge_generation)
        submission.refresh_from_db()
        return client.return_value.execute.call_args_list

    def test_later_cases_are_never_run_once_one_fails(self):
        self.problem.stop_at_first_failure = True
        self.problem.save()
        submission = self.submission()
        calls = self.judge(submission)
        self.assertEqual([call.kwargs["stdins"] for call in calls], [["1"], ["2"]])  # case 3 never reached the runner
        self.assertEqual((submission.verdict, submission.passed_count, submission.total_count), ("WA", 1, 3))
        self.assertEqual(submission.exec_score, Decimal("0.3333"))  # the case not run counts as failed
        rows = list(submission.case_results.order_by("position").values_list("verdict", flat=True))
        self.assertEqual(rows, ["AC", "WA", ""])

    def test_the_student_sees_not_run_and_nothing_else_about_the_skipped_case(self):
        self.problem.stop_at_first_failure = True
        self.problem.save()
        submission = self.submission()
        self.judge(submission)
        skipped = student_view(submission, include_results=True)["cases"][2]
        self.assertEqual((skipped["verdict_label"], skipped["visibility"]), ("Not run", "hidden"))
        self.assertNotIn("input", skipped)

    def test_by_default_every_case_runs_in_one_call(self):
        submission = self.submission()
        calls = self.judge(submission)
        self.assertEqual([call.kwargs["stdins"] for call in calls], [["1", "2", "3"]])
        self.assertEqual((submission.verdict, submission.passed_count, submission.total_count), ("WA", 2, 3))

    def test_an_accepted_submission_still_runs_every_case(self):
        self.problem.stop_at_first_failure = True
        self.problem.save()
        self.problem.test_cases.filter(input_text="2").update(expected_output="wrong")
        submission = self.submission()
        self.assertEqual(len(self.judge(submission)), 3)
        self.assertEqual((submission.verdict, submission.passed_count), ("AC", 3))

    def test_the_teacher_can_switch_it_on_in_the_problem_form(self):
        self.client.login(email="t@example.com", password=PASSWORD)
        page = self.client.get(reverse("problems:edit", args=[self.problem.pk]))
        self.assertContains(page, 'name="stop_at_first_failure"')


class PenaltyTests(JudgingFixture):
    def item(self, verdict, seconds, score=None, override=None):
        return SimpleNamespace(pk=seconds, status="finished", verdict=verdict,
                               created_at=timezone.now() + timedelta(seconds=seconds),
                               effective_score=override if override is not None else score, override_score=override)

    def test_each_wrong_attempt_before_the_counted_one_costs_marks(self):
        items = [self.item("WA", 1, Decimal(0)), self.item("RE", 2, Decimal(0)), self.item("AC", 3, Decimal(100)),
                 self.item("WA", 4, Decimal(0))]
        self.assertEqual(counted_score(items[2], items, penalty_percent=10, marks=100), Decimal("80.00"))

    def test_internal_errors_are_never_penalised(self):
        items = [self.item("IE", 1), self.item("AC", 2, Decimal(100))]
        self.assertEqual(counted_score(items[1], items, penalty_percent=10, marks=100), Decimal(100))

    def test_the_penalty_never_takes_the_score_below_zero(self):
        items = [self.item("WA", n, Decimal(0)) for n in range(5)] + [self.item("AC", 9, Decimal(30))]
        self.assertEqual(counted_score(items[-1], items, penalty_percent=25, marks=100), Decimal(0))

    def test_no_penalty_by_default_or_on_a_teachers_mark(self):
        items = [self.item("WA", 1, Decimal(0)), self.item("AC", 2, Decimal(100))]
        self.assertEqual(counted_score(items[1], items, penalty_percent=0, marks=100), Decimal(100))
        overridden = [self.item("WA", 1, Decimal(0)), self.item("AC", 2, override=Decimal(95))]
        self.assertEqual(counted_score(overridden[1], overridden, penalty_percent=50, marks=100), Decimal(95))

    def test_results_page_and_student_page_show_the_penalised_score(self):
        self.assessment.wrong_attempt_penalty_percent = 10
        self.assessment.results_released_at = timezone.now()
        self.assessment.save()
        self.submission(status="finished", verdict="WA", final_score=Decimal(0))
        best = self.submission(status="finished", verdict="AC", final_score=Decimal(100))
        Submission.objects.filter(pk=best.pk).update(created_at=timezone.now() + timedelta(seconds=5))
        self.client.login(email="t@example.com", password=PASSWORD)
        self.assertContains(self.client.get(reverse("submissions:results", args=[self.assessment.pk])), "90.00")
        self.client.login(email="s@example.com", password=PASSWORD)
        page = self.client.get(reverse("assessments:attempt", args=[self.attempt.pk]))
        self.assertContains(page, "Total: 90.00")
