"""Students are told when AI is used in judging (PBL 8, transparency), and never told otherwise."""

from django.test import override_settings
from django.urls import reverse

from submissions.tests_integrity import _Fixture

NOTICE = "AI notice:"


class AINoticeTests(_Fixture):
    def pages(self):
        self.client.force_login(self.students[0])
        attempt = self.attempts[0]
        return [self.client.get(reverse("assessments:solve", args=[attempt.pk, self.problem.pk])),
                self.client.get(reverse("assessments:attempt", args=[attempt.pk]))]

    @override_settings(AI_ENABLED=True)
    def test_students_are_told_when_ai_reviews_their_code(self):
        for page in self.pages():
            self.assertContains(page, NOTICE)
            self.assertContains(page, "never your name, your email or the hidden tests")
            self.assertContains(page, "your teacher has the final say")

    @override_settings(AI_ENABLED=False)
    def test_no_ai_notice_when_ai_is_switched_off(self):
        for page in self.pages():
            self.assertNotContains(page, NOTICE)
