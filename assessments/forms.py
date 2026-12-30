from django import forms
from django.contrib.auth import get_user_model

from assessments.models import Assessment
from problems.languages import SUPPORTED_LANGUAGES
from problems.models import Problem
from siteconfig.services import enabled_languages

User = get_user_model()
DATETIME_INPUT = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class AssessmentForm(forms.ModelForm):
    problems = forms.ModelMultipleChoiceField(
        queryset=Problem.objects.none(), widget=forms.CheckboxSelectMultiple,
        help_text="Published problems only, shown in this order.",
    )
    allowed_languages = forms.MultipleChoiceField(
        choices=SUPPORTED_LANGUAGES, widget=forms.CheckboxSelectMultiple, initial=[code for code, _ in SUPPORTED_LANGUAGES]
    )
    assigned_students = forms.ModelMultipleChoiceField(
        queryset=User.objects.filter(role="student", is_active=True).order_by("email"),
        required=False, widget=forms.CheckboxSelectMultiple,
    )
    password = forms.CharField(
        required=False, max_length=128,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text="Optional. Leave blank to keep the current password.",
    )
    clear_password = forms.BooleanField(required=False, label="Remove the password")

    class Meta:
        model = Assessment
        fields = (
            "title", "description", "starts_at", "ends_at", "duration_minutes", "allowed_languages",
            "open_to_code", "assigned_students", "max_submissions_per_problem", "scoring_mode", "score_policy",
            "wrong_attempt_penalty_percent",
            "max_hints", "show_ai_feedback", "show_leaderboard",
        )
        labels = {
            "duration_minutes": "Duration (minutes)",
            "open_to_code": "Open to anyone with the access code",
            "max_submissions_per_problem": "Submissions per problem",
            "wrong_attempt_penalty_percent": "Penalty per wrong attempt (%)",
            "score_policy": "Which submission counts",
            "show_ai_feedback": "Show AI feedback",
        }
        widgets = {"starts_at": DATETIME_INPUT, "ends_at": DATETIME_INPUT}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        problems = Problem.objects.filter(status=Problem.Status.PUBLISHED)
        if user.role != "admin":
            problems = problems.filter(created_by=user)
        if self.instance.pk:  # keep problems already in the test selectable even if now unpublished
            problems = problems | Problem.objects.filter(assessments=self.instance)
            self.initial["problems"] = list(self.instance.ordered_problems())
        self.fields["problems"].queryset = problems.distinct().order_by("title")
        # Only languages the administrator enabled, plus any the test already uses so editing keeps them visible.
        enabled = enabled_languages()
        keep = set(self.instance.allowed_languages or []) if self.instance.pk else set()
        self.fields["allowed_languages"].choices = [
            (code, label) for code, label in SUPPORTED_LANGUAGES if code in {c for c, _ in enabled} | keep]
        if not self.instance.pk:
            self.fields["allowed_languages"].initial = [code for code, _ in enabled]
        for name in ("starts_at", "ends_at"):
            self.fields[name].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean_wrong_attempt_penalty_percent(self):
        return self.cleaned_data["wrong_attempt_penalty_percent"] or 0  # left blank means no penalty

    def clean_allowed_languages(self):
        chosen = list(self.cleaned_data["allowed_languages"])
        enabled = {code for code, _ in enabled_languages()}
        already = set(self.instance.allowed_languages or []) if self.instance.pk else set()
        if any(code not in enabled and code not in already for code in chosen):
            raise forms.ValidationError("The administrator has turned that language off.")
        return chosen

    def clean_max_hints(self):
        return self.cleaned_data["max_hints"] or 0  # left blank means off

    def clean(self):
        data = super().clean()
        starts, ends = data.get("starts_at"), data.get("ends_at")
        if starts and ends and ends <= starts:
            self.add_error("ends_at", "The test must end after it starts.")
        return data

    def save(self, commit=True):
        assessment = super().save(commit=False)
        if self.cleaned_data.get("clear_password"):
            assessment.set_password("")
        elif self.cleaned_data.get("password"):
            assessment.set_password(self.cleaned_data["password"])
        assessment.allowed_languages = list(self.cleaned_data["allowed_languages"])
        if commit:
            assessment.save()
            self.save_m2m()
            self.save_problems(assessment)
        return assessment

    def save_problems(self, assessment):
        from assessments.models import AssessmentProblem

        chosen = list(self.cleaned_data["problems"])
        assessment.problem_links.exclude(problem__in=chosen).delete()
        for order, problem in enumerate(chosen):
            AssessmentProblem.objects.update_or_create(assessment=assessment, problem=problem,
                                                       defaults={"order": order})


class JoinForm(forms.Form):
    access_code = forms.CharField(max_length=16, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    password = forms.CharField(required=False, max_length=128,
                               widget=forms.PasswordInput(attrs={"autocomplete": "off"}))
