import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from problems.languages import LANGUAGE_CODES
from problems.models import Problem

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I confusion


def generate_access_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))


class Assessment(models.Model):
    """A timed test (shown to users as "Test"): a set of published problems with a window."""

    class ScoringMode(models.TextChoices):
        PARTIAL = "partial", "Partial credit per test case"
        ALL_OR_NOTHING = "all_or_nothing", "All or nothing"

    class ScorePolicy(models.TextChoices):
        BEST = "best", "Best submission counts"
        LAST = "last", "Last submission counts"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_assessments")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, max_length=5000)
    problems = models.ManyToManyField(Problem, through="AssessmentProblem", related_name="assessments")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    duration_minutes = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(24 * 60)])
    allowed_languages = models.JSONField(default=list)
    access_code = models.CharField(max_length=16, unique=True, default=generate_access_code)
    password_hash = models.CharField(max_length=256, blank=True)
    open_to_code = models.BooleanField(
        default=True, help_text="Any student with the access code may join. If off, only assigned students may."
    )
    assigned_students = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="assigned_assessments")
    max_submissions_per_problem = models.PositiveIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    scoring_mode = models.CharField(max_length=16, choices=ScoringMode.choices, default=ScoringMode.PARTIAL)
    score_policy = models.CharField(max_length=8, choices=ScorePolicy.choices, default=ScorePolicy.BEST)
    wrong_attempt_penalty_percent = models.PositiveIntegerField(
        default=0, blank=True, validators=[MaxValueValidator(100)],
        help_text=("Percent of a problem's marks taken off for each wrong submission before the one that counts. "
                   "0 means no penalty."),
    )
    max_hints = models.PositiveIntegerField(
        "AI hints per student", default=0, blank=True, validators=[MaxValueValidator(20)],
        help_text="How many AI hints each student may ask for in the whole test. 0 turns hints off.",
    )
    show_ai_feedback = models.BooleanField(default=False, help_text="Show AI feedback to students after release.")
    show_leaderboard = models.BooleanField(
        default=False, help_text="Let students see the standings once results are released. Other names are masked.",
    )
    results_released_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-starts_at", "id")

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "The test must end after it starts."})
        if not isinstance(self.allowed_languages, list) or not self.allowed_languages or any(
            language not in LANGUAGE_CODES for language in self.allowed_languages
        ):
            raise ValidationError({"allowed_languages": "Choose at least one supported language."})

    def set_password(self, raw):
        self.password_hash = make_password(raw) if raw else ""

    def check_password(self, raw):
        if not self.password_hash:
            return True
        return bool(raw) and check_password(raw, self.password_hash)

    @property
    def has_password(self):
        return bool(self.password_hash)

    def is_open(self, now=None):
        now = now or timezone.now()
        return self.starts_at <= now < self.ends_at

    def ordered_problems(self):
        return [link.problem for link in self.problem_links.select_related("problem").order_by("order", "id")]

    def __str__(self):
        return self.title


class AssessmentProblem(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="problem_links")
    problem = models.ForeignKey(Problem, on_delete=models.PROTECT, related_name="assessment_links")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("order", "id")
        constraints = (models.UniqueConstraint(fields=("assessment", "problem"), name="unique_assessment_problem"),)


class Attempt(models.Model):
    """One student's sitting of a test. The deadline is fixed when the attempt starts."""

    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="attempts")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attempts")
    started_at = models.DateTimeField(default=timezone.now)
    deadline = models.DateTimeField()
    finalized_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-started_at",)
        constraints = (models.UniqueConstraint(fields=("assessment", "student"), name="unique_attempt_per_student"),)

    def is_active(self, now=None):
        now = now or timezone.now()
        return self.finalized_at is None and now < self.deadline

    def seconds_left(self, now=None):
        now = now or timezone.now()
        return max(0, int((self.deadline - now).total_seconds())) if self.finalized_at is None else 0

    def __str__(self):
        return f"{self.student} - {self.assessment}"


class Draft(models.Model):
    """Autosaved editor contents, one per attempt, problem and language."""

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="drafts")
    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="+")
    language = models.CharField(max_length=32)
    code = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        constraints = (
            models.UniqueConstraint(fields=("attempt", "problem", "language"), name="unique_draft_per_language"),
        )


class IntegrityEvent(models.Model):
    """A browser event recorded on the solve view (paste, tab or window switch, leaving fullscreen). Staff only."""

    class Kind(models.TextChoices):
        PASTE = "paste", "Paste"
        BLUR = "blur", "Left the page"
        FOCUS = "focus", "Returned to the page"
        # The page stays visible but another window (another app, a second monitor) has the focus.
        WINDOW_BLUR = "window_blur", "Clicked into another window"
        WINDOW_FOCUS = "window_focus", "Came back to the window"
        FULLSCREEN_EXIT = "fullscreen_exit", "Left fullscreen"

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="integrity_events")
    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("created_at", "id")
        indexes = (models.Index(fields=("attempt", "problem")),)


class Hint(models.Model):
    """One AI hint a student asked for, with everything needed to review it later."""

    class Status(models.TextChoices):
        PENDING = "pending", "Being written"
        DONE = "done", "Given"
        FAILED = "failed", "Not given (does not count)"

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="hints")
    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="+")
    language = models.CharField(max_length=32)
    code = models.TextField(blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    text = models.TextField(blank=True)
    raw_response = models.TextField(blank=True)  # staff and debugging only
    model = models.CharField(max_length=100, blank=True)
    prompt_version = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("created_at", "id")
