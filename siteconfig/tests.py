"""The administrator's platform settings (PBL 2.5): languages, maximum limits, AI on or off, email."""

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditEvent
from aijudge.providers import get_provider
from assessments.forms import AssessmentForm
from assessments.hints import hints_available
from assessments.models import Assessment, AssessmentProblem, Attempt
from assessments.services import RuleError, create_submission
from problems.forms import ProblemForm
from problems.models import MAX_TIME_LIMIT_MS, Problem
from siteconfig.models import PlatformSettings
from siteconfig.services import ai_switched_on, enabled_languages

User = get_user_model()
PASSWORD = "Strong-Password-473!"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class SettingsFixture(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        self.teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher",
                                                email_verified=True)
        self.student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student",
                                                email_verified=True)

    def configure(self, **fields):
        config = PlatformSettings.load()
        for name, value in fields.items():
            setattr(config, name, value)
        config.save()

    def post_settings(self, **overrides):
        data = {"enabled_languages": ["python", "cpp", "javascript"], "max_time_limit_ms": 5000,
                "max_memory_limit_mb": 512, "ai_enabled": "on"} | overrides
        data = {key: value for key, value in data.items() if value is not None}
        self.client.force_login(self.admin)
        return self.client.post(reverse("accounts:platform_settings"), data)


class SettingsPageTests(SettingsFixture):
    def test_defaults_allow_everything(self):
        config = PlatformSettings.load()
        self.assertEqual(config.enabled_languages, ["python", "cpp", "javascript"])
        self.assertEqual(config.max_time_limit_ms, MAX_TIME_LIMIT_MS)
        self.assertTrue(config.ai_enabled)

    def test_there_is_only_ever_one_row(self):
        PlatformSettings(max_time_limit_ms=2000).save()
        PlatformSettings.load()
        self.assertEqual(PlatformSettings.objects.count(), 1)
        self.assertEqual(PlatformSettings.load().max_time_limit_ms, 2000)

    def test_the_admin_saves_settings_and_the_change_is_audited(self):
        response = self.post_settings(enabled_languages=["python"], ai_enabled=None)
        self.assertRedirects(response, reverse("accounts:platform_settings"))
        config = PlatformSettings.load()
        self.assertEqual((config.enabled_languages, config.max_time_limit_ms, config.ai_enabled, config.updated_by),
                         (["python"], 5000, False, self.admin))
        event = AuditEvent.objects.get(action="platform_settings_updated")
        self.assertEqual(event.actor, self.admin)
        self.assertEqual(event.details["ai_enabled"], {"before": True, "after": False})
        self.assertEqual(event.details["enabled_languages"]["after"], ["python"])

    def test_invalid_settings_are_refused(self):
        for overrides in ({"enabled_languages": []}, {"enabled_languages": ["cobol"]},
                          {"max_time_limit_ms": MAX_TIME_LIMIT_MS + 1}, {"max_memory_limit_mb": 1}):
            with self.subTest(overrides=overrides):
                response = self.post_settings(**overrides)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
        self.assertFalse(AuditEvent.objects.filter(action="platform_settings_updated").exists())

    @override_settings(EMAIL_HOST_PASSWORD="smtp-secret-42", EMAIL_HOST_USER="mailer")
    def test_email_settings_are_shown_without_the_password(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("accounts:platform_settings"))
        self.assertContains(page, "mailer")
        self.assertNotContains(page, "smtp-secret-42")

    def test_teachers_and_students_cannot_change_settings(self):
        for user in (self.teacher, self.student):
            self.client.force_login(user)
            response = self.client.post(reverse("accounts:platform_settings"), {"enabled_languages": ["python"]})
            self.assertEqual(response.status_code, 403)
        self.assertEqual(PlatformSettings.load().enabled_languages, ["python", "cpp", "javascript"])

    def test_a_test_email_goes_to_the_admin(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("accounts:send_test_email"))
        self.assertRedirects(response, reverse("accounts:platform_settings"))
        self.assertEqual([message.to for message in mail.outbox], [["admin@example.com"]])
        self.assertTrue(AuditEvent.objects.filter(action="test_email_sent").exists())

    def test_a_failed_test_email_is_reported(self):
        self.client.force_login(self.admin)
        with mock.patch("siteconfig.views.send_mail", side_effect=OSError("refused")):
            response = self.client.post(reverse("accounts:send_test_email"), follow=True)
        self.assertContains(response, "could not be sent")
        self.assertTrue(AuditEvent.objects.filter(action="test_email_failed").exists())


