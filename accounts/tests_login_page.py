"""The student and teacher sign-in page: what it shows, how errors appear, and how long a session lasts."""

import re

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()
TEST_CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "login-page-tests"}}
PASSWORD = "Strong-Password-473!"


@override_settings(CACHES=TEST_CACHES, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LoginPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User.objects.create_user(email="s@example.com", password=PASSWORD, role="student", email_verified=True)

    def setUp(self):
        cache.clear()
        self.url = reverse("accounts:login")

    def sign_in(self, email="s@example.com", password=PASSWORD, url=None, **extra):
        return self.client.post(url or self.url, {"email": email, "password": password, **extra})

    def test_fields_are_labelled_and_the_links_are_kept(self):
        response = self.client.get(self.url)
        html = response.content.decode()
        for field, kind, autocomplete in (("email", "email", "username"), ("password", "password", "current-password")):
            tag = re.search(rf'<input[^>]*name="{field}"[^>]*>', html).group(0)
            self.assertIn(f'type="{kind}"', tag)
            self.assertIn(f'id="id_{field}"', tag)
            self.assertIn(f'autocomplete="{autocomplete}"', tag)
            self.assertIn(f'<label for="id_{field}">', html)
        for name in ("accounts:register", "accounts:password_reset", "admin:login"):
            self.assertContains(response, f'href="{reverse(name)}"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertNotContains(response, 'role="alert"')

    def test_navigation_marks_the_current_page_and_shows_the_logo(self):
        for name in ("accounts:login", "accounts:register"):
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                self.assertEqual(re.findall(r'href="([^"]+)" aria-current="page"', html), [reverse(name)])
                self.assertRegex(html, r'(?s)class="brand"[^>]*>.{0,80}<svg')

    def test_page_needs_no_inline_code_or_outside_host(self):
        # A strict Content-Security-Policy blocks both.
        html = self.client.get(self.url).content.decode()
        self.assertNotRegex(html, r"<style|\sstyle=|\son\w+=|<script(?![^>]*\ssrc=)")
        self.assertNotRegex(html, r'(?:src|href)="(?:https?:)?//')
        for path in re.findall(r'(?:src|href)="/static/([^"]+)"', html):
            self.assertIsNotNone(finders.find(path), path)

    def test_wrong_password_shows_the_existing_message_and_links_it_to_the_fields(self):
        response = self.sign_in(password="wrong")
        self.assertContains(response, 'id="login-alert" role="alert"')
        self.assertContains(response, "Email or password is incorrect, or the account is not verified.")
        self.assertContains(response, 'aria-describedby="login-alert"', count=2)
        self.assertContains(response, 'value="s@example.com"')
        self.assertContains(response, "<title>Error: ")

    def test_field_errors_sit_beside_their_field(self):
        response = self.sign_in(email="not-an-email", password="")
        self.assertContains(response, "Enter a valid email address.")
        self.assertContains(response, "This field is required.")
        self.assertContains(response, 'aria-invalid="true"', count=2)
        self.assertNotContains(response, "login-alert")

    def test_lockout_is_shown_in_the_alert(self):
        for _ in range(5):
            self.sign_in(password="wrong")
        response = self.sign_in()
        self.assertContains(response, "Too many failed attempts. Try again in 15 minutes.", status_code=429)
        self.assertContains(response, 'role="alert"', status_code=429)

    def test_session_ends_with_the_browser_unless_remembered(self):
        response = self.sign_in()
        self.assertRedirects(response, reverse("accounts:dashboard"))
        self.assertEqual(response.cookies["sessionid"]["max-age"], "")
        self.client.logout()
        response = self.sign_in(remember_me="on")
        self.assertEqual(response.cookies["sessionid"]["max-age"], 14 * 24 * 3600)

    def test_next_page_is_kept(self):
        # The form has no action, so the browser posts back to the address it is on, with ?next= in it.
        html = self.client.get(f"{self.url}?next=/tests/").content.decode()
        self.assertNotIn("action=", re.search(r'<form[^>]*id="login-form"[^>]*>', html).group(0))
        response = self.sign_in(url=f"{self.url}?next=/tests/")
        self.assertRedirects(response, "/tests/")
