from django import forms
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm, UserChangeForm
from django.contrib.auth.password_validation import validate_password
from django.template import loader

from accounts.models import User


class LoginAlertMixin:
    """Ties the page's error alert to the inputs, so a screen reader reads it with the field."""

    def add_error(self, field, error):
        super().add_error(field, error)
        if field is None:
            for name in self.alert_fields:
                self.fields[name].widget.attrs["aria-describedby"] = "login-alert"


class LoginForm(LoginAlertMixin, forms.Form):
    alert_fields = ("email", "password")

    email = forms.EmailField(max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}), strip=False)
    remember_me = forms.BooleanField(label="Remember me", required=False)


class RegistrationForm(forms.ModelForm):
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirm password",
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    class Meta:
        model = User
        fields = ("email", "first_name", "last_name")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("The passwords do not match.")
        if password1:
            candidate = User(
                email=self.cleaned_data.get("email", ""),
                first_name=self.cleaned_data.get("first_name", ""),
                last_name=self.cleaned_data.get("last_name", ""),
            )
            validate_password(password1, candidate)
        return password2

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.STUDENT
        user.set_password(self.cleaned_data["password1"])
        user.email_verified = False
        if commit:
            user.save()
        return user


class AdminUserCreationForm(forms.ModelForm):
    role = forms.ChoiceField(choices=((User.Role.TEACHER, "Teacher / Judge"), (User.Role.STUDENT, "Student")))

    class Meta:
        model = User
        fields = ("email", "role", "first_name", "last_name")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_unusable_password()
        user.email_verified = False
        if commit:
            user.save()
        return user


class AdminUserChangeForm(UserChangeForm):
    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "role", "email_verified", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = (
            (User.Role.TEACHER, "Teacher / Judge"),
            (User.Role.STUDENT, "Student"),
        )

    def clean(self):
        cleaned_data = super().clean()
        if self.instance.is_superuser and not cleaned_data.get("is_active"):
            raise forms.ValidationError("Administrator accounts cannot be deactivated from this screen.")
        return cleaned_data


class AccountPasswordResetForm(PasswordResetForm):
    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email,
                  html_email_template_name=None):
        """Send the reset link through the email worker, with retries, instead of during the request."""
        from accounts.emails import queue_email

        subject = "".join(loader.render_to_string(subject_template_name, context).splitlines())
        body = loader.render_to_string(email_template_name, context)
        queue_email("password_reset", to_email, subject, body)


class AccountSetPasswordForm(SetPasswordForm):
    pass
