from django import forms
from django.core.exceptions import ValidationError

from problems.languages import SUPPORTED_LANGUAGES
from problems.models import (
    MAX_CASE_TEXT_CHARS,
    MAX_CODE_CHARS,
    MAX_FORMAT_CHARS,
    MAX_STATEMENT_CHARS,
    MAX_TAG_CHARS,
    MAX_TAGS,
    Problem,
    TestCase,
    normalize_newlines,
)
from siteconfig.services import current


def _starter_field_name(language):
    return f"starter_{language}"


class ProblemForm(forms.ModelForm):
    tags = forms.CharField(
        required=False,
        max_length=MAX_TAGS * (MAX_TAG_CHARS + 2),
        help_text="Comma-separated tags, for example: arrays, graphs, beginner.",
    )

    class Meta:
        model = Problem
        fields = (
            "title",
            "statement",
            "input_format",
            "output_format",
            "constraints",
            "difficulty",
            "tags",
            "time_limit_ms",
            "memory_limit_mb",
            "marks",
            "reference_language",
            "reference_solution",
            "comparison_mode",
            "float_tolerance",
            "score_public_cases",
            "stop_at_first_failure",
            "ai_weight_percent",
            "marking_notes",
        )
        labels = {
            "time_limit_ms": "Time limit (ms)",
            "memory_limit_mb": "Memory limit (MB)",
            "ai_weight_percent": "AI judge weight (%)",
            "comparison_mode": "Output comparison",
            "float_tolerance": "Number tolerance",
        }
        help_texts = {"statement": "Markdown. Students see it rendered; use the preview to check it."}
        widgets = {
            "statement": forms.Textarea(attrs={"rows": 10}),
            "input_format": forms.Textarea(attrs={"rows": 4}),
            "output_format": forms.Textarea(attrs={"rows": 4}),
            "constraints": forms.Textarea(attrs={"rows": 4}),
            "reference_solution": forms.Textarea(attrs={"rows": 12, "spellcheck": "false"}),
            "float_tolerance": forms.NumberInput(attrs={"step": "0.00000001", "min": "0", "max": "1"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Always replace the JSON list with comma-separated text; a new instance would otherwise render "[]".
        self.initial["tags"] = ", ".join(self.instance.tags or [])
        text_limits = {
            "statement": MAX_STATEMENT_CHARS,
            "input_format": MAX_FORMAT_CHARS,
            "output_format": MAX_FORMAT_CHARS,
            "constraints": MAX_FORMAT_CHARS,
            "reference_solution": MAX_CODE_CHARS,
        }
        for name, limit in text_limits.items():
            self.fields[name].max_length = limit
            self.fields[name].validators.append(_max_length_validator(limit))
        self.fields["reference_solution"].strip = False
        self.fields["reference_solution"].help_text = (
            "Stored now; validated against every case by the sandbox runner before publishing."
        )
        starter_code = self.instance.starter_code or {}
        for language, label in SUPPORTED_LANGUAGES:
            self.fields[_starter_field_name(language)] = forms.CharField(
                label=f"Starter code ({label})",
                required=False,
                strip=False,
                max_length=MAX_CODE_CHARS,
                initial=starter_code.get(language, ""),
                widget=forms.Textarea(attrs={"rows": 6, "spellcheck": "false"}),
            )

    def starter_fields(self):
        """The starter-code boxes, one per language, for the template to group."""
        return [self[_starter_field_name(language)] for language, _ in SUPPORTED_LANGUAGES]

    def clean_time_limit_ms(self):
        value = self.cleaned_data["time_limit_ms"]
        limit = current().max_time_limit_ms
        if value is not None and value > limit:
            raise forms.ValidationError(f"The administrator allows at most {limit} ms.")
        return value

    def clean_memory_limit_mb(self):
        value = self.cleaned_data["memory_limit_mb"]
        limit = current().max_memory_limit_mb
        if value is not None and value > limit:
            raise forms.ValidationError(f"The administrator allows at most {limit} MB.")
        return value

    def clean_tags(self):
        raw_tags = self.cleaned_data["tags"]
        tags = list(dict.fromkeys(tag.strip() for tag in raw_tags.split(",") if tag.strip()))
        if len(tags) > MAX_TAGS:
            raise ValidationError(f"Use at most {MAX_TAGS} tags.")
        if any(len(tag) > MAX_TAG_CHARS for tag in tags):
            raise ValidationError(f"Each tag must be {MAX_TAG_CHARS} characters or fewer.")
        return tags

    def clean_reference_solution(self):
        return normalize_newlines(self.cleaned_data["reference_solution"])

    def clean(self):
        cleaned = super().clean()
        starter_code = {}
        for language, _label in SUPPORTED_LANGUAGES:
            code = normalize_newlines(cleaned.get(_starter_field_name(language)) or "")
            if code.strip():
                starter_code[language] = code
        self.instance.starter_code = starter_code
        return cleaned


def _max_length_validator(limit):
    def validate(value):
        if value and len(value) > limit:
            raise ValidationError(f"Use at most {limit:,} characters.")

    return validate


class TestCaseForm(forms.ModelForm):
    class Meta:
        model = TestCase
        fields = ("name", "input_text", "expected_output", "visibility", "points")
        widgets = {
            "input_text": forms.Textarea(attrs={"rows": 6, "spellcheck": "false"}),
            "expected_output": forms.Textarea(attrs={"rows": 6, "spellcheck": "false"}),
        }
        help_texts = {
            "input_text": "Passed to the program on standard input. Whitespace and newlines are kept.",
            "expected_output": "Compared with standard output using the problem's comparison mode.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("input_text", "expected_output"):
            # Keep leading/trailing whitespace: it is significant in exact comparison.
            self.fields[name].strip = False
            self.fields[name].max_length = MAX_CASE_TEXT_CHARS
            self.fields[name].validators.append(_max_length_validator(MAX_CASE_TEXT_CHARS))

    def clean_input_text(self):
        return normalize_newlines(self.cleaned_data["input_text"])

    def clean_expected_output(self):
        return normalize_newlines(self.cleaned_data["expected_output"])
