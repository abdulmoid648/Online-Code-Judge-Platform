"""Every email type, sent through the worker with retries and logged (PBL 3.7), using Django's fake mail outbox."""

import re
from datetime import timedelta
from unittest import mock

from celery.exceptions import Retry
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from kombu.exceptions import OperationalError

from accounts.emails import deliver_email, queue_email
from accounts.models import AuditEvent, EmailLog
from assessments.emails import send_test_reminders
from assessments.models import Assessment, AssessmentProblem, Attempt
from problems.models import Problem
from problems.models import TestCase as ProblemCase
from submissions.tests_judging import run_in_worker

User = get_user_model()
PASSWORD = "Strong-Password-473!"
HIDDEN = "hidden-expected-31337"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EmailFixture(TestCase):
    def setUp(self):
        mail.outbox.clear()
        self.teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher",
                                                email_verified=True)
        self.student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student",
                                                email_verified=True)
        self.problem = Problem.objects.create(title="Echo", statement="x", created_by=self.teacher,
                                              status="published", marks=10)
        ProblemCase.objects.create(problem=self.problem, name="h", input_text="1", expected_output=HIDDEN,
                                   visibility="hidden", position=0)

    def make_test(self, *, starts_in=timedelta(hours=-1), **fields):
        now = timezone.now()
        assessment = Assessment.objects.create(owner=self.teacher, title="Week 3 quiz", starts_at=now + starts_in,
                                               ends_at=now + starts_in + timedelta(hours=2), duration_minutes=60,
                                               allowed_languages=["python"], **fields)
        AssessmentProblem.objects.create(assessment=assessment, problem=self.problem)
        return assessment

    def only_message(self):
        self.assertEqual(len(mail.outbox), 1, [message.subject for message in mail.outbox])
        return mail.outbox[0]


