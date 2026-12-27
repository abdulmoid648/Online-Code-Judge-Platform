"""Problem status on the student's pages, and the optional leaderboard."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assessments.models import Attempt
from assessments.services import ATTEMPTED, NOT_ATTEMPTED, SOLVED, problem_statuses
from submissions.models import Submission
from submissions.standings import masked
from submissions.tests_judging import PASSWORD, JudgingFixture

User = get_user_model()


class ProblemStatusTests(JudgingFixture):
    def test_nothing_sent_is_not_attempted(self):
        self.assertEqual(problem_statuses(self.attempt), {self.problem.pk: NOT_ATTEMPTED, self.second.pk: NOT_ATTEMPTED})

    def test_a_run_or_a_failed_submission_is_attempted(self):
        self.submission(kind="run", status="finished", verdict="AC")
        self.submission(self.second, status="finished", verdict="WA")
        self.assertEqual(problem_statuses(self.attempt), {self.problem.pk: ATTEMPTED, self.second.pk: ATTEMPTED})

    def test_a_submission_still_being_judged_is_attempted(self):
        self.submission(status="queued", verdict="")
        self.assertEqual(problem_statuses(self.attempt)[self.problem.pk], ATTEMPTED)

    def test_an_accepted_submission_is_solved_even_after_a_later_wrong_one(self):
        self.submission(status="finished", verdict="AC", age=timedelta(minutes=5))
        self.submission(status="finished", verdict="WA")
        self.assertEqual(problem_statuses(self.attempt)[self.problem.pk], SOLVED)

    def test_an_accepted_run_is_not_solved(self):
        self.submission(kind="run", status="finished", verdict="AC")
        self.assertEqual(problem_statuses(self.attempt)[self.problem.pk], ATTEMPTED)

    def test_another_students_work_does_not_count(self):
        other = User.objects.create_user(email="o@example.com", password=PASSWORD, role="student", email_verified=True)
        attempt = Attempt.objects.create(assessment=self.assessment, student=other, deadline=self.attempt.deadline)
        Submission.objects.create(attempt=attempt, student=other, problem=self.problem, kind="submit",
                                  status="finished", verdict="AC", language="python", code="print(1)")
        self.assertEqual(problem_statuses(self.attempt)[self.problem.pk], NOT_ATTEMPTED)

    def test_the_attempt_page_and_the_solve_page_show_the_status(self):
        self.submission(status="finished", verdict="AC")
        self.client.login(email="s@example.com", password=PASSWORD)
        page = self.client.get(reverse("assessments:attempt", args=[self.attempt.pk]))
        self.assertContains(page, '<span class="status status-solved">Solved</span>', html=True)
        self.assertContains(page, '<span class="status status-not_attempted">Not attempted</span>', html=True)
        solve = self.client.get(reverse("assessments:solve", args=[self.attempt.pk, self.second.pk]))
        self.assertContains(solve, "First: Solved")
        self.assertContains(solve, "Second: Not attempted")


class LeaderboardFixture(JudgingFixture):
    def setUp(self):
        super().setUp()
        self.others = []
        for name in ("amy", "bob", "cat"):
            student = User.objects.create_user(email=f"{name}@example.com", password=PASSWORD, role="student",
                                               email_verified=True)
            attempt = Attempt.objects.create(assessment=self.assessment, student=student,
                                             deadline=self.attempt.deadline)
            self.others.append((student, attempt))

    def scored(self, attempt, problem, score, *, verdict="AC", minutes_ago=0):
        submission = Submission.objects.create(
            attempt=attempt, student=attempt.student, problem=problem, kind="submit", status="finished",
            verdict=verdict, final_score=Decimal(score), language="python", code="print('my answer')",
        )
        Submission.objects.filter(pk=submission.pk).update(created_at=timezone.now() - timedelta(minutes=minutes_ago))
        return submission

    def release(self, *, show=True):
        self.assessment.show_leaderboard = show
        self.assessment.results_released_at = timezone.now()
        self.assessment.save()

    def board(self, email, password=PASSWORD):
        self.client.logout()
        self.client.login(email=email, password=password)
        return self.client.get(reverse("submissions:leaderboard", args=[self.assessment.pk]))

    def ranks(self, response):
        return [(entry["student"].email, entry["rank"]) for entry in response.context["entries"]]


class LeaderboardOrderTests(LeaderboardFixture):
    def test_ranked_by_total_then_solved_then_time_with_shared_ranks(self):
        (_, amy_attempt), (_, bob_attempt), (_, cat_attempt) = self.others
        self.scored(amy_attempt, self.problem, 100, minutes_ago=30)
        self.scored(amy_attempt, self.second, 50, verdict="WA", minutes_ago=30)
        # Bob has the same total as Amy but solved two problems.
        self.scored(bob_attempt, self.problem, 75, minutes_ago=10)
        self.scored(bob_attempt, self.second, 75, minutes_ago=10)
        # Cat matches Amy on total and solved but finished later.
        self.scored(cat_attempt, self.problem, 100, minutes_ago=5)
        self.scored(cat_attempt, self.second, 50, verdict="WA", minutes_ago=5)
        response = self.board("t@example.com")
        self.assertEqual(self.ranks(response), [
            ("bob@example.com", 1), ("amy@example.com", 2), ("cat@example.com", 3), ("s@example.com", 4),
        ])

    def test_students_level_on_everything_share_a_rank(self):
        (_, amy_attempt), (_, bob_attempt), _ = self.others
        first = self.scored(amy_attempt, self.problem, 100, minutes_ago=10)
        second = self.scored(bob_attempt, self.problem, 100, minutes_ago=20)
        Submission.objects.filter(pk=second.pk).update(created_at=Submission.objects.get(pk=first.pk).created_at)
        ranks = self.ranks(self.board("t@example.com"))
        self.assertEqual(ranks[:2], [("amy@example.com", 1), ("bob@example.com", 1)])
        # Two students with nothing counted are level too, after the two above.
        self.assertEqual({rank for _, rank in ranks[2:]}, {3})

    def test_a_teacher_override_changes_the_rank(self):
        (_, amy_attempt), (_, bob_attempt), _ = self.others
        amys = self.scored(amy_attempt, self.problem, 100)
        self.scored(bob_attempt, self.problem, 40, verdict="WA")
        self.assertEqual(self.ranks(self.board("t@example.com"))[:2], [("amy@example.com", 1), ("bob@example.com", 2)])
        self.client.post(reverse("submissions:override", args=[amys.pk]), {"score": "30", "feedback": "copied"})
        amys.refresh_from_db()
        self.assertEqual(amys.override_score, Decimal(30))
        response = self.board("t@example.com")
        self.assertEqual(self.ranks(response)[:2], [("bob@example.com", 1), ("amy@example.com", 2)])
        self.assertEqual(response.context["entries"][1]["total"], Decimal(30))


class LeaderboardAccessTests(LeaderboardFixture):
    def setUp(self):
        super().setUp()
        self.scored(self.attempt, self.problem, 100)
        self.scored(self.others[0][1], self.problem, 60, verdict="WA")

    def test_students_cannot_see_it_before_release(self):
        self.assessment.show_leaderboard = True
        self.assessment.save()
        self.assertEqual(self.board("s@example.com").status_code, 403)

    def test_students_cannot_see_it_when_it_is_switched_off(self):
        self.release(show=False)
        self.assertEqual(self.board("s@example.com").status_code, 403)
        page = self.client.get(reverse("assessments:attempt", args=[self.attempt.pk]))
        self.assertNotContains(page, reverse("submissions:leaderboard", args=[self.assessment.pk]))

    def test_a_student_who_did_not_take_the_test_cannot_see_it(self):
        self.release()
        User.objects.create_user(email="new@example.com", password=PASSWORD, role="student", email_verified=True)
        self.assertEqual(self.board("new@example.com").status_code, 403)

    def test_another_teacher_cannot_see_it(self):
        User.objects.create_user(email="t2@example.com", password=PASSWORD, role="teacher", email_verified=True)
        self.release()
        self.assertEqual(self.board("t2@example.com").status_code, 403)

    def test_the_owner_sees_it_before_release_with_full_addresses(self):
        response = self.board("t@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "amy@example.com")
        self.assertContains(response, "Students cannot see this leaderboard")

    def test_released_students_see_their_own_row_and_masked_others(self):
        self.release()
        response = self.board("s@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "s@example.com (you)")
        for student, _ in self.others:
            self.assertNotContains(response, student.email)
            self.assertContains(response, masked(student.email))
        self.assertNotContains(response, "@example.com</td>")
        page = self.client.get(reverse("assessments:attempt", args=[self.attempt.pk]))
        self.assertContains(page, reverse("submissions:leaderboard", args=[self.assessment.pk]))

    def test_no_code_or_hidden_test_data_is_shown(self):
        from problems.models import TestCase as ProblemCase

        ProblemCase.objects.create(problem=self.problem, name="secret-case", input_text="secret-input-77",
                                   expected_output="secret-output-77", visibility="hidden", position=1)
        self.release()
        for email in ("s@example.com", "t@example.com"):
            response = self.board(email)
            self.assertNotContains(response, "my answer")
            self.assertNotContains(response, reverse("submissions:detail", args=[
                Submission.objects.filter(attempt=self.attempt).first().pk]))
            for secret in ("secret-case", "secret-input-77", "secret-output-77"):
                self.assertNotContains(response, secret)

    def test_masked_shows_only_the_first_letter(self):
        self.assertEqual(masked("amy@example.com"), "a***")


class LeaderboardSettingTests(TestCase):
    def test_the_setting_is_off_by_default(self):
        from assessments.models import Assessment

        self.assertFalse(Assessment._meta.get_field("show_leaderboard").default)
