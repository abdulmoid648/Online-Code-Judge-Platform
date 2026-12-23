import json
from datetime import UTC, datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assessments.models import Assessment, AssessmentProblem, Attempt, Draft
from judge.runner_client import BatchResult, RunnerUnavailable
from problems.models import Problem
from problems.models import TestCase as ProblemCase
from submissions.models import Submission
from submissions.tasks import finalize_attempt, sweep_expired_attempts

User = get_user_model()
PASSWORD = "Strong-Password-473!"
HIDDEN_INPUT = "hidden-input-5d1e"
HIDDEN_OUTPUT = "hidden-output-8b2c"
LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "assessments-tests"}}


def run_facts(stdout="", **overrides):
    facts = {"stdout": stdout, "output_truncated": False, "exit_code": 0, "signal": None, "timed_out": False,
             "cpu_ms": 5, "wall_ms": 10, "memory_kb": 9000, "oom_killed": False, "stderr": "", "internal_error": False}
    facts.update(overrides)
    return facts


class FakeRunner:
    """Stands in for the sandbox: 'correct' code echoes the expected answer, anything else is wrong.

    It never executes anything. It records every request so tests can check what was sent.
    """

    calls = []
    answers = {}  # stdin -> expected output, filled in by the test's setUp

    def __init__(self, *args, **kwargs):
        pass

    def execute(self, *, language, source, stdins, time_limit_ms, memory_limit_mb):
        FakeRunner.calls.append({"language": language, "source": source, "stdins": list(stdins)})
        if "SYNTAX ERROR" in source:
            return BatchResult(compile_ok=False, compile_output="SyntaxError: invalid syntax")
        if "RUNNER DOWN" in source:
            raise RunnerUnavailable("down")
        runs = []
        for stdin in stdins:
            if "CORRECT" in source:
                runs.append(run_facts(stdout=FakeRunner.answers.get(stdin, f"echo {stdin}"), stderr=f"debug {stdin}"))
            else:
                runs.append(run_facts(stdout="nope", stderr=f"debug {stdin}"))
        return BatchResult(compile_ok=True, runs=runs)