class LanguageTests(SettingsFixture):
    def setUp(self):
        super().setUp()
        self.problem = Problem.objects.create(title="P", statement="x", created_by=self.teacher, status="published")
        now = timezone.now()
        self.assessment = Assessment.objects.create(
            owner=self.teacher, title="Quiz", starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1),
            duration_minutes=60, allowed_languages=["python", "cpp"])
        AssessmentProblem.objects.create(assessment=self.assessment, problem=self.problem)
        self.attempt = Attempt.objects.create(assessment=self.assessment, student=self.student,
                                              deadline=now + timedelta(hours=1))
        self.configure(enabled_languages=["python", "javascript"])

    def test_only_enabled_languages_are_listed(self):
        self.assertEqual([code for code, _ in enabled_languages()], ["python", "javascript"])

    def test_a_new_test_offers_only_enabled_languages(self):
        form = AssessmentForm(user=self.teacher)
        self.assertEqual([code for code, _ in form.fields["allowed_languages"].choices], ["python", "javascript"])
        self.assertEqual(form.fields["allowed_languages"].initial, ["python", "javascript"])

    def test_editing_a_test_keeps_its_disabled_language_visible(self):
        form = AssessmentForm(instance=self.assessment, user=self.teacher)
        self.assertEqual([code for code, _ in form.fields["allowed_languages"].choices],
                         ["python", "cpp", "javascript"])

    def test_a_student_cannot_submit_a_disabled_language(self):
        with self.assertRaisesMessage(RuleError, "turned that language off"):
            create_submission(self.attempt, self.problem, kind="submit", language="cpp", code="int main(){}")
        with mock.patch("submissions.tasks.judge_submission.delay"):
            create_submission(self.attempt, self.problem, kind="submit", language="python", code="print(1)")

    def test_the_editor_does_not_offer_a_disabled_language(self):
        self.client.force_login(self.student)
        page = self.client.get(reverse("assessments:solve", args=[self.attempt.pk, self.problem.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual([code for code, _ in page.context["languages"]], ["python"])


class LimitTests(SettingsFixture):
    def form(self, **fields):
        data = {"title": "T", "statement": "x", "difficulty": "easy", "time_limit_ms": 1000, "memory_limit_mb": 256,
                "marks": 100, "reference_language": "python", "reference_solution": "print(1)",
                "comparison_mode": "exact", "float_tolerance": "0", "ai_weight_percent": 0} | fields
        return ProblemForm(data)

    def test_problems_cannot_exceed_the_administrators_limits(self):
        self.configure(max_time_limit_ms=2000, max_memory_limit_mb=128)
        form = self.form(time_limit_ms=2500, memory_limit_mb=256)
        self.assertFalse(form.is_valid())
        self.assertIn("at most 2000 ms", form.errors["time_limit_ms"][0])
        self.assertIn("at most 128 MB", form.errors["memory_limit_mb"][0])
        self.assertNotIn("time_limit_ms", self.form(time_limit_ms=2000, memory_limit_mb=128).errors)


class AiSwitchTests(SettingsFixture):
    def setUp(self):
        super().setUp()
        self.assessment = Assessment(max_hints=3)

    @override_settings(AI_ENABLED=True)
    def test_the_admin_can_turn_the_ai_off(self):
        self.assertTrue(ai_switched_on())
        self.assertIsNotNone(get_provider())
        self.assertTrue(hints_available(self.assessment))
        self.configure(ai_enabled=False)
        self.assertFalse(ai_switched_on())
        self.assertIsNone(get_provider())
        self.assertFalse(hints_available(self.assessment))

    @override_settings(AI_ENABLED=False)
    def test_the_admin_cannot_turn_on_an_ai_the_server_lacks(self):
        self.configure(ai_enabled=True)
        self.assertIsNone(get_provider())
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("accounts:platform_settings")), "has no AI configured")
