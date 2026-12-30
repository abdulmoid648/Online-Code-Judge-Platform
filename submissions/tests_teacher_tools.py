"""Teacher tools: students' drafts, the results CSV export and the test analytics."""

import csv
import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase
from django.urls import reverse

from accounts.models import AuditEvent
from assessments.models import Attempt, Draft
from submissions.models import Submission
from submissions.reports import distribution, safe_cell
from submissions.tests_judging import PASSWORD, JudgingFixture

User = get_user_model()


class ToolsFixture(JudgingFixture):
    def setUp(self):
        super().setUp()
        self.other = User.objects.create_user(email="o@example.com", password=PASSWORD, role="student",
                                              email_verified=True)
        self.other_attempt = Attempt.objects.create(assessment=self.assessment, student=self.other,
                                                    deadline=self.attempt.deadline)
        self.client.login(email="t@example.com", password=PASSWORD)

    def scored(self, attempt, problem, score, verdict="AC", **fields):
        return Submission.objects.create(
            attempt=attempt, student=attempt.student, problem=problem, kind="submit", status="finished",
            verdict=verdict, final_score=Decimal(score), language="python", code=fields.pop("code", "print(1)"),
            **fields,
        )

    def url(self, name):
        return reverse(f"submissions:{name}", args=[self.assessment.pk])


class DraftsTests(ToolsFixture):
    def setUp(self):
        super().setUp()
        Draft.objects.create(attempt=self.attempt, problem=self.problem, language="python", code="print('sent')")
        Draft.objects.create(attempt=self.other_attempt, problem=self.second, language="python",
                             code="print('still typing')")
        self.scored(self.attempt, self.problem, 100, code="print('sent')")

    def test_the_owner_sees_every_draft_and_which_were_never_submitted(self):
        response = self.client.get(self.url("drafts"))
        self.assertContains(response, "print(&#x27;still typing&#x27;)")
        self.assertContains(response, "print(&#x27;sent&#x27;)")
        states = {draft.code: draft.submitted for draft in response.context["drafts"]}
        self.assertEqual(states, {"print('sent')": True, "print('still typing')": False})

    def test_a_draft_edited_after_submitting_counts_as_not_submitted(self):
        Draft.objects.filter(attempt=self.attempt).update(code="print('changed later')")
        response = self.client.get(self.url("drafts"))
        self.assertEqual([draft.submitted for draft in response.context["drafts"]], [False, False])

    def test_filters(self):
        only_unsent = self.client.get(self.url("drafts"), {"unsubmitted": "1"}).context["drafts"]
        self.assertEqual([draft.code for draft in only_unsent], ["print('still typing')"])
        by_student = self.client.get(self.url("drafts"), {"student": "s@"}).context["drafts"]
        self.assertEqual([draft.attempt.student.email for draft in by_student], ["s@example.com"])
        by_problem = self.client.get(self.url("drafts"), {"problem": str(self.second.pk)}).context["drafts"]
        self.assertEqual([draft.problem for draft in by_problem], [self.second])

    def test_another_teacher_and_students_are_refused(self):
        User.objects.create_user(email="t2@example.com", password=PASSWORD, role="teacher", email_verified=True)
        for email in ("t2@example.com", "s@example.com"):
            self.client.logout()
            self.client.login(email=email, password=PASSWORD)
            response = self.client.get(self.url("drafts"))
            self.assertEqual(response.status_code, 403)
            self.assertNotContains(response, "still typing", status_code=403)


class ResultsCsvTests(ToolsFixture):
    def rows(self, response):
        return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))

    def test_one_row_per_student_with_scores_verdicts_and_total(self):
        self.scored(self.attempt, self.problem, 100)
        self.scored(self.attempt, self.second, 40, verdict="WA")
        self.scored(self.other_attempt, self.problem, 10, verdict="WA")
        response = self.client.get(self.url("results_csv"))
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertEqual(self.rows(response), [
            ["Student", "First score (100)", "First verdict", "Second score (100)", "Second verdict", "Total"],
            ["o@example.com", "10.00", "WA", "", "", "10.00"],
            ["s@example.com", "100.00", "AC", "40.00", "WA", "140.00"],
        ])
        self.assertTrue(AuditEvent.objects.filter(action="results_exported", target_id=str(self.assessment.pk))
                        .exists())

    def test_an_override_is_exported(self):
        self.scored(self.attempt, self.problem, 100, override_score=Decimal(55))
        self.assertEqual(self.rows(self.client.get(self.url("results_csv")))[2][1], "55.00")

    def test_formulas_in_names_cannot_run_in_a_spreadsheet(self):
        self.problem.title = "=HYPERLINK(\"http://evil\")"
        self.problem.save()
        User.objects.filter(pk=self.other.pk).update(email="@SUM(1+1)@example.com")
        header, first, _ = self.rows(self.client.get(self.url("results_csv")))
        self.assertTrue(header[1].startswith("'="))
        self.assertEqual(first[0], "'@SUM(1+1)@example.com")

    def test_another_teacher_and_students_are_refused(self):
        User.objects.create_user(email="t2@example.com", password=PASSWORD, role="teacher", email_verified=True)
        for email in ("t2@example.com", "s@example.com"):
            self.client.logout()
            self.client.login(email=email, password=PASSWORD)
            self.assertEqual(self.client.get(self.url("results_csv")).status_code, 403)
        self.assertFalse(AuditEvent.objects.filter(action="results_exported").exists())


