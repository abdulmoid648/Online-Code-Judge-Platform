"""The site icon: served without signing in, and linked from every page."""

from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

LINK = '{% include "partials/favicon.html" %}'


class FaviconTests(SimpleTestCase):
    def test_icons_are_public_and_have_the_right_type(self):
        for name, kind, start in (("svg", "image/svg+xml", b"<svg"), ("png", "image/png", b"\x89PNG"),
                                  ("ico", "image/x-icon", b"\x00\x00\x01\x00")):
            with self.subTest(name=name):
                response = self.client.get(f"/favicon.{name}")
                self.assertEqual((response.status_code, response["Content-Type"]), (200, kind))
                self.assertTrue(response.content.startswith(start))
                self.assertIn("public", response["Cache-Control"])
        self.assertEqual(self.client.post("/favicon.ico").status_code, 405)

    def test_every_page_links_the_icon(self):
        pages = [path for path in Path(settings.BASE_DIR).glob("*/templates/**/*.html")
                 if "</head>" in path.read_text(encoding="utf-8")]
        self.assertGreater(len(pages), 30)
        self.assertEqual([path.name for path in pages if LINK not in path.read_text(encoding="utf-8")], [])
