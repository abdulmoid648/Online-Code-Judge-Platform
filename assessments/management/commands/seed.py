"""Seed the database. Safe to run any number of times: everything is looked up by a natural key.

Two modes. Demo accounts are created only when --demo is given (PBL 5.6):

    docker compose exec web python manage.py seed
        Only what a real deployment needs: one administrator (ADMIN_EMAIL / ADMIN_PASSWORD) and the
        problem bank, owned by that administrator. No demo accounts, test or submissions, so it also
        runs with DEBUG=False. Refused if no administrator password is set. With DEBUG=False the demo
        passwords are never used: ADMIN_PASSWORD must be set, and must not be one of them.

    docker compose exec web python manage.py seed --demo
        The full demo: the administrator (DEMO_ADMIN_*), two judges, ten students, the problem bank,
        a test that is open now and sample submissions. Refused with DEBUG=False unless
        DEMO_ALLOW_SEED=true.

Passwords come from the environment (see .env.example). The DEMO_* values are demo-only.
"""

import os
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from assessments.models import Assessment, AssessmentProblem, Attempt
from assessments.seed_problems import PROBLEMS, STARTERS
from problems.models import Problem, TestCase
from problems.publishing import publish_problem
from submissions.models import Submission

User = get_user_model()
DEMO_TEST_CODE = "DEMO2026"
SEED_TAG = "seed:"
DEMO_PASSWORDS = ("DEMO_ADMIN_PASSWORD", "DEMO_TEACHER_PASSWORD", "DEMO_STUDENT_PASSWORD")

SAMPLE_SUBMISSIONS = [
    # (student index, problem slug, language, code, what it demonstrates)
    (1, "sum-two", "python", "a, b = map(int, input().split())\nprint(a + b)\n", "accepted"),
    (1, "max-list", "cpp", ("#include <bits/stdc++.h>\nint main(){int n;std::cin>>n;long long m=LLONG_MIN,x;"
                           "while(n--){std::cin>>x;m=std::max(m,x);}std::cout<<m<<\"\\n\";}\n"), "accepted in C++"),
    (2, "sum-two", "python", "a, b = map(int, input().split())\nprint(a - b)\n", "wrong answer"),
    (2, "reverse-string", "javascript", ("console.log(require('fs').readFileSync(0,'utf8').trim()"
                                        ".split('').reverse().join(''))\n"), "accepted in JavaScript"),
    (3, "sum-two", "python", "a, b = map(int, input().split()\nprint(a + b)\n", "compilation error"),
    (3, "fibonacci-mod", "python", ("import sys\nsys.setrecursionlimit(10**7)\nn=int(input())\n"
                                   "f=lambda k: k if k<2 else f(k-1)+f(k-2)\nprint(f(n)%1000000007)\n"),
     "time limit exceeded"),
    (4, "sum-two", "python", ("s = input()\nif s == '2 3':\n    print(5)\nelif s == '-5 12':\n    print(7)\n"
                             "else:\n    print(0)\n"), "hard-coded public examples"),
]


