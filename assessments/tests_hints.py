"""AI hints: the limit, the log, what the model is told, and who may read them. No real model is called."""

import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from aijudge.providers import MockProvider, ProviderError
from assessments.hints import generate_hint, parse_hint
from assessments.models import Assessment, AssessmentProblem, Attempt, Hint
from problems.models import Problem
from problems.models import TestCase as ProblemCase
from submissions.models import Submission

User = get_user_model()
GOOD = json.dumps({"hint": "Think about what happens when the list is empty."})


@override_settings(AI_ENABLED=True, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class HintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(email, role):
            return User.objects.create_user(email=email, password="Strong-Password-473!", role=role, email_verified=True)

        cls.teacher, cls.other_teacher = user("t@example.com", "teacher"), user("t2@example.com", "teacher")
        cls.student, cls.other_student = user("s@example.com", "student"), user("s2@example.com", "student")
        now = timezone.now()
        cls.assessment = Assessment.objects.create(
            owner=cls.teacher, title="Quiz", starts_at=now - timedelta(minutes=5), ends_at=now + timedelta(hours=1),
            duration_minutes=60, allowed_languages=["python"], max_hints=2,
        )
        cls.problems = []
        for number in range(2):
            problem = Problem.objects.create(
                title=f"P{number}", statement="Print the largest number.", created_by=cls.teacher, status="published",
                reference_solution="REFERENCE-SECRET", marking_notes="NOTES-SECRET",
            )
            ProblemCase.objects.create(problem=problem, name="h", input_text="HIDDEN-IN", expected_output="HIDDEN-OUT",
                                       visibility="hidden", position=0)
            AssessmentProblem.objects.create(assessment=cls.assessment, problem=problem, order=number)
            cls.problems.append(problem)
        cls.attempt = Attempt.objects.create(assessment=cls.assessment, student=cls.student,
                                             deadline=now + timedelta(hours=1))

    def setUp(self):
        self.client.force_login(self.student)

    def url(self, problem=0):
        return reverse("assessments:api_hints", args=[self.attempt.pk, self.problems[problem].pk])

    def ask(self, *replies, problem=0, code="print(1)", language="python"):
        """Ask for one hint with the model's replies fixed. Returns (response, provider)."""
        provider = MockProvider(replies)
        with mock.patch("assessments.hints.get_provider", return_value=provider), \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url(problem), json.dumps({"language": language, "code": code}),
                                        content_type="application/json")
        return response, provider

    def test_a_hint_is_delivered_and_logged(self):
        response, _ = self.ask(GOOD, code="x = 5")
        self.assertEqual(response.status_code, 202)
        shown = self.client.get(self.url()).json()
        self.assertEqual(shown["left"], 1)
        self.assertEqual([(h["status"], h["text"]) for h in shown["hints"]],
                         [("done", "Think about what happens when the list is empty.")])
        hint = Hint.objects.get()
        self.assertEqual((hint.attempt, hint.problem, hint.code, hint.model, hint.prompt_version, hint.raw_response),
                         (self.attempt, self.problems[0], "x = 5", "mock", "hint_v1", GOOD))

    def test_the_limit_covers_the_whole_test_not_each_problem(self):
        self.assertEqual(self.ask(GOOD, problem=0)[0].status_code, 202)
        self.assertEqual(self.ask(GOOD, problem=1)[0].status_code, 202)
        response, provider = self.ask(GOOD, problem=0)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(provider.prompts, [])
        self.assertEqual(Hint.objects.count(), 2)

    def test_the_prompt_has_no_hidden_data_or_identity(self):
        _, provider = self.ask(GOOD, code="# s@example.com\nprint(max(a))")
        prompt = provider.prompts[0]
        self.assertIn("Print the largest number.", prompt)
        self.assertIn("print(max(a))", prompt)
        for secret in ("HIDDEN-IN", "HIDDEN-OUT", "REFERENCE-SECRET", "NOTES-SECRET", "s@example.com"):
            self.assertNotIn(secret, prompt)

    def test_replies_with_code_are_refused(self):
        for text in ("```python\nx\n```", "Use def solve(n): here", "for x in items:\n    total += x", "int main() is wrong",
                     "a = b;", "Write print(max(a))", "", 5):
            with self.subTest(text=text):
                self.assertIsNone(parse_hint(json.dumps({"hint": text})))
        for raw in ("not json", "[]", None):
            self.assertIsNone(parse_hint(raw))
        for text in ("Check the case where n is 0.", "Look at your loop: does it reach the last item?"):
            self.assertEqual(parse_hint(json.dumps({"hint": text})), text)

    def test_a_reply_with_code_is_retried_then_not_shown_or_counted(self):
        bad = json.dumps({"hint": "def solve(n): return n"})
        _, provider = self.ask(bad, bad)
        self.assertEqual(len(provider.prompts), 2)
        shown = self.client.get(self.url())
        self.assertNotContains(shown, "def solve")
        self.assertEqual(shown.json()["hints"][0]["status"], "failed")
        self.assertEqual(shown.json()["left"], 2)

    def test_a_broken_model_does_not_use_up_hints_but_cannot_be_called_forever(self):
        for _ in range(6):
            self.assertEqual(self.ask(ProviderError("down"), ProviderError("down"))[0].status_code, 202)
        self.assertEqual(self.client.get(self.url()).json()["left"], 2)
        self.assertEqual(self.ask(GOOD)[0].status_code, 429)

    def test_one_hint_at_a_time_and_a_lost_one_does_not_block(self):
        hint = Hint.objects.create(attempt=self.attempt, problem=self.problems[1], language="python")
        self.assertEqual(self.ask(GOOD)[0].status_code, 409)
        Hint.objects.filter(pk=hint.pk).update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertEqual(self.ask(GOOD)[0].status_code, 202)
        self.assertEqual(self.client.get(self.url(1)).json()["hints"][0]["status"], "failed")

    def test_a_repeated_task_does_not_rewrite_a_hint(self):
        self.ask(GOOD)
        provider = MockProvider([json.dumps({"hint": "Another."})])
        with mock.patch("assessments.hints.get_provider", return_value=provider):
            generate_hint(Hint.objects.get().pk)
        self.assertEqual(provider.prompts, [])
        self.assertEqual(Hint.objects.get().raw_response, GOOD)

    def test_another_student_cannot_read_or_ask(self):
        self.ask(GOOD)
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(self.url()).status_code, 404)
        self.assertEqual(self.ask(GOOD)[0].status_code, 404)
        self.assertEqual(Hint.objects.count(), 1)

    def test_refused_after_the_deadline_or_for_a_language_not_allowed(self):
        self.assertEqual(self.ask(GOOD, language="cpp")[0].status_code, 400)
        Attempt.objects.filter(pk=self.attempt.pk).update(deadline=timezone.now())
        self.assertEqual(self.ask(GOOD)[0].status_code, 403)
        self.assertFalse(Hint.objects.exists())

    def test_the_test_works_with_ai_off_or_hints_off(self):
        solve = reverse("assessments:solve", args=[self.attempt.pk, self.problems[0].pk])
        self.assertContains(self.client.get(solve), 'id="hint-btn"')
        with override_settings(AI_ENABLED=False):
            self.assertNotContains(self.client.get(solve), 'id="hint-btn"')
            self.assertEqual(self.ask(GOOD)[0].status_code, 403)
        Assessment.objects.update(max_hints=0)
        self.assertNotContains(self.client.get(solve), 'id="hint-btn"')
        self.assertEqual(self.ask(GOOD)[0].status_code, 403)

    def test_only_the_tests_own_teacher_sees_the_log(self):
        self.ask(GOOD, code="my_attempt_so_far = 1")
        submission = Submission.objects.create(attempt=self.attempt, student=self.student, problem=self.problems[0],
                                               kind="submit", language="python", code="x", status="finished")
        page = reverse("submissions:detail", args=[submission.pk])
        self.client.force_login(self.teacher)
        response = self.client.get(page)
        self.assertContains(response, "Think about what happens when the list is empty.")
        self.assertContains(response, "my_attempt_so_far")
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(page).status_code, 403)

    def test_teacher_sets_the_limit_and_blank_means_off(self):
        self.client.force_login(self.teacher)
        data = {"title": "New", "starts_at": "2027-01-01T09:00", "ends_at": "2027-01-01T10:00", "duration_minutes": 30,
                "problems": [self.problems[0].pk], "allowed_languages": ["python"], "scoring_mode": "partial",
                "score_policy": "best", "max_submissions_per_problem": 5}
        for value, stored in (("3", 3), ("", 0)):
            self.client.post(reverse("assessments:manage_create"), data | {"title": f"T{value}", "max_hints": value})
            self.assertEqual(Assessment.objects.get(title=f"T{value}").max_hints, stored)
        self.client.post(reverse("assessments:manage_create"), data | {"title": "Too many", "max_hints": "21"})
        self.assertFalse(Assessment.objects.filter(title="Too many").exists())
