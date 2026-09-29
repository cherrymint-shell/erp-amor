from decimal import Decimal

from django.db.models import F, Q, Sum

from expenses.models import ApprovalStatusEnum, Expense
from procurement.models import PurchaseOrder, PurchaseOrderStatusEnum


def get_project_budget_summaries(projects):
    projects = list(projects)
    project_ids = [project.pk for project in projects]
    paid_by_project = dict(
        Expense.objects.filter(
            project_id__in=project_ids,
            approval_status=ApprovalStatusEnum.LIBERADO_PAGADO,
            is_archived=False,
        ).values('project_id').annotate(total=Sum('amount_clp')).values_list('project_id', 'total')
    )
    orders = PurchaseOrder.objects.filter(project_id__in=project_ids).exclude(
        status=PurchaseOrderStatusEnum.CANCELADA,
    ).annotate(
        paid_amount=Sum(
            'expenses__amount_clp',
            filter=Q(
                expenses__approval_status=ApprovalStatusEnum.LIBERADO_PAGADO,
                expenses__project_id=F('project_id'),
                expenses__is_archived=False,
            ),
        ),
    ).values('project_id', 'net_amount_clp', 'paid_amount')

    committed_by_project = {project_id: Decimal('0.00') for project_id in project_ids}
    for order in orders:
        paid_amount = order['paid_amount'] or Decimal('0.00')
        remaining = max(Decimal('0.00'), order['net_amount_clp'] - paid_amount)
        committed_by_project[order['project_id']] += remaining

    summaries = {}
    for project in projects:
        budget = project.assigned_budget_clp or Decimal('0.00')
        paid = paid_by_project.get(project.pk) or Decimal('0.00')
        committed = committed_by_project.get(project.pk, Decimal('0.00'))
        exposure = paid + committed
        percentage = (exposure * Decimal('100') / budget).quantize(Decimal('0.1')) if budget > 0 else None
        if budget > 0 and exposure >= budget:
            alert_level = 'exceeded'
        elif budget > 0 and exposure >= budget * Decimal('0.8'):
            alert_level = 'warning'
        else:
            alert_level = 'ok'
        summaries[project.pk] = {
            'budget_clp': budget,
            'paid_clp': paid,
            'committed_clp': committed,
            'exposure_clp': exposure,
            'remaining_clp': budget - exposure,
            'percentage': percentage,
            'alert_level': alert_level,
            'net_balance_clp': (project.total_income_clp or Decimal('0.00')) - paid,
        }
    return summaries


def get_project_budget_summary(project):
    return get_project_budget_summaries([project])[project.pk]
