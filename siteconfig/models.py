from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from problems.languages import LANGUAGE_CODES
from problems.models import MAX_MEMORY_LIMIT_MB, MAX_TIME_LIMIT_MS, MIN_MEMORY_LIMIT_MB, MIN_TIME_LIMIT_MS


def all_languages():
    return list(LANGUAGE_CODES)


class PlatformSettings(models.Model):
    """The administrator's platform-wide settings: one row, created on first use."""

    enabled_languages = models.JSONField(default=all_languages)
    max_time_limit_ms = models.PositiveIntegerField(
        default=MAX_TIME_LIMIT_MS, validators=[MinValueValidator(MIN_TIME_LIMIT_MS), MaxValueValidator(MAX_TIME_LIMIT_MS)],
        help_text=f"Highest time limit a teacher may set on a problem ({MIN_TIME_LIMIT_MS}-{MAX_TIME_LIMIT_MS} ms).",
    )
    max_memory_limit_mb = models.PositiveIntegerField(
        default=MAX_MEMORY_LIMIT_MB,
        validators=[MinValueValidator(MIN_MEMORY_LIMIT_MB), MaxValueValidator(MAX_MEMORY_LIMIT_MB)],
        help_text=f"Highest memory limit a teacher may set ({MIN_MEMORY_LIMIT_MB}-{MAX_MEMORY_LIMIT_MB} MB).",
    )
    ai_enabled = models.BooleanField(
        default=True, verbose_name="AI judge and hints on",
        help_text="Off stops every AI review and hint. On works only when the server has AI configured.",
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        verbose_name = verbose_name_plural = "platform settings"

    def clean(self):
        super().clean()
        if not isinstance(self.enabled_languages, list) or not self.enabled_languages or any(
                language not in LANGUAGE_CODES for language in self.enabled_languages):
            raise ValidationError({"enabled_languages": "Enable at least one supported language."})

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def __str__(self):
        return "Platform settings"
