from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from expenses.forms import ResponsableForm
from expenses.models import AuditLog, Category, Project, Vendor
from expenses.services.management import set_management_active


class ManagementSafetyTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('management-admin', password='test-only')
        self.finance_group, _ = Group.objects.get_or_create(name='Administrador Finanzas')
        self.admin_group, _ = Group.objects.get_or_create(name='Administrador')
        self.client.force_login(self.admin)

    def test_finance_role_never_grants_superuser(self):
        form = ResponsableForm(data={
            'username': 'finance-operator',
            'password': 'Safe-ERP-Password-2026!',
            'email': 'finance@efintel.test',
            'role': self.finance_group.pk,
        })
        self.assertTrue(form.is_valid(), form.errors)

        user = form.save()

        self.assertTrue(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.groups.filter(pk=self.finance_group.pk).exists())

    def test_new_responsible_requires_initial_password(self):
        form = ResponsableForm(data={
            'username': 'no-password',
            'email': 'user@efintel.test',
            'role': self.finance_group.pk,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('password', form.errors)

    def test_administrator_cannot_deactivate_self(self):
        response = self.client.post(reverse('responsable_delete', args=[self.admin.pk]))
        self.admin.refresh_from_db()

        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.admin.is_active)
        self.assertFalse(AuditLog.objects.filter(entity_name='User', entity_id=self.admin.pk, action='ARCHIVE').exists())

    def test_responsible_with_active_projects_cannot_be_deactivated(self):
        manager = User.objects.create_user('project-owner', password='test-only')
        Project.objects.create(code='MGT-PROJECT', name='Proyecto gestionado', manager=manager)

        response = self.client.post(reverse('responsable_delete', args=[manager.pk]))
        manager.refresh_from_db()

        self.assertEqual(response.status_code, 302)
        self.assertTrue(manager.is_active)

    def test_hierarchy_must_be_archived_and_restored_in_order(self):
        parent = Category.objects.create(code='MGT-PARENT', name='Principal')
        child = Category.objects.create(code='MGT-CHILD', name='Dependiente', parent=parent)

        with self.assertRaises(ValidationError):
            set_management_active('category', parent.pk, False, self.admin)
        set_management_active('category', child.pk, False, self.admin)
        set_management_active('category', parent.pk, False, self.admin)
        with self.assertRaises(ValidationError):
            set_management_active('category', child.pk, True, self.admin)
        set_management_active('category', parent.pk, True, self.admin)
        restored, changed = set_management_active('category', child.pk, True, self.admin)

        self.assertTrue(changed)
        self.assertTrue(restored.is_active)

    def test_archive_and_restore_are_idempotent_and_audited(self):
        vendor = Vendor.objects.create(rut='76.172.387-1', name='Proveedor gestionable')

        archived, changed = set_management_active('vendor', vendor.pk, False, self.admin)
        _same, repeated = set_management_active('vendor', vendor.pk, False, self.admin)
        restored, restored_changed = set_management_active('vendor', vendor.pk, True, self.admin)

        self.assertFalse(archived.is_active)
        self.assertTrue(changed)
        self.assertFalse(repeated)
        self.assertTrue(restored.is_active)
        self.assertTrue(restored_changed)
        self.assertEqual(
            AuditLog.objects.filter(
                entity_name='Vendor', entity_id=vendor.pk,
                action__in=('ARCHIVE', 'RESTORE'),
            ).count(),
            2,
        )

    def test_management_panel_filters_and_can_show_archived_records(self):
        active = Vendor.objects.create(rut='11.111.111-1', name='Activo Buscable')
        archived = Vendor.objects.create(rut='22.222.222-2', name='Archivado Buscable', is_active=False)

        default = self.client.get(reverse('gestion_panel'), {'section': 'proveedores', 'q': 'Buscable'})
        with_archived = self.client.get(reverse('gestion_panel'), {
            'section': 'proveedores', 'q': 'Buscable', 'show_archived': '1',
        })

        self.assertEqual(default.status_code, 200)
        self.assertEqual(list(default.context['vendors']), [active])
        self.assertCountEqual(list(with_archived.context['vendors']), [active, archived])
        self.assertContains(with_archived, reverse('vendor_restore', args=[archived.pk]))

    def test_restore_actions_are_post_only_and_require_admin(self):
        vendor = Vendor.objects.create(rut='33.333.333-3', name='Archivado', is_active=False)
        restore_url = reverse('vendor_restore', args=[vendor.pk])
        self.assertEqual(self.client.get(restore_url).status_code, 405)

        reader = User.objects.create_user('reader', password='test-only')
        self.client.force_login(reader)
        self.assertEqual(self.client.post(restore_url).status_code, 302)
        vendor.refresh_from_db()
        self.assertFalse(vendor.is_active)
