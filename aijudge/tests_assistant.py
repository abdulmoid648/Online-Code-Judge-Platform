"""The AI provider client and the teacher's pages for AI-suggested test cases. No real AI is called."""

import io
import json
import urllib.error
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import AuditEvent
from aijudge.assistant import create_suggestions
from aijudge.models import TestCaseSuggestion
from aijudge.providers import MockProvider, OpenAICompatibleProvider, ProviderError, get_provider
from problems.models import Problem
from problems.publishing import RunnerUnavailable

User = get_user_model()
URLOPEN = "aijudge.providers.urllib.request.urlopen"


class ProviderTests(TestCase):  # get_provider reads the platform settings row
    def provider(self, **overrides):
        return OpenAICompatibleProvider(**({"base_url": "http://ai.test/v1/", "model": "m", "api_key": "key-123",
                                            "timeout": 5} | overrides))

    def test_sends_the_prompt_and_returns_the_reply(self):
        reply = json.dumps({"choices": [{"message": {"content": '{"score": 1}'}}]}).encode()
        with mock.patch(URLOPEN, return_value=io.BytesIO(reply)) as urlopen:
            self.assertEqual(self.provider().complete("Judge this"), '{"score": 1}')
        request = urlopen.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(request.full_url, "http://ai.test/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer key-123")
        self.assertEqual((body["model"], body["messages"][-1]["content"]), ("m", "Judge this"))
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 5)

    def test_no_authorization_header_without_a_key(self):
        reply = json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode()
        with mock.patch(URLOPEN, return_value=io.BytesIO(reply)) as urlopen:
            self.provider(api_key="").complete("x")
        self.assertIsNone(urlopen.call_args.args[0].get_header("Authorization"))

    def test_rate_limit_and_server_errors_report_the_status_only(self):
        for code in (429, 500):
            error = urllib.error.HTTPError("http://ai.test", code, "no", {}, io.BytesIO(b"private body"))
            with self.subTest(code=code), mock.patch(URLOPEN, side_effect=error), \
                    self.assertRaises(ProviderError) as caught:
                self.provider().complete("x")
            self.assertIn(str(code), str(caught.exception))
            self.assertNotIn("private body", str(caught.exception))

    def test_timeouts_refused_connections_and_unreadable_replies(self):
        failures = [{"side_effect": TimeoutError()}, {"side_effect": urllib.error.URLError("refused")},
                    {"return_value": io.BytesIO(b"<html>not json")}, {"return_value": io.BytesIO(b'{"choices": []}')}]
        for failure in failures:
            with self.subTest(failure=failure), mock.patch(URLOPEN, **failure), self.assertRaises(ProviderError):
                self.provider().complete("x")

    def test_the_ai_enabled_setting_controls_the_provider(self):
        with override_settings(AI_ENABLED=False):
            self.assertIsNone(get_provider())
        with override_settings(AI_ENABLED=True):
            self.assertIsInstance(get_provider(), OpenAICompatibleProvider)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SuggestionPageTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(email="t@example.com", password="Strong-Password-473!", role="teacher",
                                                email_verified=True)
        self.problem = Problem.objects.create(title="Sum", statement="Add.", created_by=self.teacher,
                                              status="published", reference_solution="print(1)")
        self.suggestion = TestCaseSuggestion.objects.create(problem=self.problem, input_text="0 0\n",
                                                            expected_output="0\n")
        self.client.force_login(self.teacher)

    def decide(self, **data):
        response = self.client.post(reverse("aijudge:decide", args=[self.problem.pk, self.suggestion.pk]), data)
        self.suggestion.refresh_from_db()
        self.problem.refresh_from_db()
        return response

    def test_approving_adds_the_case_and_requires_validation_again(self):
        self.decide(action="approve", visibility="public")
        case = self.problem.test_cases.get()
        self.assertEqual((case.input_text, case.expected_output, case.visibility), ("0 0\n", "0\n", "public"))
        self.assertEqual((self.suggestion.status, self.problem.status), ("approved", "draft"))
        self.assertTrue(AuditEvent.objects.filter(action="ai_case_approved", actor=self.teacher).exists())

    def test_an_unclear_visibility_becomes_hidden(self):
        self.decide(action="approve", visibility="everyone")
        self.assertEqual(self.problem.test_cases.get().visibility, "hidden")

    def test_rejecting_adds_nothing(self):
        self.decide(action="reject")
        self.assertEqual((self.suggestion.status, self.problem.status), ("rejected", "published"))
        self.assertFalse(self.problem.test_cases.exists())

    def test_a_suggestion_can_be_decided_only_once(self):
        self.decide(action="approve", visibility="hidden")
        self.assertEqual(self.decide(action="approve", visibility="hidden").status_code, 404)
        self.assertEqual(self.problem.test_cases.count(), 1)

    def test_asking_for_suggestions_needs_a_reference_solution(self):
        url = reverse("aijudge:suggest", args=[self.problem.pk])
        with mock.patch("aijudge.views.suggest_test_inputs.delay") as delay:
            self.client.post(url)
            delay.assert_called_once_with(self.problem.pk, self.teacher.pk)
            delay.reset_mock()
            Problem.objects.filter(pk=self.problem.pk).update(reference_solution="  ")
            response = self.client.post(url, follow=True)
            delay.assert_not_called()
        self.assertContains(response, "Add a reference solution first")

    def test_nothing_is_suggested_when_the_ai_or_the_runner_fails(self):
        good_reply = json.dumps({"inputs": ["5 6"]})
        down = mock.Mock()
        down.run_cases.side_effect = RunnerUnavailable("down")
        attempts = [(MockProvider([ProviderError("timeout")]), None), (MockProvider(["not json"]), None),
                    (MockProvider([good_reply]), down), (None, None)]  # None: the AI is switched off
        for provider, runner in attempts:
            with self.subTest(provider=provider):
                self.assertEqual(create_suggestions(self.problem.pk, None, provider=provider, runner=runner), 0)
        self.assertEqual(TestCaseSuggestion.objects.count(), 1)
