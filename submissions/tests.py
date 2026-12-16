from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assessments.models import Assessment, AssessmentProblem, Attempt
from problems.models import Problem
from submissions.models import Submission
from submissions.scoring import execution_score, final_score, pick_counted

User = get_user_model()
PASSWORD = "Strong-Password-473!"


class ScoringTests(SimpleTestCase):
    cases = [("public", 1, True), ("hidden", 2, True), ("hidden", 2, False), ("hidden", 1, True)]

    def test_partial_counts_hidden_points_only_by_default(self):
        self.assertEqual(execution_score(self.cases, scoring_mode="partial", score_public_cases=False),
                         Decimal("0.6000"))
        self.assertEqual(execution_score(self.cases, scoring_mode="partial", score_public_cases=True),
                         Decimal("0.6667"))

    def test_all_or_nothing(self):
        self.assertEqual(execution_score(self.cases, scoring_mode="all_or_nothing", score_public_cases=False), 0)
        passing = [(v, p, True) for v, p, _ in self.cases]
        self.assertEqual(execution_score(passing, scoring_mode="all_or_nothing", score_public_cases=False), 1)

    def test_no_scored_cases_gives_zero(self):
        self.assertEqual(execution_score([("public", 1, True)], scoring_mode="partial", score_public_cases=False), 0)

    def test_final_score_combines_with_teacher_weight(self):
        self.assertEqual(final_score(exec_score=Decimal("0.5"), marks=100, ai_weight_percent=20, ai_score=80),
                         (Decimal("56.00"), False))
        self.assertEqual(final_score(exec_score=1, marks=50), (Decimal("50.00"), False))

    def test_missing_ai_uses_tests_only_and_flags_review(self):
        self.assertEqual(final_score(exec_score=Decimal("0.5"), marks=100, ai_weight_percent=30, ai_score=None),
                         (Decimal("50.00"), True))

    def test_best_and_last_policies_respect_overrides(self):
        now = timezone.now()
        a = SimpleNamespace(pk=1, status="finished", created_at=now, effective_score=Decimal(80))
        b = SimpleNamespace(pk=2, status="finished", created_at=now + timedelta(seconds=1), effective_score=Decimal(40))
        c = SimpleNamespace(pk=3, status="queued", created_at=now + timedelta(seconds=2), effective_score=None)
        self.assertIs(pick_counted([a, b, c], "best"), a)
        self.assertIs(pick_counted([a, b, c], "last"), b)
        self.assertIsNone(pick_counted([c], "best"))


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class TeacherReviewTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher",
                                                email_verified=True)
        self.other = User.objects.create_user(email="o@example.com", password=PASSWORD, role="teacher",
                                              email_verified=True)
        self.student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student",
                                                email_verified=True)
        self.admin = User.objects.create_superuser(email="a@example.com", password=PASSWORD)
        self.problem = Problem.objects.create(title="P", statement="x", created_by=self.teacher, status="published",
                                              marks=50)
        now = timezone.now()
        self.assessment = Assessment.objects.create(owner=self.teacher, title="Quiz", starts_at=now - timedelta(hours=1),
                                                    ends_at=now + timedelta(hours=1), duration_minutes=60,
                                                    allowed_languages=["python"])
        AssessmentProblem.objects.create(assessment=self.assessment, problem=self.problem)
        self.attempt = Attempt.objects.create(assessment=self.assessment, student=self.student,
                                              deadline=now + timedelta(hours=1))
        self.submission = Submission.objects.create(
            attempt=self.attempt, student=self.student, problem=self.problem, kind="submit", language="python",
            code="print(1)", status="finished", verdict="WA", exec_score=Decimal("0.5"), final_score=Decimal(25),
        )

    def test_owner_sees_list_detail_and_results(self):
        self.client.force_login(self.teacher)
        for url in (reverse("submissions:assessment_list", args=[self.assessment.pk]),
                    reverse("submissions:detail", args=[self.submission.pk]),
                    reverse("submissions:results", args=[self.assessment.pk])):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_other_teacher_and_students_are_refused(self):
        urls = (reverse("submissions:assessment_list", args=[self.assessment.pk]),
                reverse("submissions:detail", args=[self.submission.pk]),
                reverse("submissions:results", args=[self.assessment.pk]))
        for user in (self.other, self.student):
            self.client.force_login(user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 403, (user.email, url))
        self.client.force_login(self.student)
        response = self.client.post(reverse("submissions:override", args=[self.submission.pk]), {"score": "50"})
        self.assertEqual(response.status_code, 403)

    def test_override_is_validated_and_audited(self):
        self.client.force_login(self.teacher)
        url = reverse("submissions:override", args=[self.submission.pk])
        self.client.post(url, {"score": "70", "feedback": "x"})
        self.submission.refresh_from_db()
        self.assertIsNone(self.submission.override_score)
        self.client.post(url, {"score": "45.5", "feedback": "Good work"})
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.effective_score, Decimal("45.50"))
        self.assertEqual(self.submission.feedback, "Good work")

    def test_rejudge_starts_a_new_generation(self):
        self.client.force_login(self.teacher)
        with self.captureOnCommitCallbacks(execute=False):
            self.client.post(reverse("submissions:rejudge", args=[self.submission.pk]))
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.judge_generation, 1)
        self.assertEqual(self.submission.status, "queued")

    def test_release_emails_students_once_and_shows_scores(self):
        self.client.force_login(self.student)
        page = self.client.get(reverse("assessments:attempt", args=[self.attempt.pk]))
        self.assertNotContains(page, "Total:")
        self.client.force_login(self.teacher)
        url = reverse("submissions:release", args=[self.assessment.pk])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Results released", mail.outbox[0].subject)
        self.client.force_login(self.student)
        page = self.client.get(reverse("assessments:attempt", args=[self.attempt.pk]))
        self.assertContains(page, "Total: 25")

    def test_queue_page_is_admin_only(self):
        url = reverse("submissions:queue")
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Queued")
