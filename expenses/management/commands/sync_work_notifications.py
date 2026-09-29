from django.core.management.base import BaseCommand
from django.db import transaction

from expenses.models import Expense, ExpenseReport
from expenses.services.notifications import (
    sync_candidate,
    sync_expense,
    sync_expense_report,
    sync_purchase_order,
    sync_requisition,
    sync_salary_slip,
)
from payroll.models import SalarySlip
from procurement.models import PurchaseOrder, PurchaseRequisition
from talent.models import SpecialistCandidate


class Command(BaseCommand):
    help = 'Crea o resuelve de forma idempotente la bandeja interna de pendientes.'

    @transaction.atomic
    def handle(self, *args, **options):
        counters = {}
        collections = (
            ('gastos', Expense.objects.filter(is_archived=False).select_related('user', 'project')),
            ('rendiciones', ExpenseReport.objects.select_related('user', 'project__manager')),
            ('requisiciones', PurchaseRequisition.objects.select_related('project__manager')),
            ('ordenes', PurchaseOrder.objects.select_related('issuer')),
            ('liquidaciones', SalarySlip.objects.select_related('employee__user')),
            ('especialistas', SpecialistCandidate.objects.all()),
        )
        handlers = (
            sync_expense, sync_expense_report, sync_requisition,
            sync_purchase_order, sync_salary_slip, sync_candidate,
        )
        for (label, queryset), handler in zip(collections, handlers):
            count = 0
            for instance in queryset.iterator():
                handler(instance)
                count += 1
            counters[label] = count
        summary = ', '.join(f'{label}: {count}' for label, count in counters.items())
        self.stdout.write(self.style.SUCCESS(f'Bandeja sincronizada ({summary}).'))
