"""The site icon: served without signing in, and linked from every page."""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

LINK = '{% include "partials/favicon.html" %}'
EXTENDS = re.compile(r'{%\s*extends "([^"]+)"')
# Not pages: pieces of a page, and the HTML part of an email.
NOT_PAGES = {"partials", "emails"}
NOT_PAGE_FILES = ("_email.html", "color_theme_toggle.html")  # a plain-text email, and the theme switch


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
        """Follow {% extends %} up from each page: the base at the end must include the icon."""
        pages = {}
        for path in Path(settings.BASE_DIR).glob("*/templates/**/*.html"):
            if not NOT_PAGES & set(path.parts) and not path.name.endswith(NOT_PAGE_FILES):
                root = next(parent for parent in path.parents if parent.name == "templates")
                pages[path.relative_to(root).as_posix()] = path.read_text(encoding="utf-8")
        self.assertGreater(len(pages), 35)
        for name in pages:
            with self.subTest(page=name):
                chain, seen = name, set()
                while chain in pages and chain not in seen and LINK not in pages[chain]:
                    seen.add(chain)
                    parent = EXTENDS.search(pages[chain])
                    self.assertIsNotNone(parent, f"{chain} neither links the icon nor extends a base")
                    chain = parent.group(1)
                self.assertIn(chain, pages, f"{name} extends {chain}, which is not one of ours")
