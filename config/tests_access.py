"""Every URL checked for the wrong role, someone else's data, and the right role.

``test_every_url_is_covered`` fails when a URL is added without deciding who may open it.
"""

import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import URLPattern, reverse
from django.utils import timezone

from accounts import urls as accounts_urls
from aijudge import urls as aijudge_urls
from aijudge.models import TestCaseSuggestion
from assessments import urls as assessments_urls
from assessments.models import Assessment, AssessmentProblem, Attempt
from problems import urls as problems_urls
from problems.models import Problem
from problems.models import TestCase as ProblemCase
from submissions import urls as submissions_urls
from submissions.models import Submission

User = get_user_model()
FAST_HASHER = ["django.contrib.auth.hashers.MD5PasswordHasher"]
APPS = (accounts_urls, aijudge_urls, assessments_urls, problems_urls, submissions_urls)

# URL name -> (method, argument names). "owner" pages belong to one teacher.
STAFF = {
    "problems:list": ("get", ()), "problems:create": ("get", ()),
    "assessments:manage_list": ("get", ()), "assessments:manage_create": ("get", ()),
    "problems:preview": ("post", ()),
}
OWNER = {
    "problems:detail": ("get", ("problem",)), "problems:edit": ("get", ("problem",)),
    "problems:archive": ("post", ("problem",)), "problems:restore": ("post", ("problem",)),
    "problems:publish": ("post", ("problem",)), "problems:case_create": ("get", ("problem",)),
    "problems:case_import": ("get", ("problem",)), "problems:case_export": ("get", ("problem",)),
    "problems:case_edit": ("get", ("problem", "case")), "problems:case_delete": ("post", ("problem", "case")),
    "assessments:manage_detail": ("get", ("assessment",)), "assessments:manage_edit": ("get", ("assessment",)),
    "submissions:assessment_list": ("get", ("assessment",)), "submissions:results": ("get", ("assessment",)),
    "submissions:similarity": ("get", ("assessment",)), "submissions:release": ("post", ("assessment",)),
    # Students may open the leaderboard only after release (see submissions/tests_leaderboard.py).
    "submissions:leaderboard": ("get", ("assessment",)),
    "submissions:results_csv": ("get", ("assessment",)), "submissions:analytics": ("get", ("assessment",)),
    "submissions:drafts": ("get", ("assessment",)),
    "submissions:rejudge_problem": ("post", ("assessment", "problem")),
    "submissions:detail": ("get", ("submission",)), "submissions:rejudge": ("post", ("submission",)),
    "submissions:override": ("post", ("submission",)),
    "aijudge:suggest": ("post", ("problem",)), "aijudge:decide": ("post", ("problem", "suggestion")),
}
STUDENT = {
    "assessments:student_home": ("get", ()), "assessments:join": ("post", ()),
    "assessments:start_assigned": ("post", ("assessment",)), "accounts:student_portal": ("get", ()),
}
OWN_ATTEMPT = {
    "assessments:attempt": ("get", ("attempt",)), "assessments:finish": ("post", ("attempt",)),
    "assessments:solve": ("get", ("attempt", "problem")), "assessments:api_draft": ("post", ("attempt", "problem")),
    "assessments:api_hints": ("get", ("attempt", "problem")),
    "assessments:api_events": ("post", ("attempt", "problem")), "assessments:api_run": ("post", ("attempt", "problem")),
    "assessments:api_submit": ("post", ("attempt", "problem")),
    "assessments:api_submissions": ("get", ("attempt", "problem")),
    "assessments:api_submission": ("get", ("submission",)), "assessments:submission": ("get", ("submission",)),
}
ADMIN = {
    "accounts:admin_portal": ("get", ()), "accounts:import_students": ("get", ()), "submissions:queue": ("get", ()),
    "accounts:platform_settings": ("get", ()), "accounts:send_test_email": ("post", ()),
}
# Teachers only: an admin has a separate portal.
TEACHER = {"accounts:teacher_portal": ("get", ())}
# Pages for signing in and out, checked in accounts/tests.py. The dashboard only needs a signed-in user.
ACCOUNT_PAGES = {
    "accounts:login", "accounts:logout", "accounts:register", "accounts:verify_email", "accounts:activate",
    "accounts:dashboard", "accounts:password_reset", "accounts:password_reset_done",
    "accounts:password_reset_confirm", "accounts:password_reset_complete",
}
LOGIN_REQUIRED = STAFF | OWNER | STUDENT | OWN_ATTEMPT | ADMIN | TEACHER


