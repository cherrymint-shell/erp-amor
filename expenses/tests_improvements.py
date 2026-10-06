from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from django.test import TestCase, TransactionTestCase, SimpleTestCase, Client, override_settings
from django.contrib.auth.models import User, Group, AnonymousUser
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction, connection, close_old_connections
from django.urls import reverse
from django.utils import timezone
from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from expenses.models import AuditLog, Category, Expense, ExpenseExportJob, ExpenseImportJob, Project, ProjectAlias, Vendor, ExpenseReport, WorkNotification, ApprovalStatusEnum as S
from expenses.services.workflow import transition_expense
from expenses.services.sii import SIIService
from expenses.services.excel_service import import_expenses_from_excel, preview_expenses_from_excel
from expenses.consumers import ExpenseConsumer

class ImprovementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('qa_admin', password='test-only')
        self.user = User.objects.create_user('qa_reader', password='test-only')
        self.finance = User.objects.create_user('qa_finance', password='test-only')
        self.finance.groups.add(Group.objects.create(name='ZZ unrelated'), Group.objects.create(name='Administrador Finanzas'))
        self.project = Project.objects.create(code='QA-P', name='Prueba', manager=self.user)
        self.vendor = Vendor.objects.create(rut='76.543.210-3', name='Prueba')
        self.expense = Expense.objects.create(project=self.project, vendor=self.vendor, user=self.user, date=date.today(), amount_clp=100, tax_amount_clp=19, total_amount_clp=119, description='Prueba')
        self.client.force_login(self.admin)

    def test_idi_center_is_seeded_with_excel_alias(self):
        project = Project.objects.get(code='IDI-001')
        self.assertEqual(project.name, 'Centro de Costos I+D+i')
        self.assertTrue(project.aliases.filter(value='Área I+D+i').exists())

    def test_payment_is_post_only_and_idempotent(self):
        url = reverse('approve_expense', args=[self.expense.pk, 'pagar'])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.approval_status, S.EN_REVISION)
        self.client.post(reverse('approve_expense', args=[self.expense.pk, 'solicitar']))
        self.client.post(url); self.client.post(url)
        self.project.refresh_from_db()
        self.assertEqual(self.project.actual_cost_clp, 100)

    def test_work_inbox_is_private_and_actions_are_post_only(self):
        own = WorkNotification.objects.create(
            recipient=self.user, module='FINANCE', kind='QA', priority='HIGH',
            title='Pendiente propio', message='Revisar', target_url='/',
            entity_type='QA', entity_id='1', dedupe_key='qa-own',
        )
        WorkNotification.objects.create(
            recipient=self.finance, module='FINANCE', kind='QA', priority='LOW',
            title='Pendiente ajeno', message='Privado', target_url='/',
            entity_type='QA', entity_id='2', dedupe_key='qa-other',
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse('work_inbox'))
        self.assertContains(response, 'Pendiente propio')
        self.assertNotContains(response, 'Pendiente ajeno')
        read_url = reverse('work_notification_read', args=[own.pk])
        self.assertEqual(self.client.get(read_url).status_code, 405)
        self.assertEqual(self.client.post(read_url, {'next': reverse('work_inbox')}).status_code, 302)
        own.refresh_from_db()
        self.assertEqual(own.status, WorkNotification.Status.READ)

    def test_bulk_pending_action_is_scoped_and_idempotent(self):
        own = WorkNotification.objects.create(
            recipient=self.user, module='FINANCE', kind='QA', priority='HIGH',
            title='Pendiente propio', message='Revisar', target_url='/',
            entity_type='QA', entity_id='bulk-1', dedupe_key='qa-bulk-own',
        )
        other = WorkNotification.objects.create(
            recipient=self.finance, module='FINANCE', kind='QA', priority='LOW',
            title='Pendiente ajeno', message='Privado', target_url='/',
            entity_type='QA', entity_id='bulk-2', dedupe_key='qa-bulk-other',
        )
        self.client.force_login(self.user)
        payload = {'action': 'resolve', 'notification_ids': [own.pk, other.pk]}
        self.client.post(reverse('work_notifications_bulk'), payload)
        self.client.post(reverse('work_notifications_bulk'), payload)
        own.refresh_from_db(); other.refresh_from_db()
        self.assertEqual(own.status, WorkNotification.Status.RESOLVED)
        self.assertEqual(other.status, WorkNotification.Status.UNREAD)

    def test_expense_delete_archives_without_losing_history(self):
        self.client.force_login(self.admin)
        url = reverse('expense_delete', args=[self.expense.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.expense.refresh_from_db()
        self.assertTrue(self.expense.is_archived)
        self.assertEqual(self.expense.archived_by, self.admin)
        self.assertTrue(Expense.history.filter(id=self.expense.pk).exists())
        self.assertNotContains(self.client.get(reverse('expense_list')), self.expense.description)

    def test_expense_transition_audit_records_actor_and_state_change(self):
        self.expense.approval_status = S.SOLICITADO_FINANZAS
        self.expense.save(update_fields=['approval_status'])

        transition_expense(self.expense, self.finance, 'pagar')

        event = AuditLog.objects.get(entity_name='Expense', entity_id=self.expense.expense_code)
        self.assertEqual(event.user, self.finance)
        self.assertEqual(event.field_changed, 'status')
        self.assertEqual(event.old_value, S.SOLICITADO_FINANZAS)
        self.assertEqual(event.new_value, S.LIBERADO_PAGADO)

    def test_expense_rejection_requires_and_audits_reason(self):
        self.expense.approval_status = S.SOLICITADO_FINANZAS
        self.expense.save(update_fields=['approval_status'])
        url = reverse('approve_expense', args=[self.expense.pk, 'rechazar'])

        self.client.post(url)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.approval_status, S.SOLICITADO_FINANZAS)

        self.client.post(url, {'reason': 'Documento no corresponde'})
        self.expense.refresh_from_db()
        event = AuditLog.objects.get(entity_name='Expense', entity_id=self.expense.expense_code)
        self.assertEqual(self.expense.rejection_reason, 'Documento no corresponde')
        self.assertEqual(event.description, 'Documento no corresponde')
        self.assertEqual(event.old_value, S.SOLICITADO_FINANZAS)
        self.assertEqual(event.new_value, S.OBSERVADO_RECHAZADO)

    def test_unauthorized_reject_and_csrf(self):
        self.client.force_login(self.user)
        url = reverse('approve_expense', args=[self.expense.pk, 'rechazar'])
        self.assertEqual(self.client.post(url).status_code, 403)
        strict = Client(enforce_csrf_checks=True); strict.force_login(self.admin)
        self.assertEqual(strict.post(url).status_code, 403)
        self.expense.refresh_from_db(); self.assertEqual(self.expense.approval_status, S.EN_REVISION)

    def test_project_api_session_and_manager_scope(self):
        parent = Project.objects.create(code='QA-ROOT', name='Root')
        mid = Project.objects.create(code='QA-MID', name='Mid', parent=parent)
        self.project.parent=mid; self.project.save()
        hidden = Project.objects.create(code='QA-OTHER', name='Other', parent=mid)
        self.client.logout()
        self.assertEqual(self.client.get('/api/v1/projects/').status_code, 401)
        self.user.groups.add(Group.objects.create(name='Director de Proyecto'))
        self.client.force_login(self.user)
        ids = [p['id'] for p in self.client.get('/api/v1/projects/').json()]
        self.assertIn(self.project.pk, ids); self.assertNotIn(hidden.pk, ids)
        self.assertEqual(self.client.get(reverse('project_detail', args=[hidden.pk])).status_code, 404)

    def test_all_roles_and_payroll_access(self):
        self.client.force_login(self.finance)
        self.assertContains(self.client.get('/gastos/'), 'Cuentas por pagar')
        self.assertEqual(self.client.get('/remuneraciones/').status_code, 200)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/remuneraciones/').status_code, 302)

    def test_readiness_reports_database_and_redis_without_details(self):
        with patch('expenses.views.redis.Redis.from_url') as redis_client:
            redis_client.return_value.ping.return_value = True
            response = self.client.get(reverse('health_readiness'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'status': 'ready',
            'checks': {'database': True, 'redis': True},
        })

        with patch('expenses.views.connections', {}), patch('expenses.views.redis.Redis.from_url') as redis_client:
            redis_client.return_value.ping.return_value = True
            unavailable = self.client.get(reverse('health_readiness'))
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(unavailable.json()['checks'], {'database': False, 'redis': True})
        self.assertNotIn('REDIS_URL', unavailable.content.decode())

    def test_unknown_taxpayer_not_fabricated(self):
        self.vendor.rut = '11.111.111-1'; self.vendor.save()
        info = SIIService.get_taxpayer_info('76543210-3')
        self.assertTrue(info['valid']); self.assertFalse(info['found'])
        self.assertEqual(info['source'], 'NOT_FOUND'); self.assertEqual(info['name'], '')

    def test_report_permissions_states_and_cost_once(self):
        report = ExpenseReport.objects.create(report_code='QA-R', title='Viaje', user=self.user, project=self.project, start_date=date.today(), end_date=date.today(), purpose='Prueba')
        category = Category.objects.create(code='QA-REND', name='Categoría rendición')
        self.expense.report=report; self.expense.category=category; self.expense.is_reimbursement=True; self.expense.responsible_person=self.user; self.expense.save()
        self.client.force_login(self.user)
        url=lambda a: reverse('expense_report_action',args=[report.pk,a])
        self.assertEqual(self.client.post(url('approve')).status_code,403)
        self.client.post(url('submit'))
        self.client.force_login(self.finance)
        self.client.post(url('approve')); self.client.post(url('reimburse')); self.client.post(url('reimburse'))
        report.refresh_from_db();self.project.refresh_from_db()
        self.assertEqual(report.status,'REEMBOLSADO');self.assertEqual(self.project.actual_cost_clp,100)
        self.assertTrue(AuditLog.objects.filter(
            entity_name='ExpenseReport', entity_id=report.report_code,
            old_value='ENVIADO', new_value='APROBADO', user=self.finance,
        ).exists())
        self.assertTrue(AuditLog.objects.filter(
            entity_name='ExpenseReport', entity_id=report.report_code,
            old_value='APROBADO', new_value='REEMBOLSADO', user=self.finance,
        ).exists())

    def workbook(self, rows):
        import pandas as pd
        file=BytesIO();pd.DataFrame(rows).to_excel(file,index=False);file.seek(0);return file

    def test_import_validates_every_row_and_uses_file_row_idempotency(self):
        row={'Fecha':'2026-01-01','Centro de Costos/Proyecto':self.project.code,'Monto Neto (CLP)':200,'Proveedor RUT':self.vendor.rut,'Tipo de Impuesto':'EXENTO'}
        invalid=dict(row,Fecha='')
        with patch('expenses.signals.notify_expenses') as notify:
            count,errors=import_expenses_from_excel(self.workbook([row,invalid]),self.admin)
            self.assertEqual(count,0);self.assertIn('Fila 3',errors[0]);notify.assert_not_called()
        self.assertEqual(Expense.objects.count(),1)
        workbook = self.workbook([row, row])
        workbook_bytes = workbook.getvalue()

        count, errors = import_expenses_from_excel(BytesIO(workbook_bytes), self.admin)

        self.assertEqual((count, errors), (2, []))
        imported = Expense.objects.filter(date=date(2026, 1, 1)).order_by('import_source_row')
        self.assertEqual(list(imported.values_list('import_source_row', flat=True)), [2, 3])
        self.assertTrue(all(expense.needs_review for expense in imported))

        count, errors = import_expenses_from_excel(BytesIO(workbook_bytes), self.admin)
        self.assertEqual(count, 0)
        self.assertEqual(len(errors), 2)
        self.assertTrue(all('misma fila' in error or 'Esta fila' in error for error in errors))

    def test_import_rejects_repeated_document_number_for_same_vendor(self):
        base = {
            'Centro de Costos/Proyecto': self.project.code,
            'Monto Neto (CLP)': 200,
            'Proveedor RUT': self.vendor.rut,
            'Tipo de Impuesto': 'EXENTO',
            'N° Documento': 'FACT-100',
        }
        rows = [dict(base, Fecha='2026-01-03'), dict(base, Fecha='2026-01-04')]

        count, errors = import_expenses_from_excel(self.workbook(rows), self.admin)

        self.assertEqual(count, 0)
        self.assertTrue(any("ya aparece en la fila 2" in error for error in errors))

    def test_import_resolves_project_alias(self):
        ProjectAlias.objects.create(project=self.project, value='Área QA Importación')
        row={'Fecha':'2026-01-02','Centro de Costos/Proyecto':'área qa importación','Monto Neto (CLP)':200,'Proveedor RUT':self.vendor.rut,'Tipo de Impuesto':'EXENTO'}

        count, errors = import_expenses_from_excel(self.workbook([row]), self.admin)

        self.assertEqual((count, errors), (1, []))
        self.assertTrue(Expense.objects.filter(project=self.project, date=date(2026, 1, 2)).exists())

    def test_import_auto_creates_one_reviewable_vendor_for_normalized_rut(self):
        rows = [
            {
                'Fecha': '2026-02-10', 'Centro de Costos/Proyecto': self.project.code,
                'Monto Neto (CLP)': 1200, 'Proveedor Nombre': 'Servicios Ejemplo SpA',
                'Proveedor RUT': '76.172.387-1', 'Tipo de Impuesto': 'EXENTO',
            },
            {
                'Fecha': '2026-02-11', 'Centro de Costos/Proyecto': self.project.code,
                'Monto Neto (CLP)': 1300, 'Proveedor Nombre': 'Servicios Ejemplo SpA',
                'Proveedor RUT': '761723871', 'Tipo de Impuesto': 'EXENTO',
            },
        ]
        workbook = self.workbook(rows)
        preview = preview_expenses_from_excel(workbook, self.admin)
        self.assertEqual(preview['valid_rows'], 2)
        self.assertFalse(Vendor.objects.filter(rut='76.172.387-1').exists())

        count, errors = import_expenses_from_excel(self.workbook(rows), self.admin)

        self.assertEqual((count, errors), (2, []))
        vendor = Vendor.objects.get(rut='76.172.387-1')
        self.assertEqual(vendor.name, 'Servicios Ejemplo SpA')
        self.assertEqual(vendor.provider_type, 'AMBOS')
        self.assertTrue(vendor.needs_review)
        self.assertEqual(Expense.objects.filter(vendor=vendor).count(), 2)

    def test_failed_import_does_not_persist_auto_created_vendor(self):
        rows = [
            {
                'Fecha': '2026-02-12', 'Centro de Costos/Proyecto': self.project.code,
                'Monto Neto (CLP)': 1200, 'Proveedor Nombre': 'Proveedor Pendiente',
                'Proveedor RUT': '77.722.758-0', 'Tipo de Impuesto': 'EXENTO',
            },
            {
                'Fecha': 'fecha inválida', 'Centro de Costos/Proyecto': self.project.code,
                'Monto Neto (CLP)': 1000, 'Proveedor Nombre': 'Otro',
                'Proveedor RUT': '76.149.375-2', 'Tipo de Impuesto': 'EXENTO',
            },
        ]

        count, errors = import_expenses_from_excel(self.workbook(rows), self.admin)

        self.assertEqual(count, 0)
        self.assertTrue(errors)
        self.assertFalse(Vendor.objects.filter(rut__in=['77.722.758-0', '76.149.375-2']).exists())
        self.assertFalse(Expense.objects.filter(date=date(2026, 2, 12)).exists())

    def test_import_assigns_importer_as_responsible(self):
        row = {
            'Fecha': '2026-02-13',
            'Centro de Costos/Proyecto': self.project.code,
            'Monto Neto (CLP)': 200,
            'Monto Impuesto (CLP)': 38,
            'Proveedor RUT': self.vendor.rut,
            'Tipo de Impuesto': 'IVA 19%',
            'Responsable': 'persona.no.registrada@example.test',
        }

        count, errors = import_expenses_from_excel(self.workbook([row]), self.admin)

        self.assertEqual((count, errors), (1, []))
        expense = Expense.objects.get(date=date(2026, 2, 13))
        self.assertEqual(expense.user, self.admin)
        self.assertEqual(expense.responsible_person, self.admin)
        self.assertEqual(expense.responsible_name, 'persona.no.registrada@example.test')
        self.assertEqual(expense.tax_type, 'IVA_19')
        self.assertFalse(expense.needs_review)

    def test_import_retains_missing_vendor_and_unknown_tax_for_review(self):
        row = {
            'Fecha': '2026-02-14',
            'Centro de Costos/Proyecto': self.project.code,
            'Monto Neto (CLP)': 500,
            'Proveedor Nombre': 'Compra sin RUT',
            'Tipo de Impuesto': 'Impuesto especial planilla anterior',
            'Responsable': 'otro.usuario@example.test',
        }

        count, errors = import_expenses_from_excel(self.workbook([row]), self.admin)

        self.assertEqual((count, errors), (1, []))
        expense = Expense.objects.get(date=date(2026, 2, 14))
        self.assertIsNone(expense.vendor)
        self.assertEqual(expense.vendor_name, 'Compra sin RUT')
        self.assertEqual(expense.tax_type, 'EXENTO')
        self.assertEqual(expense.tax_type_source, 'Impuesto especial planilla anterior')
        self.assertEqual(expense.responsible_person, self.admin)
        self.assertTrue(expense.needs_review)
        self.assertIn('Proveedor pendiente', expense.review_notes)
        self.assertIn('Tipo de impuesto original', expense.review_notes)

    def test_import_rejects_rut_with_invalid_check_digit(self):
        row = {
            'Fecha': '2026-02-15',
            'Centro de Costos/Proyecto': self.project.code,
            'Monto Neto (CLP)': 500,
            'Proveedor Nombre': 'Proveedor Inválido',
            'Proveedor RUT': '99.999.999-8',
            'Tipo de Impuesto': 'EXENTO',
        }

        count, errors = import_expenses_from_excel(self.workbook([row]), self.admin)

        self.assertEqual(count, 0)
        self.assertTrue(any('RUT de proveedor inválido' in error for error in errors))
        self.assertFalse(Vendor.objects.filter(rut='99.999.999-8').exists())

    def test_project_alias_rejects_collisions_with_catalog_names_and_aliases(self):
        ProjectAlias.objects.create(project=self.project, value='Área QA Única')
        with self.assertRaises(ValidationError):
            ProjectAlias(project=self.project, value=self.project.code.lower()).full_clean()
        other_project = Project.objects.create(code='QA-OTHER', name='Otro Proyecto')
        with self.assertRaises(ValidationError):
            ProjectAlias(project=other_project, value='área qa única').full_clean()
        with self.assertRaises(ValidationError):
            ProjectAlias(project=other_project, value=self.project.name.lower()).full_clean()

    def test_excel_import_binds_purchase_order_only_for_matching_project_and_vendor(self):
        from procurement.models import PurchaseOrder
        order = PurchaseOrder.objects.create(
            code='IMPORT-OC', project=self.project, vendor=self.vendor, issuer=self.admin, issue_date=date.today(),
        )
        row={
            'Fecha':'2026-02-01', 'Centro de Costos/Proyecto':self.project.code,
            'Monto Neto (CLP)':200, 'Proveedor RUT':self.vendor.rut,
            'Tipo de Impuesto':'EXENTO', 'Orden de Compra':order.code,
        }

        count, errors = import_expenses_from_excel(self.workbook([row]), self.admin)

        self.assertEqual((count, errors), (1, []))
        self.assertEqual(Expense.objects.get(date=date(2026, 2, 1)).purchase_order, order)

    def test_project_budget_exposure_uses_paid_net_and_remaining_purchase_orders(self):
        from procurement.models import PurchaseOrder
        from expenses.services.project_budget import get_project_budget_summary

        self.project.assigned_budget_clp = Decimal('1000.00')
        self.project.save(update_fields=['assigned_budget_clp'])
        order = PurchaseOrder.objects.create(
            code='BUDGET-OPEN', project=self.project, vendor=self.vendor, issuer=self.admin,
            issue_date=date.today(), net_amount_clp=500, total_amount_clp=595,
        )
        PurchaseOrder.objects.create(
            code='BUDGET-CANCELLED', project=self.project, vendor=self.vendor, issuer=self.admin,
            issue_date=date.today(), net_amount_clp=1000, total_amount_clp=1190, status='CANCELADA',
        )
        self.expense.approval_status = S.LIBERADO_PAGADO
        self.expense.purchase_order = order
        self.expense.save(update_fields=['approval_status', 'purchase_order'])
        Expense.objects.create(
            project=self.project, vendor=self.vendor, user=self.admin, date=date.today(),
            amount_clp=300, total_amount_clp=357, approval_status=S.LIBERADO_PAGADO,
        )

        summary = get_project_budget_summary(self.project)

        self.assertEqual(summary['paid_clp'], Decimal('400.00'))
        self.assertEqual(summary['committed_clp'], Decimal('400.00'))
        self.assertEqual(summary['exposure_clp'], Decimal('800.00'))
        self.assertEqual(summary['remaining_clp'], Decimal('200.00'))
        self.assertEqual(summary['alert_level'], 'warning')

        Expense.objects.create(
            project=self.project, vendor=self.vendor, user=self.admin, date=date.today(),
            amount_clp=250, total_amount_clp=297.5, approval_status=S.LIBERADO_PAGADO,
        )
        self.assertEqual(get_project_budget_summary(self.project)['alert_level'], 'exceeded')

    def test_project_purchase_order_options_filter_project_vendor_and_cancelled(self):
        from procurement.models import PurchaseOrder
        portfolio = Project.objects.create(code='OC-ROOT', name='OC Root')
        program = Project.objects.create(code='OC-PROG', name='OC Program', parent=portfolio)
        project = Project.objects.create(code='OC-PROJ', name='OC Project', parent=program)
        other_vendor = Vendor.objects.create(rut='11.111.111-1', name='Otro')
        matching = PurchaseOrder.objects.create(
            code='OC-MATCH', project=project, vendor=self.vendor, issuer=self.admin, issue_date=date.today(),
        )
        PurchaseOrder.objects.create(
            code='OC-OTHER-VENDOR', project=project, vendor=other_vendor, issuer=self.admin, issue_date=date.today(),
        )
        PurchaseOrder.objects.create(
            code='OC-CANCELLED', project=project, vendor=self.vendor, issuer=self.admin,
            issue_date=date.today(), status='CANCELADA',
        )

        response = self.client.get(reverse('project_purchase_orders', args=[project.pk]), {'vendor': self.vendor.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['orders'], [{'id': matching.pk, 'code': 'OC-MATCH'}])
        project_manager_group, _ = Group.objects.get_or_create(name='Director de Proyecto')
        self.user.groups.add(project_manager_group)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('project_purchase_orders', args=[project.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('project_purchase_orders', args=[project.pk])).status_code, 302)

    def test_preview_marks_similar_existing_expense_for_review_without_writes(self):
        existing = {
            'Fecha': date.today().isoformat(),
            'Centro de Costos/Proyecto': self.project.code,
            'Monto Neto (CLP)': 100,
            'Proveedor RUT': self.vendor.rut,
            'Tipo de Impuesto': 'EXENTO',
        }
        invalid = dict(existing, Fecha='')
        expense_count = Expense.objects.count()

        result = preview_expenses_from_excel(self.workbook([existing, invalid]), self.admin)

        self.assertEqual(result['row_count'], 2)
        self.assertEqual(result['valid_rows'], 1)
        self.assertEqual(result['review_rows'], 1)
        self.assertEqual([error['row'] for error in result['errors']], [3])
        self.assertEqual(Expense.objects.count(), expense_count)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_import_preview_requires_confirmation_and_is_idempotent(self):
        row={'Fecha':'2026-01-03','Centro de Costos/Proyecto':self.project.code,'Monto Neto (CLP)':250,'Proveedor RUT':self.vendor.rut,'Tipo de Impuesto':'EXENTO'}
        workbook = self.workbook([row])
        upload = SimpleUploadedFile('gastos.xlsx', workbook.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        initial_count = Expense.objects.count()

        response = self.client.post(reverse('import_expenses_excel'), {'excel_file': upload})

        job = ExpenseImportJob.objects.get(user=self.admin)
        self.assertRedirects(response, reverse('expense_import_preview', args=[job.pk]))
        self.assertEqual(job.status, ExpenseImportJob.Status.PREVIEWED)
        self.assertEqual(Expense.objects.count(), initial_count)
        self.assertContains(self.client.get(reverse('expense_import_preview', args=[job.pk])), 'Confirmar importación')

        from expenses.tasks import process_expense_import
        with patch('expenses.tasks.process_expense_import.delay') as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse('expense_import_confirm', args=[job.pk]))
            enqueue.assert_called_once_with(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, ExpenseImportJob.Status.QUEUED)
        self.assertEqual(Expense.objects.count(), initial_count)

        process_expense_import.run(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, ExpenseImportJob.Status.SUCCEEDED)
        self.assertEqual(job.imported_count, 1)
        self.assertEqual(Expense.objects.count(), initial_count + 1)
        self.client.post(reverse('expense_import_confirm', args=[job.pk]))
        self.assertEqual(Expense.objects.count(), initial_count + 1)

        job.status = ExpenseImportJob.Status.FAILED
        job.errors = [{'row': None, 'message': 'Fallo temporal.'}]
        job.completed_at = timezone.now()
        job.save(update_fields=['status', 'errors', 'completed_at'])
        with patch('expenses.tasks.process_expense_import.delay') as retry:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse('expense_import_confirm', args=[job.pk]))
        self.assertRedirects(response, reverse('expense_import_preview', args=[job.pk]))
        retry.assert_called_once_with(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, ExpenseImportJob.Status.QUEUED)
        self.assertEqual(job.errors, [])
        self.assertIsNone(job.completed_at)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_import_error_report_is_xlsx_and_private(self):
        row={'Fecha':'','Centro de Costos/Proyecto':self.project.code,'Monto Neto (CLP)':250,'Proveedor RUT':self.vendor.rut}
        workbook = self.workbook([row])
        upload = SimpleUploadedFile('errores.xlsx', workbook.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response = self.client.post(reverse('import_expenses_excel'), {'excel_file': upload})
        job = ExpenseImportJob.objects.get(user=self.admin)

        report = self.client.get(reverse('expense_import_error_report', args=[job.pk]))
        self.assertEqual(report.status_code, 200)
        self.assertIn('spreadsheetml.sheet', report['Content-Type'])
        from openpyxl import load_workbook
        from io import BytesIO as BinaryIO
        rows = list(load_workbook(BinaryIO(report.content)).active.values)
        self.assertEqual(rows[1][0], 2)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('expense_import_preview', args=[job.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('expense_import_error_report', args=[job.pk])).status_code, 403)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_large_excel_export_is_queued_and_download_is_private(self):
        from expenses.tasks import process_expense_export

        with patch('expenses.views.EXCEL_ASYNC_EXPORT_THRESHOLD', 0):
            with patch('expenses.tasks.process_expense_export.delay') as enqueue:
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.get(reverse('export_expenses_excel'))
                job = ExpenseExportJob.objects.get(user=self.admin)
                enqueue.assert_called_once_with(job.pk)

        self.assertRedirects(response, reverse('expense_export_job_status', args=[job.pk]))
        process_expense_export.run(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, ExpenseExportJob.Status.SUCCEEDED)
        download = self.client.get(reverse('expense_export_job_download', args=[job.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertIn('spreadsheetml.sheet', download['Content-Type'])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('expense_export_job_status', args=[job.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('expense_export_job_download', args=[job.pk])).status_code, 403)

    def test_pagination_preserves_filters_and_exports(self):
        Expense.objects.bulk_create([Expense(project=self.project,user=self.user,date=date.today(),amount_clp=i+1,description=f'Row {i}') for i in range(30)])
        result=self.client.get('/gastos/',{'project':self.project.pk})
        self.assertEqual(len(result.context['expenses']),25)
        self.assertContains(result,f'project={self.project.pk}&amp;page=2')
        csv=self.client.get('/gastos/exportar/csv/',{'project':self.project.pk})
        self.assertEqual(len(csv.content.decode().splitlines()),32)

    def test_no_broadcast_before_commit(self):
        with patch('expenses.signals.notify_expenses') as notify:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                self.expense.description='Changed';self.expense.save()
                notify.assert_not_called()
            self.assertEqual(len(callbacks),1);notify.assert_called_once()

    def test_every_list_and_form_renders(self):
        for path in ['/','/gastos/','/gastos/nuevo/','/proyectos/','/rendiciones/','/rendiciones/nueva/', '/compras/catalogo/', '/compras/requisiciones/nueva/','/compras/ordenes-compra/nueva/','/compras/recepcion/nueva/','/compras/3-way-match/','/compras/3-way-match/conciliar/','/remuneraciones/centralizacion/','/talento/especialistas/','/talento/evaluaciones/nueva/','/gestion/']:
            with self.subTest(path=path):
                response=self.client.get(path)
                self.assertEqual(response.status_code,200)
                self.assertNotContains(response,'Vista en construcción')

class PaymentConcurrencyTests(TransactionTestCase):
    def test_two_payments_update_cost_once(self):
        if connection.vendor != 'postgresql': self.skipTest('Row locking requires PostgreSQL')
        from concurrent.futures import ThreadPoolExecutor
        user=User.objects.create_superuser('concurrent',password='test')
        project=Project.objects.create(code='LOCK',name='Lock')
        expense=Expense.objects.create(user=user,project=project,date=date.today(),amount_clp=100,approval_status=S.SOLICITADO_FINANZAS)
        def pay():
            close_old_connections()
            try:
                with transaction.atomic():
                    e=Expense.objects.select_for_update().get(pk=expense.pk)
                    transition_expense(e,User.objects.get(pk=user.pk),'pagar')
                return 'paid'
            except ValidationError:return 'blocked'
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool: result=list(pool.map(lambda _:pay(),range(2)))
        self.assertCountEqual(result,['paid','blocked'])
        project.refresh_from_db();self.assertEqual(project.actual_cost_clp,100)

class CrossModuleTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_superuser('module_admin',password='test')
        self.client.force_login(self.user)
        self.project=Project.objects.create(code='MOD',name='Proyecto QA',manager=self.user)
        self.vendor=Vendor.objects.create(rut='76.543.210-3',name='Proveedor QA')

    def test_procurement_full_flow_and_repeated_conversion(self):
        from procurement.models import PurchaseRequisition, PurchaseOrder, GoodsReceipt, ThreeWayMatch
        payload={'project':self.project.pk,'purpose':'Material para laboratorio','priority':'MEDIA','required_date':'2026-09-30',
                 'item_desc[]':['Sensor'],'item_qty[]':['2'],'item_price[]':['100']}
        response=self.client.post('/compras/requisiciones/nueva/',payload)
        self.assertEqual(response.status_code,302)
        req=PurchaseRequisition.objects.get();self.assertEqual(req.total_estimated_clp,200)
        self.client.post(reverse('procurement:requisition_action',args=[req.pk,'approve_tech']))
        req.refresh_from_db()
        self.assertEqual(req.technical_approved_by, self.user)
        self.assertTrue(AuditLog.objects.filter(
            entity_name='PurchaseRequisition', entity_id=req.code,
            action='APPROVE_TECHNICAL', old_value='SOLICITADA',
            new_value='APROBADA_TECNICA', user=self.user,
        ).exists())
        self.client.post(reverse('procurement:requisition_action',args=[req.pk,'approve_finance']))
        req.refresh_from_db()
        self.assertEqual(req.approved_by, self.user)
        convert=reverse('procurement:requisition_action',args=[req.pk,'convert_po'])
        self.client.post(convert,{'vendor':self.vendor.pk});self.client.post(convert,{'vendor':self.vendor.pk})
        self.assertEqual(PurchaseOrder.objects.count(),1);po=PurchaseOrder.objects.get()
        response=self.client.post('/compras/recepcion/nueva/',{'purchase_order':po.pk,'dispatch_guide_number':'QA-1','receipt_date':'2026-09-30','technical_conformity':'on'})
        self.assertEqual(response.status_code,302)
        receipt=GoodsReceipt.objects.get()
        payload={'purchase_order':po.pk,'goods_receipt':receipt.pk,'dte_invoice_number':'QA-1','dte_invoice_rut':self.vendor.rut,'dte_invoice_date':'2026-09-30','dte_net_amount':200,'dte_tax_amount':38,'dte_total_amount':238}
        self.assertEqual(self.client.post('/compras/3-way-match/conciliar/',payload).status_code,302)
        self.assertEqual(ThreeWayMatch.objects.get().match_status,'MATCH_PERFECTO')
        self.assertTrue(AuditLog.objects.filter(
            entity_name='PurchaseOrder', entity_id=po.code, action='ISSUE_PURCHASE_ORDER', user=self.user,
        ).exists())
        self.assertTrue(AuditLog.objects.filter(
            entity_name='ThreeWayMatch', action='RECONCILE_INVOICE', user=self.user,
        ).exists())
        self.client.post('/compras/3-way-match/conciliar/',payload)
        self.assertEqual(ThreeWayMatch.objects.count(),1)
        for url in [reverse('procurement:requisition_detail',args=[req.pk]),reverse('procurement:purchase_order_detail',args=[po.pk])]:
            self.assertEqual(self.client.get(url).status_code,200)

    def test_procurement_invalid_lines_leave_no_header(self):
        from procurement.models import PurchaseRequisition
        payload={'project':self.project.pk,'purpose':'Material para laboratorio','priority':'MEDIA','required_date':'2026-09-30',
                 'item_desc[]':['Sensor'],'item_qty[]':['-2'],'item_price[]':['100']}
        response=self.client.post('/compras/requisiciones/nueva/',payload)
        self.assertEqual(response.status_code,200);self.assertFalse(PurchaseRequisition.objects.exists())
        self.assertContains(response,'Sensor')

    def test_match_checks_supplier_receipt_and_gross(self):
        from types import SimpleNamespace as Obj
        from procurement.services.matching import ThreeWayMatchingEngine as Engine
        po=Obj(pk=1,net_amount_clp=Decimal(100),total_amount_clp=Decimal(119),vendor=self.vendor)
        for receipt,rut,total in [(Obj(purchase_order_id=2,technical_conformity=True),self.vendor.rut,119),
                                  (Obj(purchase_order_id=1,technical_conformity=True),'11.111.111-1',119),
                                  (Obj(purchase_order_id=1,technical_conformity=True),self.vendor.rut,120)]:
            self.assertFalse(Engine.evaluate_match(po,receipt,Decimal(100),Decimal(total),rut)['is_match'])

    def test_signed_payroll_is_not_regenerated_or_resigned(self):
        from payroll.models import EmployeeProfile, SalarySlip
        emp=EmployeeProfile.objects.create(rut='11.111.111-1',first_name='Prueba',last_name='QA',email='qa@example.test',hire_date=date.today())
        payload={'employee':emp.pk,'month':9,'year':2026}
        self.assertEqual(self.client.post('/remuneraciones/liquidaciones/generar/',payload).status_code,302)
        slip=SalarySlip.objects.get()
        sign=reverse('payroll:slip_sign',args=[slip.pk])
        self.client.post(sign);slip.refresh_from_db();signature=slip.digital_signature_hash;net=slip.net_salary
        emp.base_salary_clp=5000000;emp.save()
        self.client.post('/remuneraciones/liquidaciones/generar/',payload);self.client.post(sign)
        slip.refresh_from_db();self.assertEqual(slip.digital_signature_hash,signature);self.assertEqual(slip.net_salary,net)
        self.assertEqual(slip.status,'FIRMADA')
        self.assertEqual(self.client.get(reverse('payroll:slip_detail',args=[slip.pk])).status_code,200)

class WebsocketSecurityTests(SimpleTestCase):
    def test_websocket_rejects_anonymous(self):
        async def check():
            ws = WebsocketCommunicator(ExpenseConsumer.as_asgi(), '/ws/expenses/')
            ws.scope['user'] = AnonymousUser()
            connected, code = await ws.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4401)
            await ws.disconnect()
        async_to_sync(check)()
