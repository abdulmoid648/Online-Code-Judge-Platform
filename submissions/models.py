from django.conf import settings
from django.db import models

from assessments.models import Attempt
from judge.verdicts import Verdict
from problems.models import Problem
from problems.models import TestCase as ProblemCase

EXCERPT_CHARS = 4000


class Submission(models.Model):
    """A Run (public cases and optional custom input) or a Submit (every case)."""

    class Kind(models.TextChoices):
        RUN = "run", "Run"
        SUBMIT = "submit", "Submit"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        FINISHED = "finished", "Finished"

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    problem = models.ForeignKey(Problem, on_delete=models.PROTECT, related_name="submissions")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    language = models.CharField(max_length=32)
    code = models.TextField()
    custom_input = models.TextField(blank=True)
    use_custom_input = models.BooleanField(default=False)
    is_auto = models.BooleanField(default=False, help_text="Submitted automatically when time ran out.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    verdict = models.CharField(max_length=3, choices=Verdict.choices, blank=True)
    passed_count = models.PositiveIntegerField(default=0)
    total_count = models.PositiveIntegerField(default=0)
    max_time_ms = models.PositiveIntegerField(default=0)
    max_memory_kb = models.PositiveIntegerField(default=0)
    compile_output = models.TextField(blank=True)
    exec_score = models.DecimalField(max_digits=6, decimal_places=4, null=True, blank=True)
    ai_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    final_score = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    override_score = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    feedback = models.TextField(blank=True, max_length=5000)
    needs_review = models.BooleanField(default=False)
    judge_generation = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    judged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = (models.Index(fields=("attempt", "problem", "kind")), models.Index(fields=("status",)))

    @property
    def effective_score(self):
        return self.override_score if self.override_score is not None else self.final_score

    @property
    def in_progress(self):
        return self.status != self.Status.FINISHED

    def __str__(self):
        return f"{self.kind} #{self.pk} {self.verdict or self.status}"


class CaseResult(models.Model):
    """The outcome of one case. ``test_case`` is null for a Run with custom input.

    Output excerpts are staff-only for hidden cases; ``submissions.serializers`` decides
    what a student may see.
    """

    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="case_results")
    test_case = models.ForeignKey(ProblemCase, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    position = models.PositiveIntegerField()
    visibility = models.CharField(max_length=8)
    is_custom = models.BooleanField(default=False)
    verdict = models.CharField(max_length=3, choices=Verdict.choices, blank=True)
    time_ms = models.PositiveIntegerField(default=0)
    memory_kb = models.PositiveIntegerField(default=0)
    stdout_excerpt = models.TextField(blank=True)
    stderr_excerpt = models.TextField(blank=True)

    class Meta:
        ordering = ("position", "id")


class SimilarityMatch(models.Model):
    """A pair of counted submissions for one problem whose code is suspiciously similar (staff only)."""

    assessment = models.ForeignKey("assessments.Assessment", on_delete=models.CASCADE, related_name="similarity_matches")
    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="+")
    submission_a = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="+")
    submission_b = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="+")
    score = models.DecimalField(max_digits=5, decimal_places=4)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-score", "id")
        constraints = (models.UniqueConstraint(fields=("submission_a", "submission_b"), name="unique_similarity_pair"),)

    @property
    def percent(self):
        return round(float(self.score) * 100, 1)