@override_settings(PASSWORD_HASHERS=FAST_HASHER)
class EveryUrlAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(email, role):
            return User.objects.create_user(email=email, password="Strong-Password-473!", role=role, email_verified=True)

        cls.owner, cls.other_teacher = user("owner@example.com", "teacher"), user("other@example.com", "teacher")
        cls.student, cls.other_student = user("student@example.com", "student"), user("nosy@example.com", "student")
        cls.admin = User.objects.create_superuser(email="admin@example.com", password="Strong-Password-473!")
        problem = Problem.objects.create(title="Secret problem", statement="x", created_by=cls.owner, status="published",
                                         reference_solution="print(1)")
        case = ProblemCase.objects.create(problem=problem, name="h", input_text="secret-in", expected_output="secret-out",
                                          visibility="hidden", position=0)
        suggestion = TestCaseSuggestion.objects.create(problem=problem, input_text="9\n", expected_output="9\n")
        now = timezone.now()
        assessment = Assessment.objects.create(owner=cls.owner, title="Secret quiz", starts_at=now - timedelta(hours=1),
                                               ends_at=now + timedelta(hours=1), duration_minutes=60,
                                               allowed_languages=["python"])
        AssessmentProblem.objects.create(assessment=assessment, problem=problem)
        attempt = Attempt.objects.create(assessment=assessment, student=cls.student, deadline=now + timedelta(hours=1))
        submission = Submission.objects.create(attempt=attempt, student=cls.student, problem=problem, kind="submit",
                                               language="python", code="print('my own code')", status="finished",
                                               verdict="AC")
        cls.objects = {"problem": problem, "case": case, "suggestion": suggestion, "assessment": assessment,
                       "attempt": attempt, "submission": submission}

    def call(self, name, method, arguments):
        url = reverse(name, args=[self.objects[argument].pk for argument in arguments])
        with self.captureOnCommitCallbacks(execute=False):
            return getattr(self.client, method)(url)

    def assert_all(self, pages, user, status):
        self.client.force_login(user)
        for name, (method, arguments) in pages.items():
            with self.subTest(url=name, user=user.email):
                self.assertEqual(self.call(name, method, arguments).status_code, status)

    def test_every_url_is_covered(self):
        names = {f"{module.app_name}:{pattern.name}" for module in APPS for pattern in module.urlpatterns
                 if isinstance(pattern, URLPattern)}
        self.assertEqual(names, set(LOGIN_REQUIRED) | ACCOUNT_PAGES)

    def test_signed_out_visitors_are_sent_to_login(self):
        for name, (method, arguments) in (LOGIN_REQUIRED | {"accounts:dashboard": ("get", ())}).items():
            with self.subTest(url=name):
                response = self.call(name, method, arguments)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse("accounts:login")), response.url)

    def test_every_page_of_every_role_wears_the_shared_design(self):
        """Tokens, icon, logo and one main heading on each page; the Admin pill only for administrators."""
        roles = ((self.owner, STAFF | OWNER | TEACHER), (self.admin, STAFF | OWNER | ADMIN),
                 (self.student, STUDENT | OWN_ATTEMPT))
        pages = 0
        for user, urls in roles:
            self.client.force_login(user)
            for name, (method, arguments) in (urls | {"accounts:dashboard": ("get", ())}).items():
                if method != "get":
                    continue
                url = reverse(name, args=[self.objects[argument].pk for argument in arguments])
                response = self.client.get(url, follow=True)
                if not response["Content-Type"].startswith("text/html"):
                    continue
                pages += 1
                with self.subTest(url=name, user=user.email):
                    html = response.content.decode()
                    for part in ("ocj/tokens.css", 'rel="icon"', "M16 1.4", 'class="theme-switch"'):
                        self.assertIn(part, html)
                    self.assertEqual(html.count("<h1"), 1)
                    self.assertNotIn(" style=", html)
                    self.assertEqual(re.findall(r'(?:src|href)="/static/[^"?]+"', html), [])  # all carry a version
                    self.assertEqual('class="role-pill admin"' in html, user == self.admin)
        self.assertGreater(pages, 40)

    def test_students_cannot_open_staff_or_admin_urls(self):
        self.assert_all(STAFF | OWNER | ADMIN | TEACHER, self.student, 403)

    def test_teachers_cannot_open_student_or_admin_urls(self):
        self.assert_all(STUDENT | OWN_ATTEMPT | ADMIN, self.owner, 403)

    def test_admins_cannot_act_as_students(self):
        self.assert_all(STUDENT | OWN_ATTEMPT, self.admin, 403)

    def test_a_student_cannot_reach_another_students_attempt_or_code(self):
        self.assert_all(OWN_ATTEMPT, self.other_student, 404)

    def test_a_teacher_cannot_reach_another_teachers_work(self):
        self.client.force_login(self.other_teacher)
        for name, (method, arguments) in OWNER.items():
            with self.subTest(url=name):
                response = self.call(name, method, arguments)
                if name.startswith("aijudge:"):  # these send the teacher back to their own problem list
                    self.assertRedirects(response, reverse("problems:list"), fetch_redirect_response=False)
                else:
                    self.assertEqual(response.status_code, 403)
        self.objects["problem"].refresh_from_db()
        self.assertEqual(self.objects["problem"].status, "published")
        self.assertEqual(self.objects["problem"].test_cases.count(), 1)
        self.objects["submission"].refresh_from_db()
        self.assertEqual(self.objects["submission"].judge_generation, 0)
        self.objects["assessment"].refresh_from_db()
        self.assertIsNone(self.objects["assessment"].results_released_at)

    def test_owner_and_admin_can_open_every_page(self):
        pages = {name: page for name, page in (STAFF | OWNER).items() if page[0] == "get"}
        self.assert_all(pages, self.owner, 200)
        self.assert_all(pages | {name: page for name, page in ADMIN.items() if page[0] == "get"}, self.admin, 200)

    def test_admin_sees_every_test_and_every_students_code(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("assessments:manage_list")), "Secret quiz")
        listing = self.client.get(reverse("submissions:assessment_list", args=[self.objects["assessment"].pk]))
        self.assertContains(listing, self.student.email)
        detail = self.client.get(reverse("submissions:detail", args=[self.objects["submission"].pk]))
        self.assertContains(detail, "my own code")

    def test_teacher_lists_leave_out_other_teachers_work(self):
        self.client.force_login(self.other_teacher)
        self.assertNotContains(self.client.get(reverse("assessments:manage_list")), "Secret quiz")
        self.assertNotContains(self.client.get(reverse("problems:list")), "Secret problem")

    def test_a_student_can_open_their_own_pages(self):
        own = {name: page for name, page in OWN_ATTEMPT.items() if page[0] == "get"}
        self.assert_all(own | {"assessments:student_home": ("get", ())}, self.student, 200)
