from unittest.mock import MagicMock, patch

from django.test import RequestFactory, SimpleTestCase

from config.health import health


class HealthCheckTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get("/health/")

    @patch("config.health.Redis.from_url")
    @patch("config.health.celery_app.control.ping")
    @patch("config.health.smtplib.SMTP")
    @patch("config.health.connections")
    def test_reports_healthy_dependencies(
        self, mock_connections, mock_smtp, mock_worker_ping, mock_redis_from_url
    ):
        mock_cursor = MagicMock()
        mock_connections.__getitem__.return_value.cursor.return_value.__enter__.return_value = mock_cursor
        mock_redis_from_url.return_value.ping.return_value = True
        mock_worker_ping.return_value = [{"celery@worker": {"ok": "pong"}}]
        mock_smtp.return_value.__enter__.return_value.noop.return_value = (250, b"ok")

        response = health(self.request)

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            response.content,
            {
                "status": "ok",
                "checks": {"database": "ok", "queue": "ok", "worker": "ok", "mail": "ok"},
            },
        )
        mock_cursor.execute.assert_called_once_with("SELECT 1")
        mock_redis_from_url.return_value.ping.assert_called_once()
        mock_worker_ping.assert_called_once_with(timeout=1)

    @patch("config.health.Redis.from_url")
    @patch("config.health.celery_app.control.ping")
    @patch("config.health.smtplib.SMTP")
    @patch("config.health.connections")
    def test_reports_unavailable_dependency(
        self, mock_connections, mock_smtp, mock_worker_ping, mock_redis_from_url
    ):
        mock_connections.__getitem__.side_effect = OSError("database unavailable")
        mock_redis_from_url.return_value.ping.return_value = True
        mock_worker_ping.return_value = [{"celery@worker": {"ok": "pong"}}]
        mock_smtp.return_value.__enter__.return_value.noop.return_value = (250, b"ok")

        response = health(self.request)

        self.assertEqual(response.status_code, 503)
        self.assertJSONEqual(
            response.content,
            {
                "status": "unavailable",
                "checks": {
                    "database": "unavailable",
                    "queue": "ok",
                    "worker": "ok",
                    "mail": "ok",
                },
            },
        )
