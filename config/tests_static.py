"""Styles, scripts and fonts must load in production mode too. The test runner always sets DEBUG to False."""

import re

from django.conf import settings
from django.test import TestCase


class StaticFileTests(TestCase):
    def test_every_file_a_page_links_to_is_served_with_debug_off(self):
        self.assertFalse(settings.DEBUG)
        for page in ("/accounts/login/", "/admin/login/", "/no-such-page/"):
            links = re.findall(r'(?:href|src)="(/static/[^"]+)"', self.client.get(page).content.decode())
            self.assertTrue(links, page)
            for link in links:
                with self.subTest(page=page, link=link):
                    self.assertEqual(self.client.get(link).status_code, 200)

    def test_styles_and_scripts_keep_their_type(self):
        """Browsers refuse a stylesheet or script with the wrong type, because we send nosniff."""
        for path, content_type in (("ocj/app.css", "text/css"), ("assessments/solve.js", "text/javascript"),
                                   ("vendor/codemirror/codemirror.js", "text/javascript"),
                                   ("admin/css/base.css", "text/css")):
            with self.subTest(path=path):
                response = self.client.get(f"/static/{path}")
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response["Content-Type"].startswith(content_type), response["Content-Type"])
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                self.assertIn("default-src 'self'", response["Content-Security-Policy"])

    def test_nothing_outside_the_static_folders_is_served(self):
        for path in ("config/settings.py", "../config/settings.py", "%2e%2e/%2e%2e/config/settings.py", "ocj/",
                     "missing.css"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/static/{path}").status_code, 404)
