"""Integrity features: code-similarity checks and solve-view activity logging (staff only)."""

import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assessments import tests as flow
from assessments.models import Assessment, AssessmentProblem, Attempt, IntegrityEvent
from assessments.services import MAX_EVENTS_PER_BATCH, MAX_EVENTS_PER_PROBLEM
from problems.models import Problem
from submissions.models import SimilarityMatch, Submission
from submissions.similarity import MIN_TOKENS, check_assessment, similarity, tokenize

User = get_user_model()
PASSWORD = "Strong-Password-473!"

ORIGINAL = """
def solve(numbers):
    # add up the even values
    total = 0
    for value in numbers:
        if value % 2 == 0:
            total += value
    return total

print(solve(list(map(int, input().split()))))
"""
RENAMED = """
def f(xs):
    s = 0          # renamed and reformatted copy
    for x in xs:
        if x % 2 == 0:
            s += x
    return s
print(f(list(map(int, input().split()))))
"""
DIFFERENT = """
import sys
data = sys.stdin.read().split()
print(sum(int(token) for token in data if int(token) % 2 == 0))
"""


ORIGINAL_JS = """
const lines = require("fs").readFileSync(0, "utf8").trim().split(" ");
function solve(numbers) {
  let total = 0;
  for (const value of numbers) {
    if (value % 2 === 0) { total += value; }
  }
  return total;
}
console.log(solve(lines.map(Number)));
"""


class SimilarityFunctionTests(SimpleTestCase):
    def test_renamed_and_reformatted_copy_scores_high(self):
        self.assertGreaterEqual(similarity(ORIGINAL, RENAMED, "python"), 0.9)

    def test_different_solution_scores_low(self):
        self.assertLess(similarity(ORIGINAL, DIFFERENT, "python"), 0.6)

    def test_comments_strings_and_names_are_normalised(self):
        self.assertEqual(tokenize('x = "a" # note', "python"), ["ID", "=", "STR"])
        self.assertEqual(tokenize("int n = 5; // c\n/* block */", "cpp"), ["int", "ID", "=", "NUM", ";"])

    def test_empty_code_is_not_similar(self):
        self.assertEqual(similarity("", "", "python"), 0.0)

    def test_short_programs_are_not_compared(self):
        # Two independent answers to "sum of two numbers" are token-identical; that is not copying.
        short = "a, b = map(int, input().split())\nprint(a + b)\n"
        self.assertLess(len(tokenize(short, "python")), MIN_TOKENS)
        self.assertEqual(similarity(short, "x, y = map(int, input().split())\nprint(x + y)\n", "python"), 0.0)

    def test_comment_markers_inside_strings_do_not_hide_code(self):
        copied = ORIGINAL_JS.replace("function solve", 'const open = "/*";\nfunction solve').replace(
            "console.log", 'const close = "*/";\nconsole.log')
        self.assertGreaterEqual(similarity(ORIGINAL_JS, copied, "javascript"), 0.85)
        self.assertIn("for", tokenize('const s = "/*"; for (;;) {} const e = "*/";', "javascript"))

    def test_quotes_inside_comments_do_not_start_strings(self):
        self.assertEqual(tokenize("// it's fine\nint x;", "cpp"), ["int", "ID", ";"])


