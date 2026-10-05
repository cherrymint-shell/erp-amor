from datetime import date
from decimal import Decimal
from io import BytesIO

import pandas as pd
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from expenses.models import Category, Expense, ExpenseReport, Project, Vendor
from expenses.services.excel_service import import_expenses_from_excel


class ExpenseImportRenditionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('import_admin', password='test-only')
        self.project = Project.objects.create(code='IMP-P1', name='Importación Uno', manager=self.user)
        self.other_project = Project.objects.create(code='IMP-P2', name='Importación Dos', manager=self.user)
        self.vendor = Vendor.objects.create(rut='76.543.210-3', name='Proveedor')

    def workbook(self, rows):
        output = BytesIO()
        pd.DataFrame(rows).to_excel(output, index=False)
        output.seek(0)
        return output

    def row(self, **overrides):
        data = {
            'Fecha': '2026-09-01',
            'Centro de Costos/Proyecto': self.project.code,
            'Monto Neto (CLP)': '10.000',
            'Tipo de Impuesto': 'EXENTO',
            'Proveedor RUT': self.vendor.rut,
            '¿Rendición de Gastos?': 'Sí',
            'Categoría': 'Traslados especiales',
            'Código de Rendición': 'VIAJE-NORTE-01',
        }
        data.update(overrides)
        return data

    def test_import_creates_one_draft_report_and_pending_category(self):
        rows = [self.row(), self.row(Fecha='2026-09-02', **{'Monto Neto (CLP)': '20.000'})]
        workbook = self.workbook(rows)
        payload = workbook.getvalue()

        count, errors = import_expenses_from_excel(BytesIO(payload), self.user)

        self.assertEqual((count, errors), (2, []))
        report = ExpenseReport.objects.get()
        self.assertEqual(report.status, 'BORRADOR')
        self.assertEqual(report.user, self.user)
        self.assertEqual((report.start_date, report.end_date), (date(2026, 9, 1), date(2026, 9, 2)))
        category = Category.objects.get(name='Traslados especiales')
        self.assertFalse(category.is_active)
        self.assertTrue(category.needs_review)
        self.assertEqual(report.expenses.filter(category=category, needs_review=True).count(), 2)

        repeated_count, repeated_errors = import_expenses_from_excel(BytesIO(payload), self.user)
        self.assertEqual(repeated_count, 0)
        self.assertEqual(len(repeated_errors), 2)
        self.assertEqual(ExpenseReport.objects.count(), 1)

    def test_same_group_code_in_different_projects_creates_two_reports(self):
        rows = [self.row(), self.row(**{'Centro de Costos/Proyecto': self.other_project.code, 'Fecha': '2026-09-03'})]
        count, errors = import_expenses_from_excel(self.workbook(rows), self.user)
        self.assertEqual((count, errors), (2, []))
        self.assertEqual(ExpenseReport.objects.count(), 2)

    def test_reimbursement_without_category_is_blocked_atomically(self):
        count, errors = import_expenses_from_excel(self.workbook([self.row(Categoría='')]), self.user)
        self.assertEqual(count, 0)
        self.assertTrue(any('Categoría es obligatoria' in error for error in errors))
        self.assertFalse(ExpenseReport.objects.exists())
        self.assertFalse(Expense.objects.exists())

    def test_money_parser_accepts_local_and_international_formats(self):
        active = Category.objects.create(code='MOV', name='Movilización')
        rows = [
            self.row(Fecha='2026-09-10', Categoría=active.code, **{'Monto Neto (CLP)': '1250000'}),
            self.row(Fecha='2026-09-11', Categoría=active.code, **{'Monto Neto (CLP)': '1.250.000'}),
            self.row(Fecha='2026-09-12', Categoría=active.code, **{'Monto Neto (CLP)': '1.250.000,50'}),
            self.row(Fecha='2026-09-13', Categoría=active.code, **{'Monto Neto (CLP)': '1,250,000.50'}),
        ]
        count, errors = import_expenses_from_excel(self.workbook(rows), self.user)
        self.assertEqual((count, errors), (4, []))
        self.assertEqual(
            list(Expense.objects.order_by('date').values_list('amount_clp', flat=True)),
            [Decimal('1250000.00'), Decimal('1250000.00'), Decimal('1250000.50'), Decimal('1250000.50')],
        )

    def test_money_overflow_reports_field_and_limit(self):
        active = Category.objects.create(code='ALOJ', name='Alojamiento')
        count, errors = import_expenses_from_excel(
            self.workbook([self.row(Categoría=active.code, **{'Monto Neto (CLP)': '10.000.000.000.000,00'})]),
            self.user,
        )
        self.assertEqual(count, 0)
        self.assertTrue(any('Monto Neto (CLP)' in error and 'máximo permitido' in error for error in errors))

    def test_pending_category_blocks_submission_until_reviewed(self):
        import_expenses_from_excel(self.workbook([self.row()]), self.user)
        report = ExpenseReport.objects.get()
        category = Category.objects.get(name='Traslados especiales')
        self.client.force_login(self.user)
        url = reverse('expense_report_action', args=[report.pk, 'submit'])

        self.client.post(url)
        report.refresh_from_db()
        self.assertEqual(report.status, 'BORRADOR')

        category.is_active = True
        category.needs_review = False
        category.save(update_fields=['is_active', 'needs_review'])
        self.client.post(url)
        report.refresh_from_db()
        self.assertEqual(report.status, 'ENVIADO')

    def test_admin_restore_approves_pending_category(self):
        import_expenses_from_excel(self.workbook([self.row()]), self.user)
        category = Category.objects.get(name='Traslados especiales')
        self.client.force_login(self.user)
        response = self.client.post(reverse('category_restore', args=[category.pk]))
        self.assertEqual(response.status_code, 302)
        category.refresh_from_db()
        self.assertTrue(category.is_active)
        self.assertFalse(category.needs_review)
