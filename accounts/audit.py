from accounts.models import AuditEvent


def record_event(action, *, actor=None, target=None, target_type="", target_id="", details=None):
    if target is not None:
        target_type = target_type or target._meta.label_lower
        target_id = str(target.pk)
    return AuditEvent.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
    )
