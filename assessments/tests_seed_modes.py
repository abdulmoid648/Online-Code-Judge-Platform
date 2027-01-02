"""Tests for ``seed`` without ``--demo``, the maximum-size seed inputs, and .env.example completeness.

The demo mode (``seed --demo``) keeps its own tests in tests_seed.py. These reuse its fake runner, so publishing
is checked without executing code.
"""

import os
import re
from io import StringIO
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from assessments.seed_problems import PROBLEMS
from assessments.tests_seed import FakeRunner, counts
from problems.models import Problem
from runner import service as runner_service

User = get_user_model()
ADMIN_ENV = {"ADMIN_EMAIL": "owner@school.example", "ADMIN_PASSWORD": "Essentials-Admin-Pass-8041"}
CLEARED = ("ADMIN_EMAIL", "ADMIN_PASSWORD", "DEMO_ADMIN_EMAIL", "DEMO_ADMIN_PASSWORD", "DEMO_TEACHER_PASSWORD",
           "DEMO_STUDENT_PASSWORD", "DEMO_ALLOW_SEED")


# DEBUG=False on purpose: the essentials mode is the one meant for a real deployment.
@override_settings(DEBUG=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class EssentialsSeedTests(TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {})
        env.start()
        self.addCleanup(env.stop)
        for key in CLEARED:
            os.environ.pop(key, None)  # patch.dict restores the original values afterwards
        os.environ.update(ADMIN_ENV)
        runner = mock.patch("problems.publishing.get_reference_runner", return_value=FakeRunner())
        runner.start()
        self.addCleanup(runner.stop)

    def seed(self):
        errors = StringIO()
        call_command("seed", stdout=StringIO(), stderr=errors)
        self.assertEqual(errors.getvalue(), "")

    def test_creates_only_the_admin_and_the_problem_bank(self):
        self.seed()
        self.assertEqual(counts(), {"users": 1, "problems": len(PROBLEMS), "tests": 0, "submissions": 0})
        admin = User.objects.get()
        self.assertEqual(admin.email, ADMIN_ENV["ADMIN_EMAIL"])
        self.assertTrue(admin.is_superuser)
        self.assertEqual(admin.role, "admin")
        self.assertTrue(admin.check_password(ADMIN_ENV["ADMIN_PASSWORD"]))
        self.assertEqual(set(Problem.objects.values_list("created_by", flat=True)), {admin.pk})
        self.assertEqual(set(Problem.objects.values_list("status", flat=True)), {Problem.Status.PUBLISHED})

    @override_settings(DEBUG=True)
    def test_demo_accounts_need_the_demo_flag_even_with_debug(self):
        os.environ.update(DEMO_TEACHER_PASSWORD="Demo-Judge-Pass-1234", DEMO_STUDENT_PASSWORD="Demo-Student-Pass-1234",
                          DEMO_ALLOW_SEED="true")
        self.seed()
        self.assertEqual(list(User.objects.values_list("role", flat=True)), ["admin"])
        self.assertEqual(counts()["tests"], 0)

    def test_no_samples_without_demo_is_refused(self):
        with self.assertRaisesMessage(CommandError, "--no-samples only applies with --demo"):
            call_command("seed", "--no-samples", stdout=StringIO(), stderr=StringIO())
        self.assertEqual(User.objects.count(), 0)

    def test_running_twice_creates_no_duplicates(self):
        self.seed()
        first = counts()
        self.seed()
        self.assertEqual(counts(), first)

    @override_settings(DEBUG=True)
    def test_falls_back_to_the_demo_admin_settings_on_a_local_stack(self):
        for key in ("ADMIN_EMAIL", "ADMIN_PASSWORD"):
            os.environ[key] = ""  # as in .env.example
        os.environ.update(DEMO_ADMIN_EMAIL="demo-admin@judge.local", DEMO_ADMIN_PASSWORD="Demo-Fallback-Pass-5512")
        self.seed()
        self.assertEqual(User.objects.get().email, "demo-admin@judge.local")

    def test_refuses_without_a_password_and_creates_nothing(self):
        os.environ.pop("ADMIN_PASSWORD")
        with self.assertRaisesMessage(CommandError, "Set ADMIN_PASSWORD"):
            self.seed()
        self.assertEqual(counts(), {"users": 0, "problems": 0, "tests": 0, "submissions": 0})

    def test_production_never_falls_back_to_the_published_demo_password(self):
        os.environ["ADMIN_PASSWORD"] = ""  # a copy of .env.example with only DEBUG changed
        os.environ["DEMO_ADMIN_PASSWORD"] = "Demo-Fallback-Pass-5512"
        with self.assertRaisesMessage(CommandError, "Set ADMIN_PASSWORD"):
            self.seed()
        self.assertEqual(counts(), {"users": 0, "problems": 0, "tests": 0, "submissions": 0})

    def test_production_refuses_a_demo_password_as_the_admin_password(self):
        os.environ["DEMO_STUDENT_PASSWORD"] = os.environ["ADMIN_PASSWORD"]
        with self.assertRaisesMessage(CommandError, "same as a demo password"):
            self.seed()
        self.assertEqual(User.objects.count(), 0)

    def test_refuses_a_weak_password(self):
        os.environ["ADMIN_PASSWORD"] = "12345"
        with self.assertRaisesMessage(CommandError, "ADMIN_PASSWORD is too weak"):
            self.seed()
        self.assertEqual(User.objects.count(), 0)

    def test_refuses_an_existing_account_that_is_not_an_admin(self):
        User.objects.create_user(email=ADMIN_ENV["ADMIN_EMAIL"], password="Some-Student-Pass-1", role="student")
        with self.assertRaisesMessage(CommandError, "is not an administrator"):
            self.seed()
        self.assertFalse(User.objects.get().is_superuser)
        self.assertEqual(Problem.objects.count(), 0)


def spec(slug):
    return next(item for item in PROBLEMS if item["slug"] == slug)


class MaximumSizeInputTests(SimpleTestCase):
    def test_list_problems_have_a_case_at_the_maximum_n(self):
        for slug in ("max-list", "sort-numbers"):
            with self.subTest(slug):
                sizes = []
                for text in spec(slug)["inputs"]:
                    first, *numbers = text.split()
                    self.assertEqual(int(first), len(numbers))  # the stated n matches the list
                    sizes.append(len(numbers))
                self.assertEqual(max(sizes), 10**5)

    def test_max_list_uses_the_full_value_range_at_the_maximum_n(self):
        largest = max(spec("max-list")["inputs"], key=len)
        values = list(map(int, largest.split()[1:]))
        self.assertGreater(max(map(abs, values)), 9 * 10**8)
        self.assertLessEqual(max(map(abs, values)), 10**9)

    def test_word_count_has_a_case_at_the_maximum_length(self):
        self.assertEqual(max(len(text) for text in spec("word-count")["inputs"]), 10**5)

    def test_every_case_fits_the_runner_limits(self):
        for item in PROBLEMS:
            for position, text in enumerate(item["inputs"]):
                with self.subTest(item["slug"], case=position):
                    self.assertLessEqual(len(text.encode()), runner_service.MAX_STDIN_BYTES)
                    self.assertLessEqual(len(item["solve"](text).encode()), runner_service.OUTPUT_LIMIT_BYTES)


ENV_READ = re.compile(r"""os\.(?:getenv\(|environ\.get\(|environ\[)\s*["']([A-Z][A-Z0-9_]*)["']""")


class EnvExampleTests(SimpleTestCase):
    def test_every_setting_read_from_the_environment_is_documented(self):
        root = Path(settings.BASE_DIR)
        text = (root / ".env.example").read_text(encoding="utf-8")
        documented = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]*)=", text, re.MULTILINE))
        read = {}
        for path in root.rglob("*.py"):
            relative = path.relative_to(root).as_posix()
            if "/migrations/" in relative or path.name.startswith("tests"):
                continue
            for key in ENV_READ.findall(path.read_text(encoding="utf-8")):
                read.setdefault(key, relative)
        self.assertIn("SECRET_KEY", read)  # the scan found the settings file
        missing = {key: where for key, where in read.items() if key not in documented}
        self.assertEqual(missing, {}, "Add these to .env.example (a commented line is enough)")