@override_settings(CACHES=LOCMEM, RUNS_PER_MINUTE=100)
@mock.patch("submissions.tasks.HttpRunner", FakeRunner)
class AssessmentFlowTests(TestCase):
    def setUp(self):
        FakeRunner.calls = []
        self.teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher",
                                                email_verified=True)
        self.student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student",
                                                email_verified=True)
        self.other_student = User.objects.create_user(email="s2@example.com", password=PASSWORD, role="student",
                                                      email_verified=True)
        self.problem = Problem.objects.create(
            title="Echo", statement="Print **it**.<script>alert(1)</script>", created_by=self.teacher,
            status=Problem.Status.PUBLISHED, reference_solution="x",
        )
        for index in range(2):
            ProblemCase.objects.create(problem=self.problem, name=f"p{index}", input_text=f"in-public-{index}",
                                       expected_output=f"out-public-{index}", visibility="public", position=index)
        for index in range(3):
            ProblemCase.objects.create(problem=self.problem, name=f"h{index}", input_text=f"{HIDDEN_INPUT}-in-{index}",
                                       expected_output=f"{HIDDEN_OUTPUT}-{index}", visibility="hidden",
                                       position=10 + index, points=2)
        now = timezone.now()
        self.assessment = Assessment.objects.create(
            owner=self.teacher, title="Quiz", starts_at=now - timedelta(minutes=5), ends_at=now + timedelta(hours=2),
            duration_minutes=30, allowed_languages=["python", "cpp"], max_submissions_per_problem=3,
        )
        AssessmentProblem.objects.create(assessment=self.assessment, problem=self.problem)
        FakeRunner.answers = {case.input_text: case.expected_output for case in self.problem.test_cases.all()}

    # ---------------------------------------------------------------- helpers
    def join(self, code=None, password=""):
        return self.client.post(reverse("assessments:join"),
                                {"access_code": code or self.assessment.access_code, "password": password})

    def start(self, student=None):
        self.client.force_login(student or self.student)
        self.join()
        return Attempt.objects.get(assessment=self.assessment, student=student or self.student)

    def api(self, name, attempt, payload):
        url = reverse(f"assessments:{name}", args=[attempt.pk, self.problem.pk])
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, json.dumps(payload), content_type="application/json")

    def detail(self, submission_id):
        return self.client.get(reverse("assessments:api_submission", args=[submission_id])).json()

    # ---------------------------------------------------------------- joining
    def test_join_with_code_sets_deadline_from_duration(self):
        attempt = self.start()
        self.assertAlmostEqual((attempt.deadline - attempt.started_at).total_seconds(), 30 * 60, delta=2)
        self.assertTrue(attempt.is_active())

    def test_deadline_is_capped_by_window_end(self):
        self.assessment.ends_at = timezone.now() + timedelta(minutes=10)
        self.assessment.save()
        attempt = self.start()
        self.assertLessEqual(attempt.deadline, self.assessment.ends_at)

    def test_join_refusals(self):
        self.client.force_login(self.student)
        self.join(code="WRONGCODE")
        self.assertFalse(Attempt.objects.exists())

        self.assessment.set_password("open-sesame")
        self.assessment.save()
        self.join(password="wrong")
        self.assertFalse(Attempt.objects.exists())

        self.assessment.starts_at = timezone.now() + timedelta(hours=1)
        self.assessment.save()
        self.join(password="open-sesame")
        self.assertFalse(Attempt.objects.exists())

        self.assessment.starts_at = timezone.now() - timedelta(hours=3)
        self.assessment.ends_at = timezone.now() - timedelta(minutes=1)
        self.assessment.save()
        self.join(password="open-sesame")
        self.assertFalse(Attempt.objects.exists())

    def test_password_and_assignment_rules(self):
        self.assessment.set_password("open-sesame")
        self.assessment.open_to_code = False
        self.assessment.save()
        self.client.force_login(self.student)
        self.join(password="open-sesame")
        self.assertFalse(Attempt.objects.exists(), "code joining is off and the student is not assigned")

        self.assessment.assigned_students.add(self.student)
        self.client.post(reverse("assessments:start_assigned", args=[self.assessment.pk]), {"password": "open-sesame"})
        self.assertTrue(Attempt.objects.filter(student=self.student).exists())

    def test_rejoining_resumes_the_same_attempt(self):
        first = self.start()
        self.join()
        self.assertEqual(Attempt.objects.filter(student=self.student).count(), 1)
        self.assertEqual(Attempt.objects.get(student=self.student).deadline, first.deadline)

    def test_teachers_cannot_join_or_use_student_pages(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.join().status_code, 403)
        self.assertEqual(self.client.get(reverse("assessments:student_home")).status_code, 403)

    def test_students_cannot_reach_test_management(self):
        self.client.force_login(self.student)
        for url in (reverse("assessments:manage_list"), reverse("assessments:manage_create"),
                    reverse("assessments:manage_detail", args=[self.assessment.pk])):
            self.assertEqual(self.client.get(url).status_code, 403)

    # ---------------------------------------------------------------- solve view and drafts
    def test_solve_page_renders_sanitized_statement_and_only_public_examples(self):
        attempt = self.start()
        response = self.client.get(reverse("assessments:solve", args=[attempt.pk, self.problem.pk]))
        self.assertContains(response, "<strong>it</strong>")
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "in-public-0")
        self.assertContains(response, "out-public-1")
        self.assertNotContains(response, HIDDEN_INPUT)
        self.assertNotContains(response, HIDDEN_OUTPUT)

    def test_other_students_attempt_is_not_found(self):
        attempt = self.start()
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(reverse("assessments:solve", args=[attempt.pk, self.problem.pk])).status_code,
                         404)
        self.assertEqual(self.client.get(reverse("assessments:attempt", args=[attempt.pk])).status_code, 404)
        self.assertEqual(self.api("api_draft", attempt, {"language": "python", "code": "x"}).status_code, 404)

    def test_problem_outside_the_test_is_not_found(self):
        attempt = self.start()
        other = Problem.objects.create(title="Other", statement="x", created_by=self.teacher, status="published")
        url = reverse("assessments:solve", args=[attempt.pk, other.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_autosave_restores_and_enforces_rules(self):
        attempt = self.start()
        self.assertEqual(self.api("api_draft", attempt, {"language": "python", "code": "print(1)\r\n"}).status_code, 200)
        self.assertEqual(Draft.objects.get(attempt=attempt).code, "print(1)\n")
        response = self.client.get(reverse("assessments:solve", args=[attempt.pk, self.problem.pk]))
        self.assertContains(response, "print(1)")
        self.assertEqual(self.api("api_draft", attempt, {"language": "javascript", "code": "x"}).status_code, 400)
        self.assertEqual(self.api("api_draft", attempt, {"language": "python", "code": "x" * 70_000}).status_code, 400)
        Attempt.objects.filter(pk=attempt.pk).update(deadline=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.api("api_draft", attempt, {"language": "python", "code": "late"}).status_code, 403)

    # ---------------------------------------------------------------- run and submit
    def test_run_uses_public_cases_and_custom_input_only(self):
        attempt = self.start()
        response = self.api("api_run", attempt, {"language": "python", "code": "CORRECT", "custom_input": "in-mine"})
        self.assertEqual(response.status_code, 202)
        sent = FakeRunner.calls[-1]["stdins"]
        self.assertEqual(sent, ["in-public-0", "in-public-1", "in-mine"])
        result = self.detail(response.json()["id"])
        self.assertEqual(result["status"], "finished")
        self.assertEqual(result["verdict"], "AC")
        self.assertEqual(result["cases"][0]["expected_output"], "out-public-0")
        self.assertEqual(result["cases"][2]["visibility"], "custom")
        self.assertEqual(result["cases"][2]["stdout"], "echo in-mine")
        self.assertEqual(result["cases"][2]["input"], "in-mine")

    def test_submit_judges_every_case_and_hides_hidden_details(self):
        attempt = self.start()
        response = self.api("api_submit", attempt, {"language": "python", "code": "CORRECT"})
        submission = Submission.objects.get(pk=response.json()["id"])
        self.assertEqual(submission.verdict, "AC")
        self.assertEqual((submission.passed_count, submission.total_count), (5, 5))
        self.assertEqual(submission.exec_score, 1)
        body = self.client.get(reverse("assessments:api_submission", args=[submission.pk])).content.decode()
        self.assertNotIn(HIDDEN_INPUT, body)
        self.assertNotIn(HIDDEN_OUTPUT, body)
        hidden = [case for case in json.loads(body)["cases"] if case["visibility"] == "hidden"]
        self.assertEqual(len(hidden), 3)
        for case in hidden:
            self.assertEqual(set(case), {"index", "visibility", "verdict", "verdict_label"})

    def test_wrong_answer_scores_partially_and_stays_hidden(self):
        attempt = self.start()
        response = self.api("api_submit", attempt, {"language": "python", "code": "wrong"})
        submission = Submission.objects.get(pk=response.json()["id"])
        self.assertEqual(submission.verdict, "WA")
        self.assertEqual(submission.exec_score, 0)
        self.assertNotIn(HIDDEN_INPUT, json.dumps(self.detail(submission.pk)))

    def test_compile_error_and_runner_failure(self):
        attempt = self.start()
        response = self.api("api_submit", attempt, {"language": "python", "code": "SYNTAX ERROR"})
        result = self.detail(response.json()["id"])
        self.assertEqual(result["verdict"], "CE")
        self.assertIn("SyntaxError", result["compile_output"])
        self.assertEqual(Submission.objects.get(pk=response.json()["id"]).final_score, 0)
        response = self.api("api_submit", attempt, {"language": "python", "code": "RUNNER DOWN"})
        self.assertEqual(self.detail(response.json()["id"])["verdict"], "IE")

    def test_submission_limit_and_one_in_progress(self):
        attempt = self.start()
        Submission.objects.create(attempt=attempt, student=self.student, problem=self.problem, kind="submit",
                                  language="python", code="x")
        self.assertEqual(self.api("api_submit", attempt, {"language": "python", "code": "CORRECT"}).status_code, 409)
        Submission.objects.update(status="finished")
        for _ in range(2):
            self.assertEqual(self.api("api_submit", attempt, {"language": "python", "code": "CORRECT"}).status_code, 202)
        response = self.api("api_submit", attempt, {"language": "python", "code": "CORRECT"})
        self.assertEqual(response.status_code, 403)
        self.assertIn("all 3 submissions", response.json()["error"])

    @override_settings(RUNS_PER_MINUTE=2)
    def test_runs_are_rate_limited(self):
        attempt = self.start()
        codes = [self.api("api_run", attempt, {"language": "python", "code": "CORRECT"}).status_code for _ in range(3)]
        self.assertEqual(codes, [202, 202, 429])

    def test_disallowed_language_and_expired_attempt_are_refused(self):
        attempt = self.start()
        self.assertEqual(self.api("api_submit", attempt, {"language": "javascript", "code": "CORRECT"}).status_code, 400)
        Attempt.objects.filter(pk=attempt.pk).update(deadline=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.api("api_submit", attempt, {"language": "python", "code": "CORRECT"}).status_code, 403)

    def test_history_lists_own_submissions_only(self):
        attempt = self.start()
        self.api("api_run", attempt, {"language": "python", "code": "CORRECT"})
        other_attempt = self.start(self.other_student)
        self.api("api_submit", other_attempt, {"language": "python", "code": "CORRECT"})
        mine = Submission.objects.get(student=self.student)
        self.assertEqual(self.client.get(reverse("assessments:api_submission", args=[mine.pk])).status_code, 404)
        url = reverse("assessments:api_submissions", args=[other_attempt.pk, self.problem.pk])
        self.assertEqual(len(self.client.get(url).json()["submissions"]), 1)

    # ---------------------------------------------------------------- deadline auto-submit
    def expire(self, attempt):
        Attempt.objects.filter(pk=attempt.pk).update(deadline=timezone.now() - timedelta(seconds=1))

    def test_sweep_auto_submits_latest_draft_once_without_a_browser(self):
        attempt = self.start()
        self.api("api_draft", attempt, {"language": "cpp", "code": "older"})
        self.api("api_draft", attempt, {"language": "python", "code": "CORRECT newest"})
        self.client.logout()  # no browser involved from here on
        self.expire(attempt)
        with self.captureOnCommitCallbacks(execute=True):
            first = sweep_expired_attempts()
        with self.captureOnCommitCallbacks(execute=True):
            second = sweep_expired_attempts()
            finalize_attempt(attempt.pk)
        self.assertEqual((first, second), (1, 0))
        auto = Submission.objects.get(attempt=attempt)
        self.assertTrue(auto.is_auto)
        self.assertEqual((auto.language, auto.code), ("python", "CORRECT newest"))
        self.assertEqual(auto.verdict, "AC")
        attempt.refresh_from_db()
        self.assertIsNotNone(attempt.finalized_at)

    def test_deadline_task_before_the_deadline_does_nothing(self):
        attempt = self.start()
        self.api("api_draft", attempt, {"language": "python", "code": "CORRECT"})
        self.assertEqual(finalize_attempt(attempt.pk), 0)
        attempt.refresh_from_db()
        self.assertIsNone(attempt.finalized_at)

    def test_already_submitted_code_is_not_resubmitted(self):
        attempt = self.start()
        self.api("api_submit", attempt, {"language": "python", "code": "CORRECT"})
        self.expire(attempt)
        with self.captureOnCommitCallbacks(execute=True):
            sweep_expired_attempts()
        self.assertEqual(Submission.objects.filter(attempt=attempt, kind="submit").count(), 1)

    def test_finishing_early_closes_the_attempt(self):
        attempt = self.start()
        self.api("api_draft", attempt, {"language": "python", "code": "CORRECT"})
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("assessments:finish", args=[attempt.pk]))
        attempt.refresh_from_db()
        self.assertIsNotNone(attempt.finalized_at)
        self.assertEqual(Submission.objects.filter(attempt=attempt, is_auto=True).count(), 1)
        self.assertEqual(self.api("api_draft", attempt, {"language": "python", "code": "more"}).status_code, 403)


@override_settings(CACHES=LOCMEM)
class TeacherTestManagementTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher",
                                                email_verified=True)
        self.other = User.objects.create_user(email="o@example.com", password=PASSWORD, role="teacher",
                                              email_verified=True)
        self.student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student",
                                                email_verified=True)
        self.mine = Problem.objects.create(title="Mine", statement="x", created_by=self.teacher, status="published")
        self.draft = Problem.objects.create(title="Draft", statement="x", created_by=self.teacher)
        self.theirs = Problem.objects.create(title="Theirs", statement="x", created_by=self.other, status="published")

    def form_data(self, **overrides):
        data = {
            "title": "Midterm", "description": "", "starts_at": "2030-01-01T09:00", "ends_at": "2030-01-01T12:00",
            "duration_minutes": 60, "allowed_languages": ["python", "cpp", "javascript"], "open_to_code": "on",
            "assigned_students": [self.student.pk], "max_submissions_per_problem": 5, "scoring_mode": "partial",
            "score_policy": "best", "problems": [self.mine.pk], "password": "letmein",
        }
        data.update(overrides)
        return data

    def test_teacher_creates_test_with_own_published_problems(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("assessments:manage_create"), self.form_data())
        assessment = Assessment.objects.get()
        self.assertRedirects(response, reverse("assessments:manage_detail", args=[assessment.pk]))
        self.assertEqual(assessment.ordered_problems(), [self.mine])
        self.assertTrue(assessment.check_password("letmein"))
        self.assertNotEqual(assessment.password_hash, "letmein")
        self.assertEqual(list(assessment.assigned_students.all()), [self.student])

    def test_window_times_are_karachi_time(self):
        # No TIME_ZONE override here: this must fail if the project setting is missing.
        self.client.force_login(self.teacher)
        self.client.post(reverse("assessments:manage_create"), self.form_data())
        assessment = Assessment.objects.get()
        self.assertEqual(assessment.starts_at, datetime(2030, 1, 1, 4, 0, tzinfo=UTC))  # 09:00 in Karachi (UTC+5)
        self.assertEqual(assessment.ends_at, datetime(2030, 1, 1, 7, 0, tzinfo=UTC))
        page = self.client.get(reverse("assessments:manage_edit", args=[assessment.pk]))
        self.assertContains(page, 'value="2030-01-01T09:00"')  # shown back exactly as typed
        self.assertContains(page, "Times are in the Asia/Karachi time zone.")

    def test_draft_or_foreign_problems_are_rejected(self):
        self.client.force_login(self.teacher)
        for problem in (self.draft, self.theirs):
            response = self.client.post(reverse("assessments:manage_create"), self.form_data(problems=[problem.pk]))
            self.assertEqual(response.status_code, 200)
        self.assertFalse(Assessment.objects.exists())

    def test_window_must_end_after_start(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("assessments:manage_create"), self.form_data(ends_at="2030-01-01T08:00"))
        self.assertFalse(Assessment.objects.exists())

    def test_other_teacher_cannot_view_or_edit(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("assessments:manage_create"), self.form_data())
        assessment = Assessment.objects.get()
        self.client.force_login(self.other)
        for name in ("manage_detail", "manage_edit"):
            self.assertEqual(self.client.get(reverse(f"assessments:{name}", args=[assessment.pk])).status_code, 403)
