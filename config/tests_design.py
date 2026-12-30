"""The shared design: readable colours, one dark theme, and the same look on signed-out and Django admin pages."""

import os
import re
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.emails import html_version
from accounts.models import AuditEvent, EmailLog
from assessments.forms import AssessmentForm
from assessments.models import Assessment
from problems.forms import ProblemForm
from problems.models import Problem

User = get_user_model()
PASSWORD = "Strong-Password-473!"
TOKEN = re.compile(r"(--ocj-[\w-]+):\s*([^;]+);")

# (words, background) pairs the stylesheets use: WCAG AA asks for 4.5:1.
TEXT_PAIRS = [
    *[(text, page) for text in ("text", "muted-strong", "primary-text") for page in ("bg", "surface", "surface-muted")],
    ("muted", "bg"), ("muted", "surface"), ("primary-text", "primary-soft"),
    *[(f"{tone}-text", f"{tone}-bg") for tone in ("success", "danger", "warning", "info", "neutral", "ai")],
    ("on-primary", "primary-solid"), ("on-primary", "primary-solid-hover"), ("on-primary", "danger-solid"),
    ("on-primary", "danger-solid-hover"), ("nav-text", "nav"), ("nav-text", "subnav"), ("nav-accent", "nav"),
    ("nav-accent", "subnav"), ("admin-pill-text", "admin-pill"), ("danger-text", "surface"), ("ai-text", "surface"),
    *[(f"code-{part}", "code-bg") for part in ("keyword", "string", "number", "comment", "def")],
]
# Control borders and the focus colour only have to be visible: 3:1.
SHAPE_PAIRS = [("control-border", "surface"), ("control-border", "bg"), ("primary", "surface"), ("primary", "bg")]


