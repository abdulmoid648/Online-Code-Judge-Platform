"""What the rest of the platform asks of the administrator's settings."""

from django.conf import settings

from problems.languages import SUPPORTED_LANGUAGES


def current():
    from siteconfig.models import PlatformSettings

    return PlatformSettings.load()


def enabled_languages(config=None):
    """(code, label) pairs the administrator has enabled, in the platform's order."""
    enabled = set((config or current()).enabled_languages)
    return [(code, label) for code, label in SUPPORTED_LANGUAGES if code in enabled]


def language_enabled(code):
    return code in current().enabled_languages


def ai_switched_on():
    """The AI runs only when the server configures it (AI_ENABLED) and the administrator has it on."""
    return settings.AI_ENABLED and current().ai_enabled
