from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        if extra_fields.get("role") == User.Role.ADMIN and not extra_fields.get("is_superuser"):
            raise ValueError("The Admin role is reserved for superuser accounts.")
        if extra_fields.get("is_superuser") and (
            extra_fields.get("role") != User.Role.ADMIN or not extra_fields.get("email_verified")
        ):
            raise ValueError("Superuser accounts must have a verified Admin role.")
        email = self.normalize_email(email).strip().lower()
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        if not password:
            raise ValueError("Superusers must have a password.")
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("role", User.Role.ADMIN)
        extra_fields.setdefault("email_verified", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superusers must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superusers must have is_superuser=True.")
        if extra_fields.get("role") != User.Role.ADMIN or extra_fields.get("email_verified") is not True:
            raise ValueError("Superusers must have the verified Admin role.")
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        TEACHER = "teacher", "Teacher / Judge"
        STUDENT = "student", "Student"

    username = None
    email = models.EmailField(unique=True, verbose_name="email address")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STUDENT)
    email_verified = models.BooleanField(default=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    def clean(self):
        super().clean()
        if self.email:
            self.email = self.email.strip().lower()
        if self.is_superuser and (
            self.role != self.Role.ADMIN or not self.email_verified or not self.is_staff
        ):
            raise ValidationError("Superuser accounts must have a verified, staff Admin role.")
        if self.role == self.Role.ADMIN and not self.is_superuser:
            raise ValidationError({"role": "The Admin role is reserved for superuser accounts."})

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        if self.role == self.Role.ADMIN and not (self.is_superuser and self.is_staff and self.email_verified):
            raise ValueError("The Admin role requires a verified superuser staff account.")
        if self.is_superuser and self.role != self.Role.ADMIN:
            raise ValueError("Superuser accounts must have the Admin role.")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class AuditEvent(models.Model):
    actor = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events"
    )
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=128, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)

    @property
    def tone(self):
        """The badge colour: green for a sign-in, red for a failure or a removal, grey for the rest."""
        if self.action.endswith(("_failed", "_refused", "_deleted", "_deactivated")):
            return "bad"
        return "ok" if self.action == "login_succeeded" else ""

    def __str__(self):
        return f"{self.action} ({self.created_at:%Y-%m-%d %H:%M:%S})"


class EmailLog(models.Model):
    """One row per email the platform tried to send. The body is not stored: it can hold sign-in links."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    kind = models.CharField(max_length=32, db_index=True)
    recipient = models.EmailField()
    subject = models.CharField(max_length=255)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.QUEUED, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=255, blank=True)
    # Set for emails that must go out only once, such as a test reminder.
    key = models.CharField(max_length=128, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.kind} to {self.recipient} ({self.status})"
