from expenses.models import AuditLog


def audit_timeline(entity_name, entity_id, limit=20):
    return AuditLog.objects.filter(
        entity_name=entity_name, entity_id=str(entity_id),
    ).select_related('user').order_by('-timestamp')[:limit]


def record_state_transition(user, entity_name, entity_id, action, old_state, new_state, reason=''):
    old_value = getattr(old_state, 'value', str(old_state))
    new_value = getattr(new_state, 'value', str(new_state))
    details = reason.strip() or f'{old_value} -> {new_value}'
    return AuditLog.objects.create(
        user=user,
        action=action,
        entity_name=entity_name,
        entity_id=str(entity_id),
        field_changed='status',
        old_value=old_value,
        new_value=new_value,
        description=details,
    )