class _Fixture(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher",
                                                email_verified=True)
        self.other_teacher = User.objects.create_user(email="o@example.com", password=PASSWORD, role="teacher",
                                                      email_verified=True)
        self.admin = User.objects.create_superuser(email="a@example.com", password=PASSWORD)
        self.students = [User.objects.create_user(email=f"s{i}@example.com", password=PASSWORD, role="student",
                                                  email_verified=True) for i in range(3)]
        self.problem = Problem.objects.create(title="Even sum", statement="x", created_by=self.teacher,
                                              status="published", marks=10)
        now = timezone.now()
        self.assessment = Assessment.objects.create(owner=self.teacher, title="Quiz", starts_at=now - timedelta(hours=1),
                                                    ends_at=now + timedelta(hours=1), duration_minutes=60,
                                                    allowed_languages=["python"])
        AssessmentProblem.objects.create(assessment=self.assessment, problem=self.problem)
        self.attempts = [Attempt.objects.create(assessment=self.assessment, student=student,
                                                deadline=now + timedelta(hours=1)) for student in self.students]

    def submit(self, attempt, code, score=10, language="python"):
        return Submission.objects.create(attempt=attempt, student=attempt.student, problem=self.problem, kind="submit",
                                         language=language, code=code, status="finished", verdict="AC",
                                         exec_score=Decimal(1), final_score=Decimal(score))


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class SimilarityCheckTests(_Fixture):
    def test_check_stores_only_the_copied_pair(self):
        first = self.submit(self.attempts[0], ORIGINAL)
        second = self.submit(self.attempts[1], RENAMED)
        self.submit(self.attempts[2], DIFFERENT)
        self.assertEqual(check_assessment(self.assessment), 1)
        match = SimilarityMatch.objects.get()
        self.assertEqual({match.submission_a_id, match.submission_b_id}, {first.pk, second.pk})

    def test_rerun_replaces_matches_and_uses_counted_submission(self):
        self.submit(self.attempts[0], ORIGINAL)
        self.submit(self.attempts[1], RENAMED, score=5)
        check_assessment(self.assessment)
        self.submit(self.attempts[1], DIFFERENT, score=10)  # now the best (counted) submission for student 1
        self.assertEqual(check_assessment(self.assessment), 0)
        self.assertFalse(SimilarityMatch.objects.exists())

    def test_runs_and_other_languages_are_not_compared(self):
        self.submit(self.attempts[0], ORIGINAL)
        self.submit(self.attempts[1], ORIGINAL, language="javascript")
        Submission.objects.create(attempt=self.attempts[2], student=self.students[2], problem=self.problem,
                                  kind="run", language="python", code=ORIGINAL, status="finished")
        self.assertEqual(check_assessment(self.assessment), 0)

    def test_owner_runs_check_and_sees_matches(self):
        self.submit(self.attempts[0], ORIGINAL)
        self.submit(self.attempts[1], RENAMED)
        self.client.force_login(self.teacher)
        url = reverse("submissions:similarity", args=[self.assessment.pk])
        self.assertRedirects(self.client.post(url, {"threshold": "80"}), url)
        match = SimilarityMatch.objects.get()
        page = self.client.get(url + f"?match={match.pk}")
        self.assertContains(page, "s0@example.com")
        self.assertContains(page, "s1@example.com")
        self.assertContains(page, "total += value")  # side-by-side code

    def test_invalid_threshold_is_rejected(self):
        self.client.force_login(self.teacher)
        url = reverse("submissions:similarity", args=[self.assessment.pk])
        for value in ("10", "101", "abc"):
            self.client.post(url, {"threshold": value})
        self.assertFalse(SimilarityMatch.objects.exists())

    def test_other_teacher_and_students_are_refused(self):
        url = reverse("submissions:similarity", args=[self.assessment.pk])
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"threshold": "80"}).status_code, 403)
        self.client.force_login(self.students[0])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)


@override_settings(CACHES=flow.LOCMEM)
class IntegrityEventTests(_Fixture):
    def url(self, attempt=None):
        attempt = attempt or self.attempts[0]
        return reverse("assessments:api_events", args=[attempt.pk, self.problem.pk])

    def post(self, events, attempt=None, client=None):
        return (client or self.client).post(self.url(attempt), json.dumps({"events": events}),
                                            content_type="application/json")

    def test_student_records_allowed_events_only(self):
        self.client.force_login(self.students[0])
        response = self.post([{"kind": "paste", "length": 42, "text": "secret"}, {"kind": "blur"},
                              {"kind": "focus"}, {"kind": "keylog"}, "junk", {"kind": "paste", "length": True}])
        self.assertEqual(response.json(), {"stored": 4})
        events = list(IntegrityEvent.objects.values_list("kind", "detail"))
        self.assertEqual(events, [("paste", {"length": 42}), ("blur", {}), ("focus", {}), ("paste", {})])

    def test_other_student_cannot_post_to_my_attempt(self):
        self.client.force_login(self.students[1])
        self.assertEqual(self.post([{"kind": "blur"}], attempt=self.attempts[0]).status_code, 404)
        self.assertFalse(IntegrityEvent.objects.exists())

    def test_teacher_cannot_post(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.post([{"kind": "blur"}]).status_code, 403)

    def test_closed_attempt_is_refused(self):
        Attempt.objects.filter(pk=self.attempts[0].pk).update(deadline=timezone.now() - timedelta(minutes=1))
        self.client.force_login(self.students[0])
        self.assertEqual(self.post([{"kind": "blur"}]).status_code, 403)

    def test_oversize_batch_and_malformed_body_are_refused(self):
        self.client.force_login(self.students[0])
        self.assertEqual(self.post([{"kind": "blur"}] * (MAX_EVENTS_PER_BATCH + 1)).status_code, 413)
        self.assertEqual(self.client.post(self.url(), json.dumps({"events": "x"}),
                                          content_type="application/json").status_code, 400)
        self.assertFalse(IntegrityEvent.objects.exists())

    def test_total_per_problem_is_capped(self):
        IntegrityEvent.objects.bulk_create(
            IntegrityEvent(attempt=self.attempts[0], problem=self.problem, kind="blur")
            for _ in range(MAX_EVENTS_PER_PROBLEM - 2))
        self.client.force_login(self.students[0])
        self.assertEqual(self.post([{"kind": "focus"}] * 5).json(), {"stored": 2})

    def test_csrf_is_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.students[0])
        self.assertEqual(self.post([{"kind": "blur"}], client=client).status_code, 403)

    def test_solve_page_tells_students_what_is_recorded(self):
        self.client.force_login(self.students[0])
        page = self.client.get(reverse("assessments:solve", args=[self.attempts[0].pk, self.problem.pk]))
        self.assertContains(page, "Integrity notice:")
        self.assertContains(page, "how often you paste into the editor")
        self.assertContains(page, "when you leave or return to this page")

    def test_judge_sees_summary_but_student_pages_do_not(self):
        submission = self.submit(self.attempts[0], ORIGINAL)
        self.client.force_login(self.students[0])
        self.post([{"kind": "paste", "length": 120}, {"kind": "paste", "length": 30}, {"kind": "blur"}])
        student_pages = [
            reverse("assessments:solve", args=[self.attempts[0].pk, self.problem.pk]),
            reverse("assessments:attempt", args=[self.attempts[0].pk]),
            reverse("assessments:api_submission", args=[submission.pk]),
            reverse("assessments:api_submissions", args=[self.attempts[0].pk, self.problem.pk]),
        ]
        for url in student_pages:
            body = self.client.get(url).content.decode()
            self.assertNotIn("Characters pasted", body, url)
            self.assertNotIn("Left the page", body, url)
        self.client.force_login(self.teacher)
        detail = self.client.get(reverse("submissions:detail", args=[submission.pk]))
        self.assertContains(detail, "Characters pasted in total: 150")
        self.assertContains(detail, "<td>Paste</td><td>2</td>", html=False)
        self.assertContains(detail, "<td>Left the page</td><td>1</td>", html=False)


