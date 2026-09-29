"""Internal work-inbox notifications. Events contain links, never financial payloads."""
from datetime import datetime, time
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from expenses.models import WorkNotification


def role_users(*roles):
    User = get_user_model()
    return User.objects.filter(
        Q(is_superuser=True) | Q(groups__name__in=roles),
        is_active=True,
    ).distinct()


def _broadcast(recipient_ids):
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer

    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    for recipient_id in set(recipient_ids):
        async_to_sync(channel_layer.group_send)(
            f'notifications_{recipient_id}',
            {'type': 'inbox.changed'},
        )


def upsert_notifications(*, recipients, module, kind, priority, title, message,
                         target_url, entity_type, entity_id, due_at=None):
    recipient_ids = []
    for recipient in recipients:
        if not recipient or not recipient.pk or not recipient.is_active:
            continue
        recipient_ids.append(recipient.pk)
        dedupe_key = f'{entity_type}:{entity_id}:{kind}:{recipient.pk}'
        WorkNotification.objects.update_or_create(
            dedupe_key=dedupe_key,
            defaults={
                'recipient': recipient,
                'module': module,
                'kind': kind,
                'priority': priority,
                'title': title,
                'message': message,
                'target_url': target_url,
                'entity_type': entity_type,
                'entity_id': str(entity_id),
                'due_at': due_at,
                'status': WorkNotification.Status.UNREAD,
                'read_at': None,
                'resolved_at': None,
            },
        )
    if recipient_ids:
        transaction.on_commit(lambda: _broadcast(recipient_ids))


def resolve_notifications(entity_type, entity_id, *kinds):
    queryset = WorkNotification.objects.filter(
        entity_type=entity_type,
        entity_id=str(entity_id),
    ).exclude(status=WorkNotification.Status.RESOLVED)
    if kinds:
        queryset = queryset.filter(kind__in=kinds)
    recipient_ids = list(queryset.values_list('recipient_id', flat=True))
    queryset.update(status=WorkNotification.Status.RESOLVED, resolved_at=timezone.now())
    if recipient_ids:
        transaction.on_commit(lambda: _broadcast(recipient_ids))


def sync_expense(expense):
    entity_id = expense.pk
    if expense.needs_review:
        upsert_notifications(
            recipients=[expense.user], module=WorkNotification.Module.FINANCE,
            kind='EXPENSE_REVIEW', priority=WorkNotification.Priority.HIGH,
            title='Gasto pendiente de revisión',
            message=f'Revisa los datos importados del gasto {expense.expense_code}.',
            target_url=reverse('expense_edit', args=[expense.pk]),
            entity_type='Expense', entity_id=entity_id,
        )
    else:
        resolve_notifications('Expense', entity_id, 'EXPENSE_REVIEW')

    if expense.approval_status == 'SOLICITADO_FINANZAS':
        upsert_notifications(
            recipients=role_users('Administrador', 'Administrador Finanzas'),
            module=WorkNotification.Module.FINANCE, kind='EXPENSE_PAYMENT',
            priority=WorkNotification.Priority.HIGH,
            title='Pago solicitado',
            message=f'El gasto {expense.expense_code} espera decisión de Finanzas.',
            target_url=reverse('expense_list'), entity_type='Expense', entity_id=entity_id,
        )
    else:
        resolve_notifications('Expense', entity_id, 'EXPENSE_PAYMENT')


def sync_expense_report(report):
    if report.status == 'ENVIADO':
        recipients = role_users('Administrador', 'Administrador Finanzas')
        if report.project.manager_id:
            recipients = list(recipients) + [report.project.manager]
        upsert_notifications(
            recipients=recipients, module=WorkNotification.Module.FINANCE,
            kind='REPORT_APPROVAL', priority=WorkNotification.Priority.HIGH,
            title='Rendición pendiente de aprobación',
            message=f'La rendición {report.report_code} fue enviada para revisión.',
            target_url=reverse('expense_report_detail', args=[report.pk]),
            entity_type='ExpenseReport', entity_id=report.pk,
        )
    else:
        resolve_notifications('ExpenseReport', report.pk, 'REPORT_APPROVAL')


