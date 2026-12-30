"""The administrator sign-in page: what it shows, how it fails, and how long a session lasts."""

import re

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()
TEST_CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "admin-login-tests"}}
PASSWORD = "Strong-Password-473!"
LOCKED = "Too many failed attempts. Try again in 15 minutes."


@override_settings(CACHES=TEST_CACHES, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminLoginPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        cls.student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student",
                                               email_verified=True)

    def setUp(self):
        cache.clear()
        self.url = reverse("admin:login")

    def sign_in(self, email="admin@example.com", password=PASSWORD, **extra):
        return self.client.post(self.url, {"username": email, "password": password, "next": "/admin/", **extra})

    def test_page_has_labelled_fields_and_its_own_links(self):
        response = self.client.get(self.url)
        self.assertTemplateUsed(response, "accounts/admin_login.html")
        html = response.content.decode()
        for field, kind, autocomplete in (("username", "email", "username"), ("password", "password", "current-password")):
            tag = re.search(rf'<input[^>]*name="{field}"[^>]*>', html).group(0)
            self.assertIn(f'type="{kind}"', tag)
            self.assertIn(f'autocomplete="{autocomplete}"', tag)
            self.assertIn(f'<label for="id_{field}">', html)
        self.assertContains(response, f'href="{reverse("accounts:login")}"')
        self.assertContains(response, f'href="{reverse("accounts:password_reset")}"')
        self.assertContains(response, 'class="theme-toggle"')
        self.assertNotContains(response, 'role="alert"')

    def test_page_needs_no_inline_code_or_outside_host(self):
        # A strict Content-Security-Policy blocks both.
        html = self.client.get(self.url).content.decode()
        self.assertNotRegex(html, r"<style|\sstyle=|\son\w+=|<script(?![^>]*\ssrc=)")
        self.assertNotRegex(html, r'(?:src|href)="(?:https?:)?//')

    def test_static_files_exist(self):
        html = self.client.get(self.url).content.decode()
        paths = re.findall(r'(?:src|href)="/static/([^"]+)"', html)
        self.assertEqual(len(paths), 5)
        paths += ["vendor/fonts/inter-latin.woff2", "vendor/fonts/jetbrains-mono-latin.woff2"]
        for path in paths:
            self.assertIsNotNone(finders.find(path), path)

    def test_wrong_password_is_announced_and_linked_to_the_fields(self):
        response = self.sign_in(password="wrong")
        self.assertContains(response, 'id="login-alert" role="alert"')
        self.assertContains(response, "Please enter the correct email address and password")
        self.assertContains(response, 'aria-describedby="login-alert"', count=2)
        self.assertContains(response, "<title>Error: ")
        self.assertNotContains(response, LOCKED)

    def test_lockout_says_so_for_known_and_unknown_addresses(self):
        for email in ("admin@example.com", "nobody@example.com"):
            with self.subTest(email=email):
                cache.clear()
                for _ in range(4):
                    self.assertNotContains(self.sign_in(email, "wrong"), LOCKED)
                self.assertContains(self.sign_in(email, "wrong"), LOCKED)
                self.assertContains(self.sign_in(email), LOCKED)
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_students_cannot_sign_in_here(self):
        response = self.sign_in("s@example.com")
        self.assertContains(response, 'role="alert"')
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_signed_in_student_is_told_why(self):
        self.client.force_login(self.student)
        self.assertContains(self.client.get(self.url), "signed in as s@example.com, which is not an administrator")

    def test_session_ends_with_the_browser_unless_remembered(self):
        response = self.sign_in()
        self.assertRedirects(response, "/admin/")
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.assertEqual(response.cookies["sessionid"]["max-age"], "")
        self.client.logout()
        response = self.sign_in(remember_me="on")
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertEqual(response.cookies["sessionid"]["max-age"], 14 * 24 * 3600)

    def test_next_is_kept_and_outside_hosts_are_refused(self):
        page = self.client.get(self.url, {"next": "/admin/accounts/user/"})
        self.assertContains(page, '<input type="hidden" name="next" value="/admin/accounts/user/">')
        self.assertRedirects(self.sign_in(next="/admin/accounts/user/"), "/admin/accounts/user/")
        self.client.logout()
        self.assertRedirects(self.sign_in(next="https://evil.example/"), reverse("accounts:dashboard"))
