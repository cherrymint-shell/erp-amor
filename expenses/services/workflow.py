"""Expense state transitions. Call with a locked expense inside a transaction."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from expenses.models import ApprovalStatusEnum as Status, Project
from expenses.permissions import is_finance, can_request_payment
from expenses.services.audit import record_state_transition


@transaction.atomic
def transition_expense(expense, user, action, reason=''):
    if action not in ('solicitar', 'pagar', 'rechazar'):
        raise ValidationError('Acción desconocida.')
    permitted = can_request_payment(user, expense) if action == 'solicitar' else is_finance(user)
    if not permitted:
        raise PermissionDenied('No tienes permisos para esta acción.')
    if action == 'rechazar' and not reason.strip():
        raise ValidationError('Indica el motivo del rechazo.')
    expected = {'solicitar': [Status.EN_REVISION], 'pagar': [Status.SOLICITADO_FINANZAS],
                'rechazar': [Status.EN_REVISION, Status.SOLICITADO_FINANZAS]}
    if expense.approval_status not in expected[action]:
        raise ValidationError('El estado cambió o esta acción ya fue realizada. Actualiza la página.')
    old_status = expense.approval_status
    if action == 'solicitar':
        expense.approval_status = Status.SOLICITADO_FINANZAS
        expense.elevated_by = user
    elif action == 'pagar':
        expense.approval_status = Status.LIBERADO_PAGADO
        expense.paid_by = user
        expense.paid_at = timezone.now()
        if expense.project_id:
            Project.objects.filter(pk=expense.project_id).update(actual_cost_clp=F('actual_cost_clp') + expense.amount_clp)
    else:
        expense.approval_status = Status.OBSERVADO_RECHAZADO
        expense.rejection_reason = reason.strip()
    expense.save()
    record_state_transition(
        user,
        'Expense',
        expense.expense_code,
        {'solicitar': 'ELEVATE_REQUEST', 'pagar': 'APPROVE_PAYMENT', 'rechazar': 'REJECT'}[action],
        old_status,
        expense.approval_status,
        reason if action == 'rechazar' else '',
    )