class Command(BaseCommand):
    help = ("Create the administrator and the problem bank, or with --demo also demo accounts, a ready test "
            "and sample submissions (idempotent).")

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true",
                            help="Also create demo judges and students, a ready test and sample submissions.")
        parser.add_argument("--no-samples", action="store_true", help="With --demo: skip the sample submissions.")

    def handle(self, *args, **options):
        if not options["demo"]:
            if options["no_samples"]:
                raise CommandError("--no-samples only applies with --demo.")
            self.essentials()
            return
        passwords = {key: os.getenv(key, "") for key in DEMO_PASSWORDS}
        missing = [key for key, value in passwords.items() if not value]
        if missing:
            raise CommandError(f"Set {', '.join(missing)} in .env (see .env.example) before seeding.")
        if not settings.DEBUG and os.getenv("DEMO_ALLOW_SEED", "") != "true":
            raise CommandError("Refusing to seed demo accounts with DEBUG=False (set DEMO_ALLOW_SEED=true to force).")

        admin = self.user(os.getenv("DEMO_ADMIN_EMAIL", "admin@judge.local"), passwords["DEMO_ADMIN_PASSWORD"],
                          "admin", superuser=True)
        judges = [self.user(f"judge{i}@judge.local", passwords["DEMO_TEACHER_PASSWORD"], "teacher",
                            first_name=f"Judge {i}") for i in (1, 2)]
        students = [self.user(f"student{i:02d}@judge.local", passwords["DEMO_STUDENT_PASSWORD"], "student",
                              first_name=f"Student {i:02d}") for i in range(1, 11)]
        self.stdout.write(f"Accounts: 1 admin ({admin.email}), {len(judges)} judges, {len(students)} students")

        problems = [self.problem(spec, judges[index % 2]) for index, spec in enumerate(PROBLEMS)]
        published = sum(problem.status == Problem.Status.PUBLISHED for problem in problems)
        self.stdout.write(f"Problems: {len(problems)} ({published} published through the sandbox check)")

        test = self.demo_test(judges[0], problems[:5] + [problems[7]], students)
        self.stdout.write(f"Test: '{test.title}' with access code {test.access_code}, open for 30 days")
        if not options["no_samples"]:
            created = self.samples(test, students, {spec["slug"]: problem for spec, problem in zip(PROBLEMS, problems,
                                                                                                    strict=True)})
            self.stdout.write(f"Sample submissions: {created} new (queued for judging by the worker)")
        self.stdout.write(self.style.SUCCESS("Seed complete. Run it again at any time; nothing is duplicated."))

    def essentials(self):
        email = os.getenv("ADMIN_EMAIL") or os.getenv("DEMO_ADMIN_EMAIL") or "admin@judge.local"
        password = os.getenv("ADMIN_PASSWORD", "")
        # The demo passwords are published in .env.example, so they are only ever used on a local stack.
        if not password and settings.DEBUG:
            password = os.getenv("DEMO_ADMIN_PASSWORD", "")
        if not password:
            raise CommandError("Set ADMIN_PASSWORD in .env (see .env.example) before seeding.")
        if not settings.DEBUG and password in {os.getenv(key) for key in DEMO_PASSWORDS}:
            raise CommandError("ADMIN_PASSWORD is the same as a demo password, which is public. Choose another.")
        existing = User.objects.filter(email=email).first()
        if existing is not None and not existing.is_superuser:
            raise CommandError(f"{email} already exists and is not an administrator; choose another ADMIN_EMAIL.")
        if existing is None:
            try:
                validate_password(password, User(email=email))
            except ValidationError as exc:
                raise CommandError("ADMIN_PASSWORD is too weak: " + " ".join(exc.messages)) from exc
        admin = self.user(email, password, "admin", superuser=True)
        problems = [self.problem(spec, admin) for spec in PROBLEMS]
        published = sum(problem.status == Problem.Status.PUBLISHED for problem in problems)
        self.stdout.write(f"Administrator: {admin.email}")
        self.stdout.write(f"Problems: {len(problems)} ({published} published through the sandbox check)")
        self.stdout.write(self.style.SUCCESS("Essentials seeded. No demo accounts, tests or submissions were made."))

    def user(self, email, password, role, superuser=False, first_name=""):
        user = User.objects.filter(email=email).first()
        if user is None:
            if superuser:
                user = User.objects.create_superuser(email=email, password=password)
            else:
                user = User.objects.create_user(email=email, password=password, role=role, email_verified=True,
                                                first_name=first_name)
        return user

    def problem(self, spec, owner):
        tag = SEED_TAG + spec["slug"]
        problem = Problem.objects.filter(tags__contains=[tag]).first()
        if problem is None:
            with transaction.atomic():
                problem = Problem.objects.create(
                    title=spec["title"], statement=spec["statement"], input_format=spec["input_format"],
                    output_format=spec["output_format"], constraints=spec["constraints"],
                    difficulty=spec["difficulty"], tags=[tag, "demo"], time_limit_ms=2000, memory_limit_mb=256,
                    marks=100, starter_code=dict(STARTERS), reference_language="python",
                    reference_solution=spec["reference"], ai_weight_percent=20,
                    marking_notes="Expect a general solution that reads the input; penalise hard-coded output.",
                    created_by=owner,
                )
                for position, text in enumerate(spec["inputs"]):
                    TestCase.objects.create(
                        problem=problem, name=f"{'example' if position < 2 else 'hidden'} {position + 1}",
                        input_text=text, expected_output=spec["solve"](text), position=position,
                        visibility="public" if position < 2 else "hidden",
                    )
        if problem.status == Problem.Status.DRAFT:
            result = publish_problem(problem)
            if not result.published:
                self.stderr.write(f"  {problem.title}: not published ({'; '.join(result.problems)})")
            problem.refresh_from_db()
        return problem

    def demo_test(self, owner, problems, students):
        test = Assessment.objects.filter(access_code=DEMO_TEST_CODE).first()
        if test is None:
            now = timezone.now()
            test = Assessment.objects.create(
                owner=owner, title="Demo Test", description="A ready-to-use demo test.",
                starts_at=now - timedelta(hours=1), ends_at=now + timedelta(days=30), duration_minutes=120,
                allowed_languages=["python", "cpp", "javascript"], access_code=DEMO_TEST_CODE,
                max_submissions_per_problem=10, show_ai_feedback=True,
            )
            unique = list(dict.fromkeys(problems))
            for order, problem in enumerate(unique):
                AssessmentProblem.objects.create(assessment=test, problem=problem, order=order)
            test.assigned_students.set(students)
        return test

    def samples(self, test, students, by_slug):
        from assessments.services import RuleError, create_submission

        created = 0
        links = set(test.problem_links.values_list("problem_id", flat=True))
        for index, slug, language, code, label in SAMPLE_SUBMISSIONS:
            problem = by_slug[slug]
            if problem.pk not in links:
                continue
            marker = f"# {SEED_TAG}sample-{index}-{slug}-{language}\n" if language == "python" else \
                f"// {SEED_TAG}sample-{index}-{slug}-{language}\n"
            student = students[index - 1]
            attempt, _ = Attempt.objects.get_or_create(
                assessment=test, student=student,
                defaults={"deadline": timezone.now() + timedelta(minutes=test.duration_minutes)},
            )
            if Submission.objects.filter(attempt=attempt, code__startswith=marker).exists():
                continue
            try:
                with transaction.atomic():
                    sample = create_submission(attempt, problem, kind=Submission.Kind.SUBMIT, language=language,
                                               code=marker + code, is_auto=True)  # bypasses the open-window check
                    Submission.objects.filter(pk=sample.pk).update(is_auto=False)
                created += 1
                self.stdout.write(f"  queued sample: {student.email} {problem.title} ({label})")
            except RuleError as exc:
                self.stderr.write(f"  sample skipped: {exc}")
        return created
