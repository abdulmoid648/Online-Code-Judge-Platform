"""Tests for ``manage.py seed``: complete, repeatable, and refused outside DEBUG by default.

Publishing goes through a fake runner that returns the expected answers without executing code,
so these tests check the seed's own logic. They do not prove the reference solutions are correct.
"""

import os
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from assessments.models import Assessment
from assessments.seed_problems import PROBLEMS
from problems.models import Problem
from problems.publishing import RunResult
from submissions.models import Submission

User = get_user_model()
DEMO_ENV = {
    "DEMO_ADMIN_EMAIL": "admin@judge.local",
    "DEMO_ADMIN_PASSWORD": "Seed-Test-Admin-1",
    "DEMO_TEACHER_PASSWORD": "Seed-Test-Teacher-1",
    "DEMO_STUDENT_PASSWORD": "Seed-Test-Student-1",
}


class FakeRunner:
    """Answers each reference solution's inputs with that problem's own ``solve`` function."""

    solvers = {spec["reference"]: spec["solve"] for spec in PROBLEMS}

    def run_cases(self, *, source, stdins, **kwargs):
        return [RunResult(status="ok", stdout=self.solvers[source](stdin)) for stdin in stdins]


def counts():
    return {
        "users": User.objects.count(),
        "problems": Problem.objects.count(),
        "tests": Assessment.objects.count(),
        "submissions": Submission.objects.count(),
    }


# Django's test runner forces DEBUG=False, and the seed refuses to run without DEBUG.
# The fast hasher only speeds up creating the 13 throwaway accounts.
@override_settings(DEBUG=True, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SeedCommandTests(TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, DEMO_ENV)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("DEMO_ALLOW_SEED", None)  # patch.dict restores the original value afterwards
        runner = mock.patch("problems.publishing.get_reference_runner", return_value=FakeRunner())
        runner.start()
        self.addCleanup(runner.stop)

    def seed(self, *args):
        errors = StringIO()
        call_command("seed", "--demo", *args, stdout=StringIO(), stderr=errors)
        self.assertEqual(errors.getvalue(), "")  # the seed reports skipped or unpublished items here

    def test_running_twice_creates_no_duplicates(self):
        self.seed()
        first = counts()
        # Exact numbers matter: an empty seed would also give equal counts.
        self.assertEqual(first, {"users": 13, "problems": 10, "tests": 1, "submissions": 7})
        self.seed()
        self.assertEqual(counts(), first)

    def test_creates_the_expected_roles(self):
        self.seed("--no-samples")
        roles = {role: User.objects.filter(role=role).count() for role in ("admin", "teacher", "student")}
        self.assertEqual(roles, {"admin": 1, "teacher": 2, "student": 10})

    def test_demo_test_is_ready_to_use(self):
        self.seed("--no-samples")
        demo = Assessment.objects.get(access_code="DEMO2026")
        self.assertTrue(demo.is_open())
        self.assertEqual(demo.assigned_students.count(), 10)
        problems = demo.ordered_problems()
        self.assertEqual(len(problems), 6)
        self.assertEqual({problem.status for problem in problems}, {Problem.Status.PUBLISHED})

    def test_no_samples_skips_submissions(self):
        self.seed("--no-samples")
        self.assertEqual(counts(), {"users": 13, "problems": 10, "tests": 1, "submissions": 0})

    @override_settings(DEBUG=False)
    def test_refuses_without_debug_and_creates_nothing(self):
        with self.assertRaisesMessage(CommandError, "Refusing to seed demo accounts with DEBUG=False"):
            self.seed()
        self.assertEqual(counts(), {"users": 0, "problems": 0, "tests": 0, "submissions": 0})

    @override_settings(DEBUG=False)
    def test_explicit_opt_in_allows_seeding_without_debug(self):
        with mock.patch.dict(os.environ, {"DEMO_ALLOW_SEED": "true"}):
            self.seed("--no-samples")
        self.assertEqual(User.objects.count(), 13)
