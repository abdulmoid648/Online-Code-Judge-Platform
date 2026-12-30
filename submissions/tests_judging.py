"""Judging when things go wrong: runner outages, stuck jobs, repeated messages, rejudging, failed email."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from celery.exceptions import Retry
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.emails import deliver_email
from accounts.models import AuditEvent, EmailLog
from assessments.models import Assessment, AssessmentProblem, Attempt
from judge.runner_client import BatchResult, RunnerUnavailable
from problems.models import Problem
from problems.models import TestCase as ProblemCase
from submissions.emails import send_results_released
from submissions.models import Submission
from submissions.signals import recover_after_restart
from submissions.tasks import MAX_RUNNER_RETRIES, judge_submission, requeue_stuck_submissions

User = get_user_model()
PASSWORD = "Strong-Password-473!"


def run_in_worker(task, *args, retries=0):
    """Run a task body as a real worker would. Tests are eager, and eager tasks skip their retry branch."""
    task.push_request(retries=retries, is_eager=False, called_directly=False)
    try:
        return task.run(*args)
    finally:
        task.pop_request()


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class JudgingFixture(TestCase):
    def setUp(self):
        def user(email, role):
            return User.objects.create_user(email=email, password=PASSWORD, role=role, email_verified=True)

        self.teacher, self.student = user("t@example.com", "teacher"), user("s@example.com", "student")
        self.problem, self.second = (
            Problem.objects.create(title=title, statement="x", created_by=self.teacher, status="published", marks=100)
            for title in ("First", "Second")
        )
        ProblemCase.objects.create(problem=self.problem, name="h", input_text="1", expected_output="1",
                                   visibility="hidden", position=0)
        now = timezone.now()
        self.assessment = Assessment.objects.create(
            owner=self.teacher, title="Quiz", starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1),
            duration_minutes=60, allowed_languages=["python"],
        )
        for problem in (self.problem, self.second):
            AssessmentProblem.objects.create(assessment=self.assessment, problem=problem)
        self.attempt = Attempt.objects.create(assessment=self.assessment, student=self.student,
                                              deadline=now + timedelta(hours=1))

    def submission(self, problem=None, *, age=None, **fields):
        values = {"kind": "submit", "status": "queued", "language": "python", "code": "print(1)"} | fields
        submission = Submission.objects.create(attempt=self.attempt, student=self.student,
                                               problem=problem or self.problem, **values)
        if age is not None:
            Submission.objects.filter(pk=submission.pk).update(created_at=timezone.now() - age)
        return submission


class RunnerOutageTests(JudgingFixture):
    def judge(self, submission, retries, **runner):
        with mock.patch("submissions.tasks.HttpRunner") as client, \
                mock.patch.object(judge_submission, "retry", side_effect=Retry()) as retry:
            client.return_value.execute.configure_mock(**runner)
            try:
                run_in_worker(judge_submission, submission.pk, submission.judge_generation, retries=retries)
            except Retry:
                pass
        submission.refresh_from_db()
        return retry

    def test_an_outage_is_retried_with_growing_delays_and_no_verdict(self):
        submission = self.submission()
        delays = []
        for attempt in range(MAX_RUNNER_RETRIES):
            retry = self.judge(submission, attempt, side_effect=RunnerUnavailable("down"))
            retry.assert_called_once()
            delays.append(retry.call_args.kwargs["countdown"])
            self.assertEqual((submission.status, submission.verdict), ("running", ""))
        self.assertEqual(delays, [2, 4, 8])

    def test_a_compile_step_that_fails_inside_the_runner_is_retried_too(self):
        broken = BatchResult(compile_ok=False, compile_internal_error=True)
        submission = self.submission()
        self.judge(submission, 0, return_value=broken).assert_called_once()
        self.assertEqual(submission.verdict, "")  # not a Compilation Error: the student did nothing wrong

    def test_after_the_last_retry_it_is_an_internal_error_without_a_score(self):
        submission = self.submission()
        retry = self.judge(submission, MAX_RUNNER_RETRIES, side_effect=RunnerUnavailable("down"))
        retry.assert_not_called()
        self.assertEqual((submission.status, submission.verdict), ("finished", "IE"))
        self.assertIsNone(submission.exec_score)
        self.assertIsNone(submission.final_score)


class RepeatedMessageTests(JudgingFixture):
    def test_finished_old_or_deleted_submissions_are_not_judged_again(self):
        finished = self.submission(status="finished", verdict="AC")
        rejudged = self.submission(judge_generation=1)
        with mock.patch("submissions.tasks.HttpRunner") as client:
            run_in_worker(judge_submission, finished.pk, 0)
            run_in_worker(judge_submission, rejudged.pk, 0)  # a message from before the rejudge
            run_in_worker(judge_submission, 999_999, 0)
        client.assert_not_called()
        finished.refresh_from_db()
        rejudged.refresh_from_db()
        self.assertEqual((finished.verdict, rejudged.status), ("AC", "queued"))


class StuckSubmissionTests(JudgingFixture):
    def test_only_old_unfinished_submissions_are_queued_again(self):
        old = timedelta(minutes=11)
        queued = self.submission(age=old)
        running = self.submission(age=old, status="running", judge_generation=2)
        self.submission(age=old, status="finished", verdict="AC")
        self.submission(age=timedelta(minutes=9))
        with mock.patch.object(judge_submission, "delay") as delay:
            self.assertEqual(requeue_stuck_submissions(), 2)
        self.assertCountEqual([call.args for call in delay.call_args_list], [(queued.pk, 0), (running.pk, 2)])

    def test_a_restarted_worker_recovers_jobs_and_expired_attempts(self):
        with mock.patch("submissions.tasks.requeue_stuck_submissions.delay") as requeue, \
                mock.patch("submissions.tasks.sweep_expired_attempts.delay") as sweep:
            recover_after_restart()
        requeue.assert_called_once_with(older_than_s=60)
        sweep.assert_called_once_with()


class RejudgeProblemTests(JudgingFixture):
    def test_every_submit_of_that_problem_is_rejudged_and_nothing_else(self):
        first, second = (self.submission(status="finished", verdict="WA") for _ in range(2))
        run = self.submission(kind="run", status="finished", verdict="WA")
        other = self.submission(self.second, status="finished", verdict="WA")
        self.client.force_login(self.teacher)
        with self.captureOnCommitCallbacks(execute=False):
            self.client.post(reverse("submissions:rejudge_problem", args=[self.assessment.pk, self.problem.pk]))
        state = {item.pk: (item.judge_generation, item.status) for item in Submission.objects.all()}
        self.assertEqual(state, {first.pk: (1, "queued"), second.pk: (1, "queued"),
                                 run.pk: (0, "finished"), other.pk: (0, "finished")})
        event = AuditEvent.objects.get(action="problem_rejudged")
        self.assertEqual((event.actor, event.details["count"]), (self.teacher, 2))


class SubmissionFilterTests(JudgingFixture):
    def test_teacher_can_narrow_the_list(self):
        wrong = self.submission(status="finished", verdict="WA", needs_review=True)
        right = self.submission(self.second, status="finished", verdict="AC")
        self.client.force_login(self.teacher)
        url = reverse("submissions:assessment_list", args=[self.assessment.pk])
        cases = [({"verdict": "WA"}, [wrong]), ({"verdict": "nonsense"}, [right, wrong]), ({"review": "1"}, [wrong]),
                 ({"problem": self.second.pk}, [right]), ({"student": "S@EXAMPLE"}, [right, wrong]),
                 ({"student": "nobody"}, [])]
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertCountEqual(self.client.get(url, query).context["submissions"], expected)


class FailedEmailTests(JudgingFixture):
    def test_results_are_released_even_when_the_email_fails(self):
        self.client.force_login(self.teacher)
        with mock.patch("accounts.emails.send_mail", side_effect=OSError("mail server down")), \
                self.assertLogs("accounts.emails", level="ERROR"), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("submissions:release", args=[self.assessment.pk]))
        self.assertEqual(response.status_code, 302)
        self.assessment.refresh_from_db()
        self.assertIsNotNone(self.assessment.results_released_at)
        self.assertTrue(AuditEvent.objects.filter(action="results_email_failed").exists())
        self.assertFalse(AuditEvent.objects.filter(action="results_email_sent").exists())

    def test_the_worker_retries_a_failed_results_email(self):
        log = send_results_released(self.assessment, self.student)
        with mock.patch("accounts.emails.send_mail", side_effect=OSError("mail server down")), \
                mock.patch.object(deliver_email, "retry", side_effect=Retry()) as retry, \
                self.assertRaises(Retry):
            run_in_worker(deliver_email, log.pk, log.subject, "body")
        self.assertEqual(retry.call_args.kwargs["countdown"], 30)
        log.refresh_from_db()
        self.assertEqual((log.status, log.attempts), (EmailLog.Status.QUEUED, 1))
        self.assertIn("mail server down", log.error)
        self.assertFalse(AuditEvent.objects.filter(action="results_email_failed").exists())

    def test_results_email_goes_to_the_student_and_names_the_test(self):
        with self.captureOnCommitCallbacks(execute=True):
            send_results_released(self.assessment, self.student)
        message = mail.outbox[0]
        self.assertEqual((message.to, message.subject), ([self.student.email], "Results released: Quiz"))
        self.assertIn("My tests", message.body)

    def test_registration_still_works_when_the_email_fails(self):
        with mock.patch("accounts.emails.send_mail", side_effect=OSError("mail server down")), \
                self.assertLogs("accounts.emails", level="ERROR"), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("accounts:register"), {
                "email": "new@example.com", "password1": "Another-Strong-Password-839!",
                "password2": "Another-Strong-Password-839!",
            })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.get(email="new@example.com").email_verified)
        self.assertTrue(AuditEvent.objects.filter(action="verification_email_failed").exists())


class ScoreAfterJudgingTests(JudgingFixture):
    def test_a_correct_run_through_the_worker_gets_full_marks(self):
        """Guards the helper above: the same path must judge normally when the runner is up."""
        facts = {"stdout": "1", "exit_code": 0}
        submission = self.submission()
        with mock.patch("submissions.tasks.HttpRunner") as client:
            client.return_value.execute.return_value = BatchResult(compile_ok=True, runs=[facts])
            run_in_worker(judge_submission, submission.pk, 0)
        submission.refresh_from_db()
        self.assertEqual((submission.verdict, submission.final_score), ("AC", Decimal("100.00")))