class EmailTypeTests(EmailFixture):
    def test_registration_sends_a_verification_link(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("accounts:register"), {
                "email": "new@example.com", "password1": "Another-Strong-Password-839!",
                "password2": "Another-Strong-Password-839!",
            })
        message = self.only_message()
        self.assertEqual((message.to, message.subject), (["new@example.com"], "Verify your Code Judge email"))
        self.assertRegex(message.body, r"https?://testserver/accounts/verify/\S+/\S+/")
        self.assertEqual(EmailLog.objects.get().kind, "verification")

    def test_an_imported_student_gets_an_invitation(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        self.client.force_login(admin)
        from django.core.files.uploadedfile import SimpleUploadedFile

        upload = SimpleUploadedFile("s.csv", b"email,first_name,last_name\nnew@example.com,New,Student\n",
                                    content_type="text/csv")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("accounts:import_students"), {"file": upload})
        message = self.only_message()
        self.assertEqual((message.to, message.subject), (["new@example.com"], "Activate your Code Judge account"))
        self.assertIn("/accounts/activate/", message.body)

    def test_password_reset_sends_a_link_and_the_log_does_not_keep_it(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("accounts:password_reset"), {"email": self.student.email})
        message = self.only_message()
        self.assertEqual(message.to, [self.student.email])
        link = re.search(r"https?://\S+", message.body).group(0)
        self.assertIn("/accounts/password-reset/confirm/", link)
        log = EmailLog.objects.get()
        self.assertEqual((log.kind, log.status), ("password_reset", EmailLog.Status.SENT))
        stored = " ".join(str(getattr(log, field.name)) for field in EmailLog._meta.fields)
        self.assertNotIn(link, stored)

    def test_assigning_a_test_emails_only_the_newly_assigned_students(self):
        other = User.objects.create_user(email="o@example.com", password=PASSWORD, role="student")
        self.client.force_login(self.teacher)
        assessment = self.make_test(starts_in=timedelta(days=1))
        assessment.assigned_students.add(self.student)
        data = {
            "title": assessment.title, "description": "",
            "starts_at": timezone.localtime(assessment.starts_at).strftime("%Y-%m-%dT%H:%M"),
            "ends_at": timezone.localtime(assessment.ends_at).strftime("%Y-%m-%dT%H:%M"), "duration_minutes": 60,
            "allowed_languages": ["python"], "open_to_code": "on", "assigned_students": [self.student.pk, other.pk],
            "problems": [self.problem.pk], "max_submissions_per_problem": 10, "scoring_mode": assessment.scoring_mode,
            "score_policy": assessment.score_policy, "max_hints": 0,
        }
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("assessments:manage_edit", args=[assessment.pk]), data)
        self.assertEqual(response.status_code, 302, response.context and response.context["form"].errors)
        message = self.only_message()
        self.assertEqual((message.to, message.subject), (["o@example.com"], "Test assigned: Week 3 quiz"))
        self.assertIn("60 minutes", message.body)

    def test_a_submission_is_confirmed_but_a_run_is_not(self):
        from assessments.services import create_submission

        assessment = self.make_test()
        attempt = Attempt.objects.create(assessment=assessment, student=self.student,
                                         deadline=timezone.now() + timedelta(hours=1))
        with self.captureOnCommitCallbacks(execute=True), mock.patch("submissions.tasks.judge_submission.delay"):
            create_submission(attempt, self.problem, kind="run", language="python", code="print('run me')")
            create_submission(attempt, self.problem, kind="submit", language="python", code="print('secret code')")
        message = self.only_message()
        self.assertEqual((message.to, message.subject), ([self.student.email], "Submission received: Echo"))
        self.assertIn("Week 3 quiz", message.body)
        self.assertIn("was received", message.body)
        for leaked in ("secret code", HIDDEN):
            self.assertNotIn(leaked, message.body)

    def test_an_automatic_submission_says_so(self):
        from assessments.services import create_submission

        attempt = Attempt.objects.create(assessment=self.make_test(), student=self.student,
                                         deadline=timezone.now() + timedelta(hours=1))
        with self.captureOnCommitCallbacks(execute=True), mock.patch("submissions.tasks.judge_submission.delay"):
            create_submission(attempt, self.problem, kind="submit", language="python", code="x=1", is_auto=True)
        self.assertIn("submitted automatically when your time ran out", self.only_message().body)

    def test_the_results_email_has_no_scores_or_test_data(self):
        assessment = self.make_test()
        Attempt.objects.create(assessment=assessment, student=self.student, deadline=timezone.now())
        self.client.force_login(self.teacher)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("submissions:release", args=[assessment.pk]))
        message = self.only_message()
        self.assertEqual((message.to, message.subject), ([self.student.email], "Results released: Week 3 quiz"))
        self.assertNotIn(HIDDEN, message.body)