class WindowAndFullscreenEventTests(_Fixture):
    """Window focus loss and fullscreen exit (PBL 3.8), recorded apart from tab switches."""

    NEW_KINDS = ("window_blur", "window_focus", "fullscreen_exit")
    url = IntegrityEventTests.url
    post = IntegrityEventTests.post

    def test_each_new_kind_is_stored_and_its_details_dropped(self):
        self.client.force_login(self.students[0])
        response = self.post([{"kind": kind, "length": 5, "url": "http://elsewhere"} for kind in self.NEW_KINDS]
                             + [{"kind": "window_blurx"}, {"kind": "fullscreen"}])
        self.assertEqual(response.json(), {"stored": 3})
        self.assertEqual(list(IntegrityEvent.objects.values_list("kind", "detail")),
                         [(kind, {}) for kind in self.NEW_KINDS])

    def test_the_limits_apply_to_the_new_kinds(self):
        self.client.force_login(self.students[0])
        self.assertEqual(self.post([{"kind": "fullscreen_exit"}] * (MAX_EVENTS_PER_BATCH + 1)).status_code, 413)
        IntegrityEvent.objects.bulk_create(
            IntegrityEvent(attempt=self.attempts[0], problem=self.problem, kind="window_blur")
            for _ in range(MAX_EVENTS_PER_PROBLEM - 1))
        self.assertEqual(self.post([{"kind": "fullscreen_exit"}] * 3).json(), {"stored": 1})

    def test_the_judge_sees_a_count_for_each_kind_and_students_do_not(self):
        submission = self.submit(self.attempts[0], ORIGINAL)
        self.client.force_login(self.students[0])
        self.post([{"kind": "window_blur"}, {"kind": "window_focus"}, {"kind": "window_blur"},
                   {"kind": "fullscreen_exit"}, {"kind": "blur"}])
        for url in (reverse("assessments:solve", args=[self.attempts[0].pk, self.problem.pk]),
                    reverse("assessments:api_submission", args=[submission.pk])):
            body = self.client.get(url).content.decode()
            self.assertNotIn("Clicked into another window", body, url)
            self.assertNotIn("Left fullscreen</td>", body, url)
        self.client.force_login(self.teacher)
        detail = self.client.get(reverse("submissions:detail", args=[submission.pk]))
        for label, count in (("Left the page", 1), ("Clicked into another window", 2),
                             ("Came back to the window", 1), ("Left fullscreen", 1)):
            self.assertContains(detail, f"<td>{label}</td><td>{count}</td>", html=False)

    def test_the_notice_names_window_switches_and_fullscreen(self):
        self.client.force_login(self.students[0])
        page = self.client.get(reverse("assessments:solve", args=[self.attempts[0].pk, self.problem.pk]))
        self.assertContains(page, "click into another window, or leave fullscreen")
        self.assertContains(page, 'id="fullscreen"')

    def test_the_page_script_records_the_new_kinds(self):
        from django.contrib.staticfiles import finders

        with open(finders.find("assessments/solve.js"), encoding="utf-8") as handle:
            script = handle.read()
        for kind in self.NEW_KINDS:
            self.assertIn(f'logEvent("{kind}")', script)
