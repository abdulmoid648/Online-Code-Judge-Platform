"""The student's submission page, the statement preview and the teacher and administrator dashboards."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from aijudge.models import AIReview
from assessments.models import Assessment, AssessmentProblem, Attempt
from problems.models import Problem
from problems.models import TestCase as ProblemCase
from submissions.models import CaseResult, Submission
from submissions.overview import teacher_overview

User = get_user_model()
PASSWORD = "Strong-Password-473!"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class OverviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(email, role):
            return User.objects.create_user(email=email, password=PASSWORD, role=role, email_verified=True)

        cls.teacher, cls.other_teacher = user("t@example.com", "teacher"), user("t2@example.com", "teacher")
        cls.student, cls.other_student = user("s@example.com", "student"), user("s2@example.com", "student")
        cls.problem = Problem.objects.create(title="Adding", statement="x", created_by=cls.teacher, status="published")
        now = timezone.now()
        cls.test = Assessment.objects.create(owner=cls.teacher, title="Quiz one", starts_at=now - timedelta(hours=1),
                                             ends_at=now + timedelta(hours=1), duration_minutes=60,
                                             allowed_languages=["python"])
        AssessmentProblem.objects.create(assessment=cls.test, problem=cls.problem)
        cls.attempt = Attempt.objects.create(assessment=cls.test, student=cls.student,
                                             deadline=now + timedelta(hours=1))
        cls.submission = Submission.objects.create(
            attempt=cls.attempt, student=cls.student, problem=cls.problem, kind="submit", language="python",
            code="print('mine')", status="finished", verdict="WA", passed_count=1, total_count=2, final_score="41.25",
            needs_review=True, feedback="Teacher words")
        for position, (visibility, verdict) in enumerate((("public", "AC"), ("hidden", "WA"))):
            case = ProblemCase.objects.create(problem=cls.problem, name="SECRET-NAME", input_text="SECRET-IN",
                                              expected_output="SECRET-OUT", visibility="hidden", position=position)
            CaseResult.objects.create(submission=cls.submission, test_case=case, position=position,
                                      visibility=visibility, verdict=verdict, time_ms=98765,
                                      stdout_excerpt="SECRET-GOT" if visibility == "hidden" else "public-got",
                                      stderr_excerpt="SECRET-ERR" if visibility == "hidden" else "")
        ProblemCase.objects.filter(position=0).update(visibility="public", name="shown", input_text="pub-in",
                                                      expected_output="pub-out")
        AIReview.objects.create(submission=cls.submission, status="done", result={"reasoning": "AI words", "score": 40})

    def page(self, submission=None):
        return self.client.get(reverse("assessments:submission", args=[(submission or self.submission).pk]))

    def test_a_student_opens_only_their_own_submissions(self):
        run = Submission.objects.create(attempt=self.attempt, student=self.student, problem=self.problem, kind="run",
                                        language="python", code="print('a run')", status="finished")
        self.client.force_login(self.student)
        self.assertContains(self.page(), "print(&#x27;mine&#x27;)")
        self.assertEqual(self.page(run).status_code, 404)
        self.client.force_login(self.other_student)
        self.assertEqual(self.page().status_code, 404)
        self.client.force_login(self.teacher)
        self.assertEqual(self.page().status_code, 403)

    def test_hidden_cases_marks_and_feedback_stay_private(self):
        self.client.force_login(self.student)
        response = self.page()
        self.assertNotContains(response, "SECRET")
        self.assertContains(response, "98765", count=1)  # the public case only: a hidden one shows no timing
        for later in ("41.25", "Teacher words", "AI words"):
            self.assertNotContains(response, later)
        self.assertNotContains(self.client.get(reverse("assessments:student_home")), "41.25")

        Assessment.objects.filter(pk=self.test.pk).update(results_released_at=timezone.now(), show_ai_feedback=True)
        response = self.page()
        self.assertNotContains(response, "SECRET")
        for now_shown in ("41.25", "Teacher words", "AI words"):
            self.assertContains(response, now_shown)

        Assessment.objects.filter(pk=self.test.pk).update(show_ai_feedback=False)
        self.assertNotContains(self.page(), "AI words")

    def test_the_preview_is_for_staff_and_is_sanitised(self):
        url, text = reverse("problems:preview"), {"text": "**bold** <script>alert(1)</script><img src=x onerror=y>"}
        self.client.force_login(self.teacher)
        html = self.client.post(url, text).json()["html"]
        self.assertIn("<strong>bold</strong>", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(url, text).status_code, 403)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.teacher)
        self.assertEqual(strict.post(url, text).status_code, 403)

    def test_a_teacher_sees_only_their_own_work(self):
        mine, theirs = teacher_overview(self.teacher), teacher_overview(self.other_teacher)
        self.assertEqual((mine["problems"], mine["tests"], mine["open_tests"], mine["flagged_count"]), (1, 1, 1, 1))
        self.assertEqual((theirs["problems"], theirs["tests"], theirs["open_tests"], theirs["flagged_count"]),
                         (0, 0, 0, 0))
        self.assertEqual((list(theirs["recent"]), list(theirs["flagged"]), list(theirs["current_tests"])), ([], [], []))
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("accounts:teacher_portal")), "Quiz one")
        self.client.force_login(self.other_teacher)
        response = self.client.get(reverse("accounts:teacher_portal"))
        self.assertNotContains(response, "Quiz one")
        self.assertNotContains(response, "s@example.com")

    def test_the_test_list_counts_each_participant_once(self):
        other = Problem.objects.create(title="Second", statement="x", created_by=self.teacher, status="published")
        AssessmentProblem.objects.create(assessment=self.test, problem=other, order=1)
        self.client.force_login(self.teacher)
        row = self.client.get(reverse("assessments:manage_list")).context["assessments"][0]
        self.assertEqual((row.problem_count, row.attempt_count), (2, 1))

    def test_export_and_analytics_use_the_marks_after_the_penalty(self):
        """The results page takes the wrong-attempt penalty off; the CSV file and the averages must agree with it."""
        Assessment.objects.filter(pk=self.test.pk).update(wrong_attempt_penalty_percent=10)
        Submission.objects.create(attempt=self.attempt, student=self.student, problem=self.problem, kind="submit",
                                  language="python", code="x", status="finished", verdict="AC", final_score="100")
        self.client.force_login(self.teacher)
        pages = {name: self.client.get(reverse(f"submissions:{name}", args=[self.test.pk]))
                 for name in ("results", "results_csv", "analytics")}
        self.assertContains(pages["results"], "90.00")
        self.assertEqual(pages["results_csv"].content.decode("utf-8-sig").splitlines()[1],
                         "s@example.com,90.00,AC,90.00")
        self.assertEqual(str(pages["analytics"].context["stats"]["problems"][0]["average"]), "90.00")

    def test_the_admin_dashboard_works_with_the_runner_and_workers_down(self):
        self.client.force_login(User.objects.create_superuser(email="a@example.com", password=PASSWORD))
        with override_settings(RUNNER_URL="http://127.0.0.1:9"):
            response = self.client.get(reverse("accounts:admin_portal"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["runner_ok"])