def luminance(colour):
    parts = [int(colour[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    red, green, blue = [part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts]
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one, two):
    dark, light = sorted((luminance(one), luminance(two)))
    return (light + 0.05) / (dark + 0.05)


class TokenTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with open(finders.find("ocj/tokens.css"), encoding="utf-8") as file:
            css = file.read()
        light, chosen, system = re.search(
            r":root {(.*?)\n}.*?:root\[data-theme=\"dark\"\] {(.*?)\n}.*?@media[^{]*{\s*:root[^{]*{(.*?)\n  }", css, re.DOTALL,
        ).groups()
        cls.light, cls.dark, cls.system_dark = (dict(TOKEN.findall(block)) for block in (light, chosen, system))

    def test_both_dark_blocks_hold_the_same_values(self):
        self.assertGreater(len(self.dark), 40)
        self.assertEqual(self.dark, self.system_dark)
        self.assertEqual(set(self.dark) - set(self.light), set())

    def test_text_and_controls_are_readable_in_both_themes(self):
        for theme, values in (("light", self.light), ("dark", self.light | self.dark)):
            for pairs, least in ((TEXT_PAIRS, 4.5), (SHAPE_PAIRS, 3)):
                for front, back in pairs:
                    with self.subTest(theme=theme, front=front, back=back):
                        ratio = contrast(values[f"--ocj-{front}"], values[f"--ocj-{back}"])
                        self.assertGreaterEqual(ratio, least)

    def test_every_token_used_by_a_stylesheet_exists(self):
        for name in ("app", "auth", "admin", "admin-login"):
            with open(finders.find(f"ocj/{name}.css"), encoding="utf-8") as file:
                used = set(re.findall(r"var\((--ocj-[\w-]+)\)", file.read()))
            with self.subTest(stylesheet=name):
                self.assertTrue(used)
                self.assertEqual(used - set(self.light), set())


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PageTests(TestCase):
    def assert_designed(self, response, status=200):
        self.assertEqual(response.status_code, status)
        for part in ("ocj/tokens.css", 'rel="icon"', "M16 1.4"):
            self.assertContains(response, part, status_code=status)

    def test_signed_out_pages(self):
        pages = {reverse(f"accounts:{name}"): 200 for name in (
            "login", "register", "password_reset", "password_reset_done", "password_reset_complete")}
        pages |= {"/accounts/verify/MQ/bad/": 400, "/accounts/activate/MQ/bad/": 400,
                  "/accounts/password-reset/confirm/MQ/bad/": 200, "/admin/login/": 200, "/nowhere/": 404}
        for url, status in pages.items():
            with self.subTest(url=url):
                self.assert_designed(self.client.get(url), status)

    def test_every_django_admin_page(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        self.client.force_login(admin)
        event = AuditEvent.objects.create(action="login_failed")
        email = EmailLog.objects.create(kind="invitation", recipient="a@example.com", subject="Hello")
        student = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student")
        user = f"/admin/accounts/user/{student.pk}"
        for url in ("/admin/", "/admin/accounts/", "/admin/accounts/user/", "/admin/accounts/user/add/",
                    f"{user}/change/", f"{user}/history/", f"{user}/password/", "/admin/accounts/auditevent/",
                    f"/admin/accounts/auditevent/{event.pk}/change/", "/admin/accounts/emaillog/",
                    f"/admin/accounts/emaillog/{email.pk}/change/", "/admin/auth/group/", "/admin/auth/group/add/",
                    "/admin/password_change/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assert_designed(response)
                self.assertContains(response, 'class="role-pill admin"')
                self.assertContains(response, "ocj/admin.css")
                self.assertContains(response, 'class="theme-switch"', count=1)
                self.assertNotContains(response, "admin/js/theme.js")  # it would save "auto" over a cleared choice

    def test_audit_events_show_a_coloured_badge_and_escape_the_action(self):
        self.client.force_login(User.objects.create_superuser(email="admin@example.com", password=PASSWORD))
        for action in ("login_failed", "login_succeeded", "role_changed", "<b>x</b>"):
            AuditEvent.objects.create(action=action)
        response = self.client.get("/admin/accounts/auditevent/")
        self.assertContains(response, '<span class="badge bad">login_failed</span>')
        self.assertContains(response, '<span class="badge ok">login_succeeded</span>')
        self.assertContains(response, '<span class="badge ">role_changed</span>')
        self.assertContains(response, "&lt;b&gt;x&lt;/b&gt;")
        self.assertNotContains(response, "<b>x</b>")

    def test_no_field_of_the_long_forms_was_left_out(self):
        teacher = User.objects.create_user(email="t@example.com", password=PASSWORD, role="teacher",
                                           email_verified=True)
        User.objects.create_user(email="s@example.com", password=PASSWORD, role="student")  # someone to assign
        problem = Problem.objects.create(title="P", statement="x", created_by=teacher, status="published")
        self.client.force_login(teacher)
        for url, form in ((reverse("problems:create"), ProblemForm()),
                          (reverse("problems:edit", args=[problem.pk]), ProblemForm(instance=problem)),
                          (reverse("assessments:manage_create"), AssessmentForm(user=teacher, instance=Assessment()))):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            html = response.content.decode()
            for name in form.fields:
                with self.subTest(url=url, field=name):
                    self.assertIn(f'name="{name}"', html)


class HeaderTests(TestCase):
    """The header must hold together even for a browser that still has an old stylesheet."""

    def setUp(self):
        user = User.objects.create_user(email="s@example.com", password=PASSWORD, role="student", email_verified=True)
        self.client.force_login(user)
        self.html = self.client.get(reverse("accounts:dashboard")).content.decode()

    def test_the_theme_switch_is_three_named_icon_buttons_without_visible_words(self):
        group = re.search(r'(?s)<div class="theme-switch" role="group" aria-label="[^"]+">(.*?)</div>', self.html).group(1)
        self.assertEqual(re.findall(r'data-theme-choice="(\w+)"', group), ["light", "auto", "dark"])
        self.assertEqual(group.count('aria-label="'), 3)
        self.assertEqual(re.sub(r"<[^>]*>|\s", "", group), "")
        self.assertEqual(self.html.count("data-theme-choice"), 3)

    def test_the_theme_is_set_before_the_page_is_drawn(self):
        head = self.html[:self.html.index("<body")]
        self.assertRegex(head, r'<script src="/static/ocj/theme\.js\?v=\w+"></script>')
        self.assertNotIn("admin/js/theme.js", head)

    def test_every_drawing_has_its_own_size(self):
        for tag in re.findall(r"<svg[^>]*>", self.html):
            with self.subTest(tag=tag):
                self.assertRegex(tag, r'\bwidth="\d+" height="\d+"')

    def test_the_icon_sheet_takes_no_place_on_the_page(self):
        self.assertRegex(self.html, r'<svg hidden width="0" height="0"[^>]*>\s*<defs>')

    def test_order_of_the_header(self):
        body = self.html[self.html.index("<body"):]
        places = [body.index(part) for part in (
            'class="skip-link"', '<header class="topbar"', 'class="brand"', 'aria-label="Main"', 'class="theme-switch"',
            'class="who"', 'class="sign-out"', "</header>", '<main id="main"')]
        self.assertEqual(places, sorted(places))
        self.assertEqual(body[:body.index("</header>")].count(">s@example.com<"), 1)


class StaticAddressTests(SimpleTestCase):
    def test_the_address_changes_with_the_contents(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(STATICFILES_DIRS=[folder]):
            finders.get_finder.cache_clear()
            self.addCleanup(finders.get_finder.cache_clear)
            file = Path(folder, "probe.css")
            file.write_text("a{}", encoding="utf-8")
            first = static("probe.css")
            self.assertRegex(first, r"/static/probe\.css\?v=[0-9a-f]{10}$")
            self.assertEqual(static("probe.css"), first)
            file.write_text("b{color:red}", encoding="utf-8")
            os.utime(file, ns=(1, 1))
            self.assertNotEqual(static("probe.css"), first)

    def test_an_unknown_file_keeps_its_plain_address(self):
        self.assertEqual(static("nothing-here.css"), "/static/nothing-here.css")


class EmailLayoutTests(SimpleTestCase):
    def test_the_link_becomes_a_button_and_stays_readable(self):
        html = html_version("verification", "Verify", "Hello,\n\nhttp://localhost:8000/v/abc/\n\nThank you.")
        self.assertEqual(html.count('href="http://localhost:8000/v/abc/"'), 2)
        self.assertIn("Verify my email", html)
        self.assertLess(html.index("Hello,"), html.index("Verify my email"))  # the button sits where the link was
        self.assertGreater(html.index("Thank you."), html.index("Verify my email"))
        self.assertNotIn("<style", html)

    def test_text_from_people_is_escaped(self):
        html = html_version("invitation", "<b>Subject</b>", "Test: <script>alert(1)</script>")
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b>Subject</b>", html)
        self.assertNotIn("<a ", html)  # no link in the text, so no button
