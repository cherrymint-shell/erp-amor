from django.db.models import Sum
from django.urls import reverse


def purchase_trace(purchase_order):
    requisition = purchase_order.requisition
    receipt = purchase_order.receipts.order_by('-receipt_date', '-pk').first()
    match = getattr(purchase_order, 'three_way_match', None)
    expense = purchase_order.expenses.order_by('-date', '-pk').first()
    return [
        {'label': 'Requisición', 'value': requisition.code if requisition else 'Sin requisición',
         'done': bool(requisition), 'url': reverse('procurement:requisition_detail', args=[requisition.pk]) if requisition else ''},
        {'label': 'Aprobación', 'value': 'Aprobada' if requisition and requisition.approved_at else 'Pendiente',
         'done': bool(requisition and requisition.approved_at), 'url': ''},
        {'label': 'Orden', 'value': purchase_order.code, 'done': True,
         'url': reverse('procurement:purchase_order_detail', args=[purchase_order.pk])},
        {'label': 'Recepción', 'value': receipt.code if receipt else 'Pendiente', 'done': bool(receipt), 'url': ''},
        {'label': 'Conciliación', 'value': match.get_match_status_display() if match else 'Pendiente',
         'done': bool(match), 'url': ''},
        {'label': 'Gasto', 'value': expense.expense_code if expense else 'Pendiente', 'done': bool(expense),
         'url': reverse('expense_edit', args=[expense.pk]) if expense else ''},
    ]


def purchase_quantity_summary(purchase_order):
    ordered = purchase_order.items.aggregate(total=Sum('quantity'))['total'] or 0
    requested = 0
    if purchase_order.requisition_id:
        requested = purchase_order.requisition.items.aggregate(total=Sum('quantity'))['total'] or 0
    return {
        'requested': requested,
        'ordered': ordered,
        'receipt_count': purchase_order.receipts.count(),
        'net_ordered': purchase_order.net_amount_clp,
        'net_invoiced': getattr(getattr(purchase_order, 'three_way_match', None), 'dte_net_amount', 0),
    }
