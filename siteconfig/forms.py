from django import forms

from problems.languages import SUPPORTED_LANGUAGES
from siteconfig.models import PlatformSettings


class PlatformSettingsForm(forms.ModelForm):
    enabled_languages = forms.MultipleChoiceField(
        choices=SUPPORTED_LANGUAGES, widget=forms.CheckboxSelectMultiple,
        help_text="Teachers can offer only these in tests; students cannot run or submit a disabled language.",
    )

    class Meta:
        model = PlatformSettings
        fields = ("enabled_languages", "max_time_limit_ms", "max_memory_limit_mb", "ai_enabled")
        labels = {"max_time_limit_ms": "Highest time limit (ms)", "max_memory_limit_mb": "Highest memory limit (MB)"}

    def clean_enabled_languages(self):
        return list(self.cleaned_data["enabled_languages"])
