from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from expenses.models import AuditLog, Category, Project, Vendor
from expenses.permissions import is_admin


MANAGED_MODELS = {
    "project": (Project, "Proyecto"),
    "category": (Category, "Categoría"),
    "vendor": (Vendor, "Proveedor"),
    "user": (User, "Responsable"),
}


def _validate_status_change(kind, instance, active, actor):
    if active:
        parent = getattr(instance, "parent", None)
        if parent is not None and not parent.is_active:
            raise ValidationError(
                f"Primero debes restaurar {parent}. La jerarquía no puede depender de un registro archivado."
            )
        return

    if kind == "project" and instance.children.filter(is_active=True).exists():
        raise ValidationError("Archiva o reasigna primero los proyectos dependientes activos.")
    if kind == "category" and instance.children.filter(is_active=True).exists():
        raise ValidationError("Archiva o reasigna primero las subcategorías activas.")
    if kind == "user":
        if instance.pk == actor.pk:
            raise ValidationError("No puedes desactivar tu propio acceso.")
        if instance.managed_projects.filter(is_active=True).exists():
            raise ValidationError("Reasigna primero los proyectos activos administrados por este responsable.")
        if is_admin(instance):
            active_admins = User.objects.filter(is_active=True).filter(
                Q(is_superuser=True) | Q(groups__name="Administrador")
            ).exclude(pk=instance.pk).distinct()
            if not active_admins.exists():
                raise ValidationError("Debe permanecer al menos un administrador activo.")


@transaction.atomic
def set_management_active(kind, pk, active, actor):
    """Archive or restore a master record with locking, validation and audit."""
    try:
        model, label = MANAGED_MODELS[kind]
    except KeyError as exc:
        raise ValidationError("Tipo de registro administrativo desconocido.") from exc

    instance = model.objects.select_for_update().get(pk=pk)
    current = bool(instance.is_active)
    clears_category_review = kind == 'category' and active and instance.needs_review
    if current == active and not clears_category_review:
        return instance, False

    _validate_status_change(kind, instance, active, actor)
    instance.is_active = active
    update_fields = ["is_active"]
    if clears_category_review:
        instance.needs_review = False
        update_fields.append('needs_review')
    if hasattr(instance, "updated_at"):
        update_fields.append("updated_at")
    instance.save(update_fields=update_fields)

    AuditLog.objects.create(
        user=actor,
        action="RESTORE" if active else "ARCHIVE",
        entity_name=model.__name__,
        entity_id=str(instance.pk),
        field_changed="is_active",
        old_value=str(current),
        new_value=str(active),
        description=(
            f"{label} revisado y activado: {instance}"
            if clears_category_review
            else f"{label} {'restaurado' if active else 'archivado'}: {instance}"
        ),
    )
    return instance, True


def record_management_update(actor, instance, action, description, old_value="", new_value=""):
    """Create a compact, consistent audit event for administrative changes."""
    return AuditLog.objects.create(
        user=actor,
        action=action,
        entity_name=instance.__class__.__name__,
        entity_id=str(instance.pk),
        field_changed="administration",
        old_value=str(old_value),
        new_value=str(new_value),
        description=description,
    )
