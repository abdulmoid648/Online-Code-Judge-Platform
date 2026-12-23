"""Hidden test data must never reach a student: pages, JSON APIs, error responses, logs, emails."""

import json
import logging
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from assessments import tests as flow
from submissions.models import Submission

SECRETS = ("hidden-input-5d1e", "hidden-output-8b2c")


@override_settings(CACHES=flow.LOCMEM, RUNS_PER_MINUTE=100)
@mock.patch("submissions.tasks.HttpRunner", flow.FakeRunner)
class HiddenDataLeakTests(TestCase):
    # Reuse the fixture and helpers of the flow tests without running those tests twice.
    setUp = flow.AssessmentFlowTests.setUp
    start = flow.AssessmentFlowTests.start
    join = flow.AssessmentFlowTests.join
    api = flow.AssessmentFlowTests.api

    def assert_clean(self, text, where):
        for secret in SECRETS:
            self.assertNotIn(secret, text, f"hidden data leaked in {where}")

    def test_no_student_surface_contains_hidden_data(self):
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger("leak-test").debug("start")
            attempt = self.start()
            run = self.api("api_run", attempt, {"language": "python", "code": "wrong", "custom_input": "x"}).json()
            failed = self.api("api_submit", attempt, {"language": "python", "code": "wrong"}).json()
            self.api("api_submit", attempt, {"language": "python", "code": "SYNTAX ERROR"})
            errors = [
                self.api("api_submit", attempt, {"language": "brainfuck", "code": "x"}),
                self.api("api_draft", attempt, {"language": "python", "code": "x" * 100_000}),
                self.client.post(reverse("assessments:api_submit", args=[attempt.pk, self.problem.pk]), "not json",
                                 content_type="application/json"),
                self.client.get(reverse("problems:detail", args=[self.problem.pk])),
                self.client.get(reverse("problems:case_export", args=[self.problem.pk]) + "?format=json"),
                self.client.get(reverse("submissions:detail", args=[failed["id"]])),
                self.client.get(reverse("assessments:api_submission", args=[999999])),
            ]
            pages = [
                reverse("assessments:student_home"),
                reverse("assessments:attempt", args=[attempt.pk]),
                reverse("assessments:solve", args=[attempt.pk, self.problem.pk]),
                reverse("assessments:api_submissions", args=[attempt.pk, self.problem.pk]),
                reverse("assessments:api_submission", args=[run["id"]]),
                reverse("assessments:api_submission", args=[failed["id"]]),
            ]
            for url in pages:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, url)
                self.assert_clean(response.content.decode(), url)
            for response in errors:
                self.assertIn(response.status_code, {400, 403, 404}, response)
                self.assert_clean(response.content.decode(), f"error {response.status_code}")
        self.assert_clean("\n".join(logs.output), "application logs")
        failed_body = self.client.get(reverse("assessments:api_submission", args=[failed["id"]])).json()
        self.assertEqual(failed_body["verdict"], "WA")
        self.assertTrue(any(case["visibility"] == "hidden" and case["verdict"] == "WA" for case in failed_body["cases"]))

        # Released results and the release email.
        self.assessment.results_released_at = None
        self.assessment.save()
        self.client.force_login(self.teacher)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("submissions:release", args=[self.assessment.pk]))
        self.client.force_login(self.student)
        self.assert_clean(self.client.get(reverse("assessments:attempt", args=[attempt.pk])).content.decode(),
                          "released results")
        for message in mail.outbox:
            self.assert_clean(message.subject + message.body, "email")

    def test_runner_never_receives_expected_outputs(self):
        attempt = self.start()
        self.api("api_submit", attempt, {"language": "python", "code": "CORRECT"})
        self.assertNotIn("hidden-output-8b2c", json.dumps(flow.FakeRunner.calls))
        self.assertEqual(Submission.objects.get().verdict, "AC")
