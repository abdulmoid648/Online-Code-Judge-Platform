import csv
import io
import logging
import smtplib
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetConfirmView, redirect_to_login
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_http_methods, require_POST

from accounts.audit import record_event
from accounts.forms import AccountSetPasswordForm, LoginForm, RegistrationForm
from accounts.models import User
from accounts.security import login_is_rate_limited

logger = logging.getLogger(__name__)
CSV_MAX_BYTES = 1_000_000
CSV_MAX_ROWS = 500


def _send_verification_email(request, user, *, invitation=False):
    token = default_token_generator.make_token(user)
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    route = "accounts:activate" if invitation else "accounts:verify_email"
    verification_url = request.build_absolute_uri(reverse(route, kwargs={"uidb64": uid, "token": token}))
    subject = "Activate your Code Judge account" if invitation else "Verify your Code Judge email"
    body = f"Open this link to {'set your password and activate' if invitation else 'verify'} your account:\n\n{verification_url}\n"
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
        return True
    except (OSError, smtplib.SMTPException):
        logger.exception("Could not send account verification email")
        record_event("verification_email_failed", target=user, details={"invitation": invitation})
        return False


@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        ip_address = request.META.get("REMOTE_ADDR", "")
        if login_is_rate_limited(email, ip_address):
            form.add_error(None, "Too many failed attempts. Try again in 15 minutes.")
            return render(request, "accounts/login.html", {"form": form}, status=429)

        user = authenticate(request, email=email, password=form.cleaned_data["password"])
        if user is None:
            form.add_error(None, "Email or password is incorrect, or the account is not verified.")
        else:
            login(request, user)
            # Unticked: the session ends with the browser. Ticked: the normal session length (SESSION_COOKIE_AGE).
            request.session.set_expiry(None if form.cleaned_data["remember_me"] else 0)
            next_url = request.GET.get("next", "")
            if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                return redirect(next_url)
            return redirect(settings.LOGIN_REDIRECT_URL)
    return render(request, "accounts/login.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    return redirect(settings.LOGOUT_REDIRECT_URL)


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            form.add_error("email", "An account with this email already exists.")
        else:
            record_event("student_registered", target=user, details={"email": email})
            _send_verification_email(request, user)
            return render(request, "accounts/registration_sent.html", {"email": email})
    return render(request, "accounts/register.html", {"form": form})


def verify_email(request, uidb64, token):
    user = _get_user_from_uid(uidb64)
    if user is None or not default_token_generator.check_token(user, token):
        return render(request, "accounts/verification_result.html", {"verified": False}, status=400)
    if not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        record_event("email_verified", actor=user, target=user)
    return render(request, "accounts/verification_result.html", {"verified": True})


@require_http_methods(["GET", "POST"])
def activate_invitation(request, uidb64, token):
    user = _get_user_from_uid(uidb64)
    if user is None or not default_token_generator.check_token(user, token):
        return render(request, "accounts/verification_result.html", {"verified": False}, status=400)
    if user.has_usable_password():
        return render(request, "accounts/verification_result.html", {"verified": False}, status=400)
    form = AccountSetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        record_event("invitation_accepted", actor=user, target=user)
        return render(request, "accounts/verification_result.html", {"verified": True})
    return render(request, "accounts/activate.html", {"form": form})


def _get_user_from_uid(uidb64):
    try:
        return User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return None


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.role not in roles:
                return HttpResponseForbidden("You do not have permission to access this page.")
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_superuser or request.user.role != User.Role.ADMIN:
            return HttpResponseForbidden("Administrator access is required.")
        return view_func(request, *args, **kwargs)

    return wrapped


def dashboard(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    return render(request, "accounts/dashboard.html", {"user": request.user})


@role_required("teacher")
def teacher_portal(request):
    return render(request, "accounts/teacher_portal.html")


@role_required("student")
def student_portal(request):
    return redirect("assessments:student_home")


@admin_required
def admin_portal(request):
    return render(request, "accounts/admin_portal.html")


@admin_required
@require_http_methods(["GET", "POST"])
def import_students_csv(request):
    if request.method == "GET":
        return render(request, "accounts/import_students.html")
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return HttpResponseBadRequest("Choose a CSV file.")
    if uploaded.size > CSV_MAX_BYTES:
        return HttpResponseBadRequest("CSV file is larger than 1 MB.")
    try:
        text = uploaded.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return HttpResponseBadRequest("CSV must use UTF-8 encoding.")

    reader = csv.DictReader(io.StringIO(text))
    required_columns = {"email", "first_name", "last_name"}
    if not reader.fieldnames or not required_columns.issubset(set(reader.fieldnames)):
        return HttpResponseBadRequest("CSV must have email, first_name, and last_name columns.")

    rows = []
    seen_emails = set()
    email_field = RegistrationForm.base_fields["email"]
    for row_number, row in enumerate(reader, start=2):
        if row_number > CSV_MAX_ROWS + 1:
            return HttpResponseBadRequest(f"CSV cannot contain more than {CSV_MAX_ROWS} students.")
        email = (row.get("email") or "").strip().lower()
        try:
            email = email_field.clean(email)
        except ValidationError:
            return HttpResponseBadRequest(f"Invalid email on CSV row {row_number}.")
        if email in seen_emails or User.objects.filter(email__iexact=email).exists():
            return HttpResponseBadRequest(f"Duplicate account email on CSV row {row_number}.")
        seen_emails.add(email)
        first_name = (row.get("first_name") or "").strip()
        last_name = (row.get("last_name") or "").strip()
        if len(first_name) > 150 or len(last_name) > 150:
            return HttpResponseBadRequest(f"Name is too long on CSV row {row_number}.")
        rows.append((email, first_name, last_name))

    if not rows:
        return HttpResponseBadRequest("CSV contains no student rows.")

    created = []
    try:
        with transaction.atomic():
            for email, first_name, last_name in rows:
                user = User.objects.create_user(
                    email=email,
                    first_name=first_name,
                    last_name=last_name,
                    role=User.Role.STUDENT,
                )
                created.append(user)
    except IntegrityError:
        return HttpResponseBadRequest("An account email already exists; no students were imported.")

    for user in created:
        record_event(
            "account_created",
            actor=request.user,
            target=user,
            details={"role": user.role, "source": "csv_import"},
        )
        _send_verification_email(request, user, invitation=True)
    record_event(
        "students_imported",
        actor=request.user,
        details={"count": len(created)},
    )
    return render(request, "accounts/import_students_result.html", {"count": len(created)})


def password_reset_complete(request):
    return render(request, "accounts/password_reset_complete.html")


class AuditedPasswordResetConfirmView(PasswordResetConfirmView):
    form_class = AccountSetPasswordForm
    template_name = "accounts/password_reset_confirm.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        record_event("password_reset", actor=self.user, target=self.user)
        return response

