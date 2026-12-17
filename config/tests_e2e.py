"""End-to-end journey through the real pages and the real sandbox runner.

Admin creates a judge and a student (invitation emails) -> both activate -> the judge writes a
problem with public and hidden cases and publishes it through the sandbox check -> creates a
test -> the student joins, runs and submits -> the verdict appears without leaking hidden
data -> the judge releases results -> the student is emailed and sees the score.
Skipped when no runner is reachable (for example outside Docker Compose).
"""

import json
import re
import unittest
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assessments.models import Assessment
from judge.runner_client import HttpRunner
from problems.models import Problem

User = get_user_model()
PASSWORD = "Journey-Password-7731!"
HIDDEN_MARK = "77777"


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
                   RUNNER_TIMEOUT_S=120)
class EndToEndJourneyTests(TestCase):
    @classmethod
    def setUpClass(cls):
        if not (settings.RUNNER_URL and HttpRunner(timeout=5).healthy()):
            raise unittest.SkipTest("sandbox runner not reachable")
        super().setUpClass()

    def post(self, url, data=None, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, data or {}, **kwargs)

    def activate(self, email):
        message = next(item for item in mail.outbox if email in item.to)
        link = re.search(r"https?://\S+", message.body).group(0)
        path = link.split("testserver", 1)[-1]
        self.client.logout()
        self.client.post(path, {"new_password1": PASSWORD, "new_password2": PASSWORD})
        self.assertTrue(self.client.login(email=email, password=PASSWORD), f"{email} could not sign in")

    def test_complete_journey(self):
        admin = User.objects.create_superuser(email="root@example.com", password=PASSWORD)
        self.client.force_login(admin)
        for email, role in (("judge@example.com", "teacher"), ("pupil@example.com", "student")):
            self.post("/admin/accounts/user/add/", {"email": email, "role": role, "first_name": "", "last_name": ""})
        self.assertEqual(User.objects.filter(email__in=["judge@example.com", "pupil@example.com"]).count(), 2)

        # Judge: problem with 2 public and 8 hidden cases, validated by the real sandbox.
        self.activate("judge@example.com")
        self.post(reverse("problems:create"), {
            "title": "Double it", "statement": "Print twice the number.", "input_format": "One integer.",
            "output_format": "One integer.", "constraints": "|n| <= 10^9", "difficulty": "beginner", "tags": "math",
            "time_limit_ms": 2000, "memory_limit_mb": 128, "marks": 10, "starter_python": "n = int(input())\n",
            "starter_cpp": "", "starter_javascript": "", "reference_language": "python",
            "reference_solution": "print(2 * int(input()))\n", "comparison_mode": "trim",
            "float_tolerance": "0.000001", "ai_weight_percent": 0, "marking_notes": "",
        })
        problem = Problem.objects.get(title="Double it")
        for index in range(10):
            value = int(HIDDEN_MARK) + index if index >= 2 else index + 1
            self.post(reverse("problems:case_create", args=[problem.pk]), {
                "name": f"case {index}", "input_text": f"{value}\n", "expected_output": f"{2 * value}\n",
                "visibility": "public" if index < 2 else "hidden", "points": 1,
            })
        self.post(reverse("problems:publish", args=[problem.pk]))
        problem.refresh_from_db()
        self.assertEqual(problem.status, "published", problem.validations.first().messages)

        now = timezone.localtime()
        self.post(reverse("assessments:manage_create"), {
            "title": "Journey test", "description": "",
            "starts_at": (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M"),
            "ends_at": (now + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "duration_minutes": 30, "allowed_languages": ["python", "cpp"], "open_to_code": "on",
            "max_submissions_per_problem": 5, "scoring_mode": "partial", "score_policy": "best",
            "problems": [problem.pk], "password": "",
        })
        test = Assessment.objects.get(title="Journey test")

        # Student: join, run the examples, submit in C++, see the verdict.
        self.activate("pupil@example.com")
        self.post(reverse("assessments:join"), {"access_code": test.access_code, "password": ""})
        attempt = test.attempts.get()
        body = {"language": "python", "code": "print(2 * int(input()))\n"}
        run = self.post(reverse("assessments:api_run", args=[attempt.pk, problem.pk]), json.dumps(body),
                        content_type="application/json").json()
        run_result = self.client.get(reverse("assessments:api_submission", args=[run["id"]])).json()
        self.assertEqual((run_result["verdict"], run_result["total"]), ("AC", 2))

        cpp = "#include <iostream>\nint main(){long long n;std::cin>>n;std::cout<<2*n<<\"\\n\";}\n"
        submit = self.post(reverse("assessments:api_submit", args=[attempt.pk, problem.pk]),
                           json.dumps({"language": "cpp", "code": cpp}), content_type="application/json").json()
        response = self.client.get(reverse("assessments:api_submission", args=[submit["id"]]))
        result = response.json()
        self.assertEqual((result["verdict"], result["passed"], result["total"]), ("AC", 10, 10))
        self.assertNotIn(HIDDEN_MARK, response.content.decode())

        # Judge releases results; the student is emailed and sees the score.
        self.client.login(email="judge@example.com", password=PASSWORD)
        mail.outbox.clear()
        self.post(reverse("submissions:release", args=[test.pk]))
        self.assertEqual([message.to for message in mail.outbox], [["pupil@example.com"]])
        self.client.login(email="pupil@example.com", password=PASSWORD)
        page = self.client.get(reverse("assessments:attempt", args=[attempt.pk]))
        self.assertContains(page, "Total: 10")