def sync_requisition(requisition):
    from procurement.models import RequisitionStatusEnum

    if requisition.status == RequisitionStatusEnum.SOLICITADA:
        recipients = [requisition.project.manager] if requisition.project.manager_id else role_users('Administrador')
        kind, title = 'REQUISITION_TECH', 'Requisición pendiente de aprobación técnica'
    elif requisition.status == RequisitionStatusEnum.APROBADA_TECNICA:
        recipients = role_users('Administrador', 'Administrador Finanzas')
        kind, title = 'REQUISITION_FINANCE', 'Requisición pendiente de aprobación financiera'
    elif requisition.status == RequisitionStatusEnum.APROBADA_FINANZAS:
        recipients = role_users('Administrador', 'Administrador Finanzas')
        kind, title = 'REQUISITION_PO', 'Requisición lista para emitir orden de compra'
    else:
        resolve_notifications(
            'PurchaseRequisition', requisition.pk,
            'REQUISITION_TECH', 'REQUISITION_FINANCE', 'REQUISITION_PO',
        )
        return
    resolve_notifications(
        'PurchaseRequisition', requisition.pk,
        *({'REQUISITION_TECH', 'REQUISITION_FINANCE', 'REQUISITION_PO'} - {kind}),
    )
    upsert_notifications(
        recipients=recipients, module=WorkNotification.Module.PROCUREMENT,
        kind=kind,
        priority=(WorkNotification.Priority.CRITICAL if requisition.priority == 'CRITICA' else WorkNotification.Priority.HIGH),
        title=title, message=f'La requisición {requisition.code} requiere una acción.',
        target_url=reverse('procurement:requisition_detail', args=[requisition.pk]),
        entity_type='PurchaseRequisition', entity_id=requisition.pk,
        due_at=timezone.make_aware(datetime.combine(requisition.required_date, time.min)),
    )


def sync_purchase_order(order):
    from procurement.models import PurchaseOrderStatusEnum

    if order.status in (PurchaseOrderStatusEnum.EMITIDA, PurchaseOrderStatusEnum.ENVIADA_PROVEEDOR, PurchaseOrderStatusEnum.RECEPCION_PARCIAL):
        upsert_notifications(
            recipients=[order.issuer], module=WorkNotification.Module.PROCUREMENT,
            kind='PURCHASE_RECEIPT', priority=WorkNotification.Priority.MEDIUM,
            title='Recepción de compra pendiente',
            message=f'La orden {order.code} aún requiere recepción conforme.',
            target_url=reverse('procurement:purchase_order_detail', args=[order.pk]),
            entity_type='PurchaseOrder', entity_id=order.pk,
            due_at=(timezone.make_aware(datetime.combine(order.expected_delivery_date, time.min)) if order.expected_delivery_date else None),
        )
    else:
        resolve_notifications('PurchaseOrder', order.pk, 'PURCHASE_RECEIPT')


def sync_salary_slip(slip):
    if slip.status == 'EMITIDA':
        recipients = [slip.employee.user] if slip.employee.user_id else role_users('Administrador', 'Administrador Finanzas')
        upsert_notifications(
            recipients=recipients, module=WorkNotification.Module.PAYROLL,
            kind='PAYSLIP_SIGNATURE', priority=WorkNotification.Priority.HIGH,
            title='Liquidación pendiente de firma',
            message=f'La liquidación {slip.period_display} requiere firma.',
            target_url=reverse('payroll:slip_detail', args=[slip.pk]),
            entity_type='SalarySlip', entity_id=slip.pk,
        )
    else:
        resolve_notifications('SalarySlip', slip.pk, 'PAYSLIP_SIGNATURE')


def sync_candidate(candidate):
    if candidate.status in ('POSTULANTE', 'EN_EVALUACION') and not candidate.evaluations.exists():
        upsert_notifications(
            recipients=role_users('Administrador'), module=WorkNotification.Module.TALENT,
            kind='CANDIDATE_EVALUATION', priority=WorkNotification.Priority.MEDIUM,
            title='Especialista pendiente de evaluación',
            message=f'{candidate.full_name} aún no registra evaluación 7D.',
            target_url=reverse('talent:candidate_detail', args=[candidate.pk]),
            entity_type='SpecialistCandidate', entity_id=candidate.pk,
        )
    else:
        resolve_notifications('SpecialistCandidate', candidate.pk, 'CANDIDATE_EVALUATION')
