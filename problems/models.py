from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from problems.languages import LANGUAGE_CODES, SUPPORTED_LANGUAGES

MIN_TIME_LIMIT_MS = 100
MAX_TIME_LIMIT_MS = 10_000
MIN_MEMORY_LIMIT_MB = 32
MAX_MEMORY_LIMIT_MB = 1024
MAX_MARKS = 1000
MAX_CASE_POINTS = 1000
MAX_FLOAT_TOLERANCE = Decimal(1)
MAX_CASES_PER_PROBLEM = 1000
MAX_CASE_TEXT_CHARS = 1_000_000
MAX_CODE_CHARS = 65_536
MAX_STATEMENT_CHARS = 20_000
MAX_FORMAT_CHARS = 5_000
MAX_TAGS = 20
MAX_TAG_CHARS = 40


def normalize_newlines(text):
    """Store case/code text with LF line endings so browser CRLF input matches program output."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Problem(models.Model):
    class Difficulty(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        EASY = "easy", "Easy"
        MEDIUM = "medium", "Medium"
        HARD = "hard", "Hard"
        ADVANCED = "advanced", "Advanced"

    class ComparisonMode(models.TextChoices):
        EXACT = "exact", "Exact"
        TRIM = "trim", "Ignore trailing whitespace"
        TOKENS = "tokens", "Token by token"
        FLOAT = "float", "Floating-point tolerance"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    title = models.CharField(max_length=200)
    statement = models.TextField(help_text="Markdown source. Rendered for students in a later phase.")
    input_format = models.TextField(blank=True)
    output_format = models.TextField(blank=True)
    constraints = models.TextField(blank=True)
    difficulty = models.CharField(max_length=16, choices=Difficulty.choices, default=Difficulty.BEGINNER)
    tags = models.JSONField(default=list, blank=True)
    time_limit_ms = models.PositiveIntegerField(
        default=1000, validators=[MinValueValidator(MIN_TIME_LIMIT_MS), MaxValueValidator(MAX_TIME_LIMIT_MS)]
    )
    memory_limit_mb = models.PositiveIntegerField(
        default=256, validators=[MinValueValidator(MIN_MEMORY_LIMIT_MB), MaxValueValidator(MAX_MEMORY_LIMIT_MB)]
    )
    marks = models.PositiveIntegerField(default=100, validators=[MinValueValidator(1), MaxValueValidator(MAX_MARKS)])
    starter_code = models.JSONField(default=dict, blank=True)
    reference_language = models.CharField(max_length=32, choices=SUPPORTED_LANGUAGES, default="python")
    reference_solution = models.TextField(blank=True)
    comparison_mode = models.CharField(max_length=12, choices=ComparisonMode.choices, default=ComparisonMode.TRIM)
    float_tolerance = models.DecimalField(
        max_digits=12,
        decimal_places=8,
        default=Decimal("0.000001"),
        validators=[MinValueValidator(Decimal(0)), MaxValueValidator(MAX_FLOAT_TOLERANCE)],
    )
    score_public_cases = models.BooleanField(default=False)
    stop_at_first_failure = models.BooleanField(
        default=False,
        help_text="Stop judging a submission at the first failed test case. Later cases are not run and count as failed.",
    )
    ai_weight_percent = models.PositiveIntegerField(
        default=0, validators=[MaxValueValidator(100)],
        help_text="Share of the marks decided by the AI judge (0-100). The rest comes from the test cases.",
    )
    marking_notes = models.TextField(blank=True, max_length=5000, help_text="Guidance for the AI judge.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="authored_problems",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("title", "id")

    def clean(self):
        super().clean()
        if not isinstance(self.tags, list) or any(not isinstance(tag, str) for tag in self.tags):
            raise ValidationError({"tags": "Tags must be a list of text values."})
        if not isinstance(self.starter_code, dict) or any(
            language not in LANGUAGE_CODES or not isinstance(code, str)
            for language, code in self.starter_code.items()
        ):
            raise ValidationError({"starter_code": "Starter code must map supported languages to source text."})

    def __str__(self):
        return self.title


class TestCase(models.Model):
    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public example"
        HIDDEN = "hidden", "Hidden judge case"

    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="test_cases")
    name = models.CharField(max_length=120)
    input_text = models.TextField(blank=True)
    expected_output = models.TextField(blank=True)
    visibility = models.CharField(max_length=8, choices=Visibility.choices, default=Visibility.HIDDEN)
    points = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(MAX_CASE_POINTS)])
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("position", "id")
        constraints = (
            models.UniqueConstraint(fields=("problem", "position"), name="unique_problem_case_position"),
        )

    def __str__(self):
        return f"{self.problem}: {self.name} ({self.visibility})"


class ProblemValidation(models.Model):
    """One run of the reference solution against every case, requested before publishing.

    ``case_results`` holds per-case pass/fail, status and timing only: never inputs or outputs.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the runner"
        RUNNING = "running", "Running"
        PASSED = "passed", "Passed and published"
        FAILED = "failed", "Failed"
        ERROR = "error", "Could not validate"

    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="validations")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    problem_updated_at = models.DateTimeField()
    case_results = models.JSONField(default=list, blank=True)
    messages = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")

    @property
    def in_progress(self):
        return self.status in {self.Status.PENDING, self.Status.RUNNING}

    def __str__(self):
        return f"{self.problem} validation {self.status}"
