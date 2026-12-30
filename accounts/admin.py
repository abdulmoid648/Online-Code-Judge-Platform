from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied
from django.utils.html import format_html

from accounts.audit import record_event
from accounts.forms import AdminUserChangeForm, AdminUserCreationForm
from accounts.models import AuditEvent, EmailLog, User

admin.site.site_header = "CodeJudge Administration"
admin.site.site_title = "CodeJudge Admin"
admin.site.index_title = "Accounts and platform administration"


EMAIL_TONES = {EmailLog.Status.SENT: "ok", EmailLog.Status.FAILED: "bad", EmailLog.Status.QUEUED: "info"}


def badge(text, tone=""):
    return format_html('<span class="badge {}">{}</span>', tone, text)


@admin.register(User)
class AccountUserAdmin(UserAdmin):
    add_form = AdminUserCreationForm
    form = AdminUserChangeForm
    model = User
    list_display = ("email", "first_name", "last_name", "role", "is_active", "email_verified")
    list_filter = ("role", "is_active", "email_verified", "is_staff")
    search_fields = ("email", "first_name", "last_name")
    ordering = ("email",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name")}),
        ("Role and access", {"fields": ("role", "email_verified", "is_active")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "role", "first_name", "last_name"),
            },
        ),
    )
    actions = ("deactivate_accounts", "activate_accounts")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_superuser=False)

    @admin.action(description="Deactivate selected accounts")
    def deactivate_accounts(self, request, queryset):
        for user in queryset:
            if user.pk == request.user.pk or user.is_superuser:
                continue
            user.is_active = False
            user.save(update_fields=["is_active"])
            record_event("account_deactivated", actor=request.user, target=user)

    @admin.action(description="Activate selected accounts")
    def activate_accounts(self, request, queryset):
        for user in queryset:
            if user.is_superuser:
                continue
            user.is_active = True
            user.save(update_fields=["is_active"])
            record_event("account_activated", actor=request.user, target=user)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        record_event(
            "account_updated" if change else "account_created",
            actor=request.user,
            target=obj,
            details={"role": obj.role, "is_active": obj.is_active},
        )
        if not change:
            from accounts.views import _send_verification_email

            _send_verification_email(request, obj, invitation=True)

    def delete_model(self, request, obj):
        if obj.is_superuser or obj.pk == request.user.pk:
            raise PermissionDenied("Administrator accounts cannot be deleted from this screen.")
        record_event("account_deleted", actor=request.user, target=obj)
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        objects = list(queryset)
        if any(obj.is_superuser or obj.pk == request.user.pk for obj in objects):
            raise PermissionDenied("Administrator accounts cannot be deleted from this screen.")
        for obj in objects:
            record_event("account_deleted", actor=request.user, target=obj)
        super().delete_queryset(request, User.objects.filter(pk__in=[obj.pk for obj in objects]))


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action_badge", "target_type", "target_id")
    list_filter = ("action", "created_at")
    search_fields = ("actor__email", "action", "target_type", "target_id")
    readonly_fields = ("actor", "action", "target_type", "target_id", "details", "created_at")

    @admin.display(description="action", ordering="action")
    def action_badge(self, event):
        return badge(event.action, event.tone)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    """Every email sent or failed. Read-only: the worker writes it."""

    list_display = ("created_at", "kind", "recipient", "subject", "status_badge", "attempts", "error")
    list_filter = ("status", "kind", "created_at")
    search_fields = ("recipient", "subject", "kind")
    readonly_fields = ("kind", "recipient", "subject", "status", "attempts", "error", "key", "created_at",
                       "updated_at")

    @admin.display(description="status", ordering="status")
    def status_badge(self, email):
        return badge(email.get_status_display(), EMAIL_TONES.get(email.status, ""))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
