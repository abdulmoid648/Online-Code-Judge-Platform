"""The test page links only to problems its reader may open."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assessments.models import Assessment, AssessmentProblem
from problems.models import Problem

User = get_user_model()


class ProblemLinkTests(TestCase):
    """A teacher's test can use another author's problem, whose page (with its hidden cases) is closed to them."""

    def setUp(self):
        self.admin = User.objects.create_superuser(email="admin@example.com", password="Strong-Password-473!")
        self.teacher = User.objects.create_user(email="teacher@example.com", password="Strong-Password-473!",
                                                role="teacher", email_verified=True)
        now = timezone.now()
        self.test = Assessment.objects.create(owner=self.teacher, title="Quiz", starts_at=now,
                                              ends_at=now + timedelta(hours=1), duration_minutes=30)
        self.own, self.borrowed = (
            Problem.objects.create(title=title, statement="x", created_by=author, status="published")
            for title, author in (("Own problem", self.teacher), ("Borrowed problem", self.admin)))
        for order, problem in enumerate((self.own, self.borrowed)):
            AssessmentProblem.objects.create(assessment=self.test, problem=problem, order=order)

    def links(self, user):
        """The problem pages linked for this user, each with the status it opens with."""
        self.client.force_login(user)
        page = self.client.get(reverse("assessments:manage_detail", args=[self.test.pk]))
        for problem in (self.own, self.borrowed):
            self.assertContains(page, problem.title)
        addresses = {problem: reverse("problems:detail", args=[problem.pk]) for problem in (self.own, self.borrowed)}
        return {problem: self.client.get(address).status_code for problem, address in addresses.items()
                if f'href="{address}"' in page.content.decode()}

    def test_a_teacher_gets_links_only_to_their_own_problems(self):
        self.assertEqual(self.links(self.teacher), {self.own: 200})
        # The page itself stays closed, whatever the links show.
        self.assertEqual(self.client.get(reverse("problems:detail", args=[self.borrowed.pk])).status_code, 403)

    def test_an_administrator_gets_every_link(self):
        self.assertEqual(self.links(self.admin), {self.own: 200, self.borrowed: 200})
