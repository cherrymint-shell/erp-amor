"""Shared access rules for HTML, API and live updates."""
from django.db.models import Q


def has_role(user, *roles):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    if not hasattr(user, '_erp_roles'):
        user._erp_roles = set(user.groups.values_list('name', flat=True))
    return bool(user._erp_roles.intersection(roles))


def is_admin(user):
    return has_role(user, 'Administrador')


def is_finance(user):
    return has_role(user, 'Administrador', 'Administrador Finanzas')


def visible_projects(user, queryset):
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    queryset = queryset.filter(is_active=True)
    if has_role(user, 'Director de Proyecto', 'Project Manager') and not is_finance(user):
        return queryset.filter(Q(manager=user) | Q(created_by=user))
    return queryset


def visible_expenses(user, queryset):
    """Apply the same row-level scope used by HTML, exports and live refreshes."""
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    queryset = queryset.filter(is_archived=False)
    if is_finance(user):
        return queryset
    if has_role(user, 'Director de Proyecto', 'Project Manager'):
        return queryset.filter(
            Q(user=user) | Q(responsible_person=user) |
            Q(project__manager=user) | Q(project__created_by=user)
        ).distinct()
    return queryset.filter(Q(user=user) | Q(responsible_person=user)).distinct()


def can_manage_project(user, project):
    return is_admin(user) or user.pk in (project.manager_id, project.created_by_id)


def can_request_payment(user, expense):
    return is_admin(user) or bool(expense.project_id and expense.project.manager_id == user.pk)


def visible_requisitions(user, queryset):
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    if is_finance(user):
        return queryset
    return queryset.filter(
        Q(requester=user) | Q(project__manager=user) | Q(project__created_by=user)
    ).distinct()


def visible_purchase_orders(user, queryset):
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    if is_finance(user):
        return queryset
    return queryset.filter(
        Q(issuer=user) | Q(project__manager=user) | Q(project__created_by=user)
    ).distinct()
