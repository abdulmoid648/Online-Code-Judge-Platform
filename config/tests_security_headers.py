"""Security headers on every page (PBL 4.2), checked the way the ZAP baseline scan checks them."""

import re

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()
PASSWORD = "Strong-Password-473!"


def policy(response):
    return dict(part.strip().split(" ", 1) for part in response["Content-Security-Policy"].split(";"))


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SecurityHeaderTests(TestCase):
    def test_every_page_gets_the_headers(self):
        response = self.client.get(reverse("accounts:login"))
        rules = policy(response)
        self.assertEqual(rules["default-src"], "'self'")
        self.assertEqual(rules["object-src"], "'none'")
        self.assertEqual(rules["frame-ancestors"], "'none'")
        self.assertEqual(rules["form-action"], "'self'")
        self.assertRegex(rules["script-src"], r"^'self' 'nonce-[\w-]{16,}'$")
        self.assertNotIn("unsafe-inline", rules["script-src"])
        self.assertNotIn("unsafe-eval", rules["script-src"])
        self.assertEqual(rules["style-src"], rules["script-src"])  # 'self' and the same nonce, no 'unsafe-inline'
        self.assertIn("camera=()", response["Permissions-Policy"])
        self.assertIn("fullscreen=(self)", response["Permissions-Policy"])
        self.assertEqual(response["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertEqual(response["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(response["Cross-Origin-Embedder-Policy"], "require-corp")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["Referrer-Policy"], "same-origin")

    def test_the_django_admin_keeps_inline_styles_but_not_inline_scripts(self):
        # Its change list has a <style> block without our nonce, and its jQuery writes style attributes.
        response = self.client.get("/admin/login/")
        self.assertEqual(response.status_code, 200)
        rules = policy(response)
        self.assertRegex(rules["script-src"], r"^'self' 'nonce-[\w-]{16,}'$")
        self.assertEqual(rules["style-src"], "'self' 'unsafe-inline'")
        self.assertEqual(rules["frame-ancestors"], "'none'")
        self.assertIn("camera=()", response["Permissions-Policy"])
        self.assertNotIn("unsafe-inline", policy(self.client.get("/admin-not-really/"))["style-src"])

    def test_each_request_gets_a_new_nonce(self):
        first = policy(self.client.get(reverse("accounts:login")))["script-src"]
        second = policy(self.client.get(reverse("accounts:login")))["script-src"]
        self.assertNotEqual(first, second)

    def test_signed_in_pages_are_not_cached(self):
        user = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student", email_verified=True)
        self.client.force_login(user)
        response = self.client.get(reverse("accounts:dashboard"), follow=True)
        self.assertIn("no-store", response["Cache-Control"])

    def test_the_health_check_and_json_get_headers_too(self):
        response = self.client.get(reverse("health"))
        self.assertIn("Content-Security-Policy", response)
        self.assertIn("Permissions-Policy", response)

    def test_pages_with_inline_scripts_carry_this_requests_nonce(self):
        from datetime import timedelta

        from django.utils import timezone

        from assessments.models import Assessment, AssessmentProblem, Attempt
        from problems.models import Problem

        teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher")
        student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student",
                                           email_verified=True)
        problem = Problem.objects.create(title="P", statement="x", created_by=teacher, status="published")
        now = timezone.now()
        assessment = Assessment.objects.create(owner=teacher, title="Q", starts_at=now - timedelta(hours=1),
                                               ends_at=now + timedelta(hours=1), duration_minutes=60,
                                               allowed_languages=["python"])
        AssessmentProblem.objects.create(assessment=assessment, problem=problem)
        attempt = Attempt.objects.create(assessment=assessment, student=student, deadline=now + timedelta(hours=1))
        self.client.force_login(student)
        for url in (reverse("assessments:attempt", args=[attempt.pk]),
                    reverse("assessments:solve", args=[attempt.pk, problem.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                nonce = re.search(r"'nonce-([\w-]+)'", response["Content-Security-Policy"]).group(1)
                html = response.content.decode()
                inline = re.findall(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)([^>]*)>", html)
                self.assertTrue(inline, url)
                for attributes in inline + re.findall(r"<style([^>]*)>", html):
                    self.assertIn(f'nonce="{nonce}"', attributes)

    def test_no_template_uses_inline_event_handlers(self):
        from pathlib import Path

        from django.conf import settings

        # A style="..." attribute cannot carry a nonce, so the Content-Security-Policy would block it too.
        # Emails are exempt: mail programs read inline styles only, and no browser policy applies there.
        handler = re.compile(r"\s(on(submit|click|change|load|input)|style)=", re.IGNORECASE)
        found = [str(path) for path in Path(settings.BASE_DIR).rglob("templates/**/*.html")
                 if "emails" not in path.parts and handler.search(path.read_text(encoding="utf-8"))]
        self.assertEqual(found, [])
