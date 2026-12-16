from django.conf import settings
from django.db import models

from problems.models import Problem


class AIReview(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DONE = "done", "Done"
        UNAVAILABLE = "unavailable", "AI unavailable (scored on tests only)"
        DISABLED = "disabled", "AI judge turned off"

    submission = models.OneToOneField("submissions.Submission", on_delete=models.CASCADE, related_name="ai_review")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    model = models.CharField(max_length=100, blank=True)
    prompt_version = models.CharField(max_length=20, blank=True)
    result = models.JSONField(null=True, blank=True)
    raw_response = models.TextField(blank=True)
    error = models.CharField(max_length=300, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class TestCaseSuggestion(models.Model):
    """An AI-proposed input. The expected output always comes from running the reference solution."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Added as a test case"
        REJECTED = "rejected", "Rejected"
        FAILED = "failed", "Reference solution failed on it"

    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="suggestions")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    input_text = models.TextField()
    expected_output = models.TextField(blank=True)
    reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "id")
