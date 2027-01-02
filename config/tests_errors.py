"""Friendly error pages and structured logging (PBL 4.5 reliability)."""

import json
import logging
import os
import subprocess
import sys

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.test import Client, TestCase, override_settings
from django.urls import include, path

from config.logging import JsonFormatter

User = get_user_model()
PASSWORD = "Strong-Password-473!"


def boom(request):
    raise RuntimeError("database exploded: secret-detail-991")


def denied(request):
    raise PermissionDenied


def plain_forbidden(request):
    return HttpResponseForbidden("You do not have permission to access this test.")


def plain_bad_request(request):
    return HttpResponseBadRequest("Choose a CSV file <b>now</b>.")


def markup_forbidden(request):
    return HttpResponseForbidden("Not for <b>you</b>.")


def json_forbidden(request):
    return JsonResponse({"error": "not yours"}, status=403)


def full_page_forbidden(request):
    return HttpResponseForbidden("<!doctype html><html><body>custom page</body></html>")


urlpatterns = [
    path("t/boom/", boom), path("t/denied/", denied), path("t/plain/", plain_forbidden),
    path("t/bad/", plain_bad_request), path("t/markup/", markup_forbidden), path("t/json/", json_forbidden), path("t/full/", full_page_forbidden),
    path("", include("config.urls")),
]


@override_settings(ROOT_URLCONF="config.tests_errors", DEBUG=False,
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ErrorPageTests(TestCase):
    def test_a_missing_page_is_friendly_and_has_navigation(self):
        user = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student", email_verified=True)
        self.client.force_login(user)
        response = self.client.get("/no/such/page/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertContains(response, "Page not found", status_code=404)
        self.assertContains(response, "My tests", status_code=404)  # the normal top bar

    def test_an_unhandled_error_shows_a_friendly_page_without_details_and_is_logged(self):
        client = Client(raise_request_exception=False)
        with self.assertLogs("django.request", level="ERROR") as logs:
            response = client.get("/t/boom/")
        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "Something went wrong", status_code=500)
        self.assertNotContains(response, "secret-detail-991", status_code=500)
        self.assertNotContains(response, "Traceback", status_code=500)
        self.assertIn("secret-detail-991", "\n".join(logs.output))

    def test_permission_denied_uses_the_friendly_page(self):
        response = self.client.get("/t/denied/")
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Not allowed", status_code=403)
        self.assertContains(response, "You do not have permission to open this page.", status_code=403)

    def test_a_plain_text_refusal_gets_the_friendly_page_with_its_message(self):
        response = self.client.get("/t/plain/")
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Not allowed", status_code=403)
        self.assertContains(response, "You do not have permission to access this test.", status_code=403)

    def test_the_message_is_escaped(self):
        for url, status, escaped, raw in (("/t/bad/", 400, "Choose a CSV file &lt;b&gt;now&lt;/b&gt;.", "<b>now</b>"),
                                          ("/t/markup/", 403, "Not for &lt;b&gt;you&lt;/b&gt;.", "<b>you</b>")):
            with self.subTest(url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, status)
                self.assertContains(response, escaped, status_code=status)
                self.assertNotContains(response, raw, status_code=status)

    def test_json_and_full_pages_are_left_alone(self):
        self.assertEqual(self.client.get("/t/json/").json(), {"error": "not yours"})
        self.assertEqual(self.client.get("/t/full/").content, b"<!doctype html><html><body>custom page</body></html>")

    def test_an_expired_form_explains_what_happened(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post("/accounts/login/", {"email": "a@example.com", "password": "x"})
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Page expired", status_code=403)
        self.assertContains(response, "Nothing was saved", status_code=403)


class JsonLoggingTests(TestCase):
    def record(self, message, *args, level=logging.WARNING, **extra):
        record = logging.LogRecord("submissions.tasks", level, __file__, 1, message, args, None)
        for key, value in extra.items():
            setattr(record, key, value)
        return json.loads(JsonFormatter().format(record))

    def test_each_line_is_json_with_time_level_logger_and_message(self):
        entry = self.record("submission %s: runner unavailable", 42)
        self.assertEqual((entry["level"], entry["logger"], entry["message"]),
                         ("WARNING", "submissions.tasks", "submission 42: runner unavailable"))
        self.assertRegex(entry["time"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00$")

    def test_extra_fields_are_kept_and_objects_become_text(self):
        entry = self.record("slow", submission_id=7, status_code=500, request=object())
        self.assertEqual((entry["submission_id"], entry["status_code"]), (7, 500))
        self.assertIsInstance(entry["request"], str)

    def test_exceptions_are_included(self):
        try:
            raise ValueError("bad input")
        except ValueError:
            record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
        entry = json.loads(JsonFormatter().format(record))
        self.assertIn("ValueError: bad input", entry["exception"])

    def test_logging_is_configured_with_levels(self):
        from django.conf import settings

        self.assertEqual(settings.LOGGING["formatters"]["json"]["()"], "config.logging.JsonFormatter")
        self.assertIn(settings.LOGGING["root"]["level"], ("DEBUG", "INFO", "WARNING", "ERROR"))
        self.assertEqual(settings.LOGGING["loggers"]["django.request"]["level"], "WARNING")

    def test_the_worker_and_the_request_log_write_json_too(self):
        """Celery and Django's server each install their own plain-text log format unless told not to."""
        script = (
            "import logging, django; django.setup(); from config.celery import app; app.log.setup(loglevel='INFO')\n"
            "logging.getLogger('submissions.tasks').info('submission 7 judged')\n"
            "logging.getLogger('celery.app.trace').info('task done', extra={'data': {'args': 'reset-link-771'}})\n"
            "logging.getLogger('django.server').info('GET /health/', extra={'request': object(), 'server_time': 'now'})\n"
        )
        env = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings", "LOG_FORMAT": "json", "LOG_LEVEL": "INFO"}
        done = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=60,
                              check=True)
        entries = [json.loads(line) for line in done.stderr.splitlines()]
        self.assertEqual([(entry["level"], entry["logger"], entry["message"]) for entry in entries], [
            ("INFO", "submissions.tasks", "submission 7 judged"), ("INFO", "celery.app.trace", "task done"),
            ("INFO", "django.server", "GET /health/")])
        self.assertNotIn("request", entries[2])  # only the raw socket, which says nothing
        self.assertNotIn("reset-link-771", done.stderr)  # task arguments can hold an email with a private link
