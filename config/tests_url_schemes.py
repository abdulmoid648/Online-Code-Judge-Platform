"""RUNNER_URL and AI_BASE_URL must be http(s): urllib would also open file:// or ftp:// (Bandit B310).

Settings are read once per process, so each case starts a fresh Python with its own environment.
"""

import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

SCRIPT = "import django; django.setup(); print('loaded')"


def load_settings(**env):
    environment = os.environ | {"DJANGO_SETTINGS_MODULE": "config.settings"} | env
    return subprocess.run([sys.executable, "-c", SCRIPT], env=environment, cwd=settings.BASE_DIR,
                          capture_output=True, text=True, timeout=60, check=False)


class UrlSchemeTests(SimpleTestCase):
    def test_other_schemes_are_refused(self):
        for name, url in (("RUNNER_URL", "file:///etc/passwd"), ("AI_BASE_URL", "ftp://models.example/v1"),
                          ("RUNNER_URL", "runner:8080")):
            with self.subTest(name=name, url=url):
                result = load_settings(**{name: url})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"{name} must start with http:// or https://", result.stderr)

    def test_http_and_https_load(self):
        result = load_settings(RUNNER_URL="http://runner:8080", AI_BASE_URL="https://models.example/v1")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "loaded"), result.stderr)
