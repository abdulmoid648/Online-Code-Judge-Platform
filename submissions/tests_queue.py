"""The admin queue page (PBL 2.6): queued, running, failed and stuck submissions, workers and the runner."""

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from submissions.tasks import STUCK_AFTER
from submissions.tests_judging import JudgingFixture

User = get_user_model()


class QueuePageTests(JudgingFixture):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser(email="admin@example.com", password="Strong-Password-473!")
        self.client.force_login(self.admin)

    def page(self, stats=None):
        with mock.patch("submissions.views.celery_app.control.inspect") as inspect, \
                mock.patch("submissions.views.HttpRunner") as runner:
            inspect.return_value.stats.return_value = stats
            runner.return_value.healthy.return_value = True
            return self.client.get(reverse("submissions:queue"))

    def test_failed_and_stuck_submissions_are_counted(self):
        old = STUCK_AFTER + timedelta(minutes=1)
        self.submission(status="queued")  # fresh: waiting, not stuck
        self.submission(status="queued", age=old)
        self.submission(status="running", age=old)
        failed = self.submission(status="finished", verdict="IE")
        self.submission(status="finished", verdict="WA", age=old)  # old but finished: not stuck
        response = self.page()
        self.assertEqual(response.context["counts"], {"queued": 2, "running": 1, "finished": 2})
        self.assertEqual((response.context["failed"], response.context["stuck"]), (1, 2))
        self.assertContains(response, "<th>Failed (platform error, after retries)</th><td><strong>1</strong></td>",
                            html=False)
        self.assertContains(response, "<th>Waiting over 10 minutes</th><td><strong>2</strong>", html=False)
        self.assertContains(response, reverse("submissions:detail", args=[failed.pk]))

    def test_a_wrong_answer_is_not_a_failure(self):
        self.submission(status="finished", verdict="WA")
        self.submission(status="queued", verdict="IE")  # being retried, not failed yet
        self.assertEqual(self.page().context["failed"], 0)

    def test_workers_show_how_many_they_judge_at_once(self):
        response = self.page({"celery@w2": {"pool": {"max-concurrency": 8}}, "celery@w1": {"pool": {}}})
        self.assertEqual(response.context["workers"], [("celery@w1", None), ("celery@w2", 8)])
        self.assertContains(response, "celery@w2 (8 at a time)")

    def test_the_page_renders_when_the_broker_is_down(self):
        with mock.patch("submissions.views.celery_app.control.inspect", side_effect=OSError("broker down")), \
                mock.patch("submissions.views.HttpRunner") as runner:
            runner.return_value.healthy.return_value = False
            response = self.client.get(reverse("submissions:queue"))
        self.assertContains(response, "No worker responding")
        self.assertContains(response, "Unavailable")


class WorkerConcurrencyTests(TestCase):
    def test_concurrency_comes_from_the_environment(self):
        import importlib

        from config import settings as config_settings

        with mock.patch.dict("os.environ", {"WORKER_CONCURRENCY": "12"}):
            reloaded = importlib.reload(config_settings)
            self.assertEqual(reloaded.CELERY_WORKER_CONCURRENCY, 12)
        with mock.patch.dict("os.environ", {"WORKER_CONCURRENCY": "0"}), self.assertRaises(Exception) as caught:
            importlib.reload(config_settings)
        self.assertIn("WORKER_CONCURRENCY", str(caught.exception))
        importlib.reload(config_settings)

    def test_the_worker_reads_it(self):
        from django.conf import settings

        from config.celery import app

        self.assertEqual(app.conf.worker_concurrency, settings.CELERY_WORKER_CONCURRENCY)
