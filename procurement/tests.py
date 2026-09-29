from datetime import date, timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from expenses.models import Project, Vendor, WorkNotification
from procurement.models import PurchaseRequisition, RequisitionStatusEnum


class ProcurementWorkflowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('proc_admin', password='test-only')
        self.admin.groups.add(Group.objects.create(name='Administrador'))
        self.requester = User.objects.create_user('proc_requester', password='test-only')
        self.outsider = User.objects.create_user('proc_outsider', password='test-only')
        self.project = Project.objects.create(
            code='PROC-QA', name='Proyecto compras', manager=self.admin, created_by=self.admin,
        )
        self.vendor = Vendor.objects.create(rut='76.543.210-3', name='Proveedor QA')
        self.requisition = PurchaseRequisition.objects.create(
            code='REQ-QA-001', requester=self.requester, project=self.project,
            purpose='Compra de equipos para validación técnica',
            required_date=date.today() + timedelta(days=10),
            status=RequisitionStatusEnum.SOLICITADA,
        )

    def test_technical_approval_checks_permission_and_is_idempotent(self):
        url = reverse('procurement:requisition_action', args=[self.requisition.pk, 'approve_tech'])
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, RequisitionStatusEnum.SOLICITADA)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, RequisitionStatusEnum.APROBADA_TECNICA)
        self.assertEqual(self.requisition.technical_approved_by, self.admin)

        self.assertEqual(self.client.post(url).status_code, 302)
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, RequisitionStatusEnum.APROBADA_TECNICA)

    def test_requisition_notifications_follow_current_state(self):
        self.assertTrue(WorkNotification.objects.filter(
            recipient=self.admin,
            entity_type='PurchaseRequisition',
            entity_id=str(self.requisition.pk),
            kind='REQUISITION_TECH',
            status=WorkNotification.Status.UNREAD,
        ).exists())

        self.client.force_login(self.admin)
        self.client.post(reverse(
            'procurement:requisition_action', args=[self.requisition.pk, 'approve_tech'],
        ))

        self.assertFalse(WorkNotification.objects.filter(
            entity_type='PurchaseRequisition', entity_id=str(self.requisition.pk),
            kind='REQUISITION_TECH',
        ).exclude(status=WorkNotification.Status.RESOLVED).exists())