class ReminderTests(EmailFixture):
    def test_assigned_students_are_reminded_once_before_a_test_opens(self):
        soon = self.make_test(starts_in=timedelta(minutes=30))
        soon.assigned_students.add(self.student)
        later = self.make_test(starts_in=timedelta(hours=5))
        later.assigned_students.add(self.student)
        started = self.make_test(starts_in=timedelta(minutes=-5))
        started.assigned_students.add(self.student)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(send_test_reminders(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(send_test_reminders(), 0)  # already reminded
        message = self.only_message()
        self.assertEqual((message.to, message.subject), ([self.student.email], "Reminder: Week 3 quiz opens soon"))

    @override_settings(TEST_REMINDER_MINUTES=10)
    def test_the_reminder_window_comes_from_settings(self):
        self.make_test(starts_in=timedelta(minutes=30)).assigned_students.add(self.student)
        self.assertEqual(send_test_reminders(), 0)

    def test_the_reminder_runs_on_a_schedule(self):
        from django.conf import settings

        tasks = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}
        self.assertIn("assessments.emails.send_test_reminders", tasks)


class DeliveryTests(EmailFixture):
    def queued(self):
        return queue_email("results", self.student.email, "Subject line", "Body text")

    def test_a_sent_email_is_logged(self):
        with self.captureOnCommitCallbacks(execute=True):
            log = self.queued()
        log.refresh_from_db()
        self.assertEqual((log.status, log.attempts, log.error), (EmailLog.Status.SENT, 1, ""))
        self.assertTrue(AuditEvent.objects.filter(action="results_email_sent", target_id=str(log.pk)).exists())

    def test_nothing_is_sent_until_the_transaction_commits(self):
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            log = self.queued()
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(log.status, EmailLog.Status.QUEUED)
        self.assertEqual(len(callbacks), 1)

    def test_retries_wait_longer_each_time_then_the_failure_is_logged(self):
        log = self.queued()
        delays = []
        with mock.patch("accounts.emails.send_mail", side_effect=OSError("connection refused")):
            for retries in range(3):
                with mock.patch.object(deliver_email, "retry", side_effect=Retry()) as retry, \
                        self.assertRaises(Retry):
                    run_in_worker(deliver_email, log.pk, "Subject line", "Body text", retries=retries)
                delays.append(retry.call_args.kwargs["countdown"])
            with self.assertLogs("accounts.emails", level="ERROR"):
                run_in_worker(deliver_email, log.pk, "Subject line", "Body text", retries=3)
        self.assertEqual(delays, [30, 60, 90])
        log.refresh_from_db()
        self.assertEqual((log.status, log.attempts), (EmailLog.Status.FAILED, 4))
        self.assertIn("connection refused", log.error)
        self.assertTrue(AuditEvent.objects.filter(action="results_email_failed").exists())

    def test_a_retry_that_succeeds_is_logged_as_sent(self):
        log = self.queued()
        with mock.patch("accounts.emails.send_mail", side_effect=OSError("busy")), \
                mock.patch.object(deliver_email, "retry", side_effect=Retry()), self.assertRaises(Retry):
            run_in_worker(deliver_email, log.pk, "Subject line", "Body text")
        run_in_worker(deliver_email, log.pk, "Subject line", "Body text", retries=1)
        log.refresh_from_db()
        self.assertEqual((log.status, log.attempts, log.error), (EmailLog.Status.SENT, 2, ""))
        self.assertEqual(len(mail.outbox), 1)

    def test_an_email_is_never_sent_twice(self):
        with self.captureOnCommitCallbacks(execute=True):
            log = self.queued()
        run_in_worker(deliver_email, log.pk, "Subject line", "Body text")
        self.assertEqual(len(mail.outbox), 1)

    def test_a_broken_queue_is_logged_and_the_action_still_succeeds(self):
        with mock.patch.object(deliver_email, "delay", side_effect=OperationalError("broker down")), \
                self.assertLogs("accounts.emails", level="ERROR"), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("accounts:password_reset"), {"email": self.student.email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        log = EmailLog.objects.get()
        self.assertEqual(log.status, EmailLog.Status.FAILED)
        self.assertIn("queue unavailable", log.error)

    def test_admins_can_read_the_log_but_not_change_it(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.queued()
        admin = User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        self.client.force_login(admin)
        page = self.client.get(reverse("admin:accounts_emaillog_changelist"))
        self.assertContains(page, "s@example.com")
        self.assertContains(self.client.get(reverse("accounts:admin_portal")), "Email log")
        log = EmailLog.objects.get()
        self.client.post(reverse("admin:accounts_emaillog_change", args=[log.pk]), {"status": "failed"})
        log.refresh_from_db()
        self.assertEqual(log.status, EmailLog.Status.SENT)
        self.client.force_login(self.teacher)
        self.assertNotEqual(self.client.get(reverse("admin:accounts_emaillog_changelist")).status_code, 200)


class SmtpSettingsTests(TestCase):
    def test_the_smtp_settings_are_read_from_the_environment(self):
        from django.conf import settings

        for name in ("EMAIL_BACKEND", "EMAIL_HOST", "EMAIL_PORT", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD",
                     "EMAIL_USE_TLS", "EMAIL_USE_SSL", "EMAIL_TIMEOUT", "DEFAULT_FROM_EMAIL"):
            self.assertTrue(hasattr(settings, name), name)