class SafeCellTests(SimpleTestCase):
    def test_dangerous_starts_are_quoted(self):
        for text in ("=1+1", "+1", "-1", "@A1", "\tx", "\rx"):
            with self.subTest(text=text):
                self.assertEqual(safe_cell(text), "'" + text)

    def test_numbers_and_plain_text_are_unchanged(self):
        self.assertEqual(safe_cell(Decimal("12.50")), "12.50")
        self.assertEqual(safe_cell(3), "3")
        self.assertEqual(safe_cell("a@example.com"), "a@example.com")
        self.assertEqual(safe_cell(None), "")


class AnalyticsTests(ToolsFixture):
    def test_per_test_and_per_problem_figures(self):
        self.scored(self.attempt, self.problem, 0, verdict="WA")
        self.scored(self.attempt, self.problem, 100)
        self.scored(self.attempt, self.second, 50, verdict="TLE")
        self.scored(self.other_attempt, self.problem, 0, verdict="WA")
        self.scored(self.other_attempt, self.problem, 0, verdict="IE")  # a platform fault is left out
        Submission.objects.create(attempt=self.other_attempt, student=self.other, problem=self.problem,
                                  kind="run", status="finished", verdict="AC", language="python", code="x")
        stats = self.client.get(self.url("analytics")).context["stats"]
        self.assertEqual(stats["students"], 2)
        self.assertEqual(stats["submissions"], 4)
        self.assertEqual(stats["acceptance_rate"], 25)
        self.assertEqual(stats["average"], Decimal("75.00"))  # (150 + 0) / 2
        self.assertEqual([(item["code"], item["count"]) for item in stats["verdicts"]], [("WA", 2), ("AC", 1), ("TLE", 1)])
        first, second = stats["problems"]
        self.assertEqual((first["submissions"], first["acceptance_rate"], first["solved_rate"]), (3, 33, 50))
        self.assertEqual(first["average"], Decimal("50.00"))  # best counts: 100 and 0
        self.assertEqual([band["count"] for band in first["distribution"]], [1, 0, 0, 0, 0, 0, 0, 0, 0, 1])
        self.assertEqual((second["submissions"], second["students_tried"], second["average"]), (1, 1, Decimal("25.00")))
        self.assertEqual(second["verdicts"][0]["label"], "Time Limit Exceeded")

    def test_the_page_renders_with_no_students(self):
        Attempt.objects.all().delete()
        response = self.client.get(self.url("analytics"))
        self.assertContains(response, "No judged submissions yet.")
        self.assertIsNone(response.context["stats"]["average"])

    def test_another_teacher_and_students_are_refused(self):
        User.objects.create_user(email="t2@example.com", password=PASSWORD, role="teacher", email_verified=True)
        for email in ("t2@example.com", "s@example.com"):
            self.client.logout()
            self.client.login(email=email, password=PASSWORD)
            self.assertEqual(self.client.get(self.url("analytics")).status_code, 403)


class DistributionTests(SimpleTestCase):
    def test_bands_of_ten_percent_with_full_marks_in_the_top_band(self):
        counts = [band["count"] for band in distribution([0, 9.99, 10, 55, 100], 100)]
        self.assertEqual(counts, [2, 1, 0, 0, 0, 1, 0, 0, 0, 1])

    def test_bar_width_is_relative_to_the_largest_band(self):
        bands = distribution([0, 0, 50], 100)
        self.assertEqual((bands[0]["width"], bands[5]["width"], bands[9]["width"]), (100, 50, 0))

    def test_no_marks_puts_everyone_in_the_first_band(self):
        self.assertEqual(distribution([0, 0], 0)[0]["count"], 2)
