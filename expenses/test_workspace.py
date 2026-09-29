import io
import json

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from expenses.models import Project, SavedView, WorkspacePreference


class WorkspacePersonalizationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('workspace-user', password='test-only')
        self.client.force_login(self.user)

    def test_saved_view_keeps_only_supported_filters(self):
        response = self.client.post(reverse('saved_view_create'), {
            'name': 'Mis pendientes',
            'route_name': 'expense_list',
            'query_string': 'status=EN_REVISION_DOCUMENTAL&project=7&page=9&unsafe=DROP',
            'next': reverse('expense_list'),
            'is_default': '1',
        })

        self.assertRedirects(response, reverse('expense_list'))
        saved = SavedView.objects.get(owner=self.user)
        self.assertEqual(saved.query_params, {
            'status': 'EN_REVISION_DOCUMENTAL',
            'project': '7',
        })
        self.assertTrue(saved.is_default)
        self.assertEqual(
            WorkspacePreference.objects.get(user=self.user).default_saved_view,
            saved,
        )

    def test_saved_views_are_private_and_default_is_unique_by_module(self):
        first = SavedView.objects.create(
            owner=self.user, module='finance', route_name='expense_list',
            name='Primera', query_params={'status': 'A'}, is_default=True,
        )
        second = SavedView.objects.create(
            owner=self.user, module='finance', route_name='project_list',
            name='Segunda', query_params={}, is_default=True,
        )
        first.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

        another = User.objects.create_user('another-user', password='test-only')
        self.client.force_login(another)
        self.assertEqual(
            self.client.post(reverse('saved_view_delete', args=[second.pk])).status_code,
            404,
        )

    def test_preferences_validate_and_persist(self):
        response = self.client.post(reverse('workspace_preferences'), {
            'density': 'comfortable',
            'start_module': 'procurement',
        })
        self.assertRedirects(response, reverse('workspace_preferences'))
        preference = WorkspacePreference.objects.get(user=self.user)
        self.assertEqual(preference.density, 'comfortable')
        self.assertEqual(preference.start_module, 'procurement')

        self.client.post(reverse('workspace_preferences'), {
            'density': 'invalid', 'start_module': 'admin',
        })
        preference.refresh_from_db()
        self.assertEqual(preference.density, 'comfortable')
        self.assertEqual(preference.start_module, 'procurement')

    def test_external_return_url_is_rejected(self):
        response = self.client.post(reverse('saved_view_create'), {
            'name': 'Segura', 'route_name': 'expense_list', 'query_string': '',
            'next': 'https://example.invalid/steal',
        })
        self.assertRedirects(response, reverse('expense_list'))

    def test_performance_measurement_is_reproducible_without_browser(self):
        output = io.StringIO()
        call_command(
            'measure_erp', username=self.user.username, repeat=1,
            as_json=True, stdout=output,
        )
        result = json.loads(output.getvalue())
        self.assertEqual([row['screen'] for row in result], ['dashboard', 'gastos', 'proyectos'])
        self.assertTrue(all(row['runs'] == 1 for row in result))


class WorkspacePermissionTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user('project-manager', password='test-only')
        manager_group, _ = Group.objects.get_or_create(name='Project Manager')
        self.manager.groups.add(manager_group)
        portfolio = Project.objects.create(code='PORTFOLIO-2026', name='Portafolio')
        program = Project.objects.create(code='PROGRAM-2026', name='Programa', parent=portfolio)
        self.owned = Project.objects.create(
            code='VISIBLE-2026', name='Proyecto visible', manager=self.manager, parent=program,
        )
        self.hidden = Project.objects.create(code='HIDDEN-2026', name='Proyecto reservado')
        self.client.force_login(self.manager)

    def test_global_search_applies_project_scope(self):
        visible = self.client.get(reverse('global_search'), {'q': 'VISIBLE'})
        hidden = self.client.get(reverse('global_search'), {'q': 'HIDDEN'})

        self.assertContains(visible, self.owned.code)
        self.assertNotContains(hidden, self.hidden.code)

    def test_dashboard_project_metrics_apply_same_scope(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['project_count_total'], 1)
        self.assertEqual(list(response.context['projects']), [self.owned])

    def test_anonymous_search_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('global_search'), {'q': 'VISIBLE'})
        self.assertEqual(response.status_code, 302)
