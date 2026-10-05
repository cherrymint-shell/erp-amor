from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from expenses.models import AuditLog
from talent.forms import SpecialistCandidateForm
from talent.models import CandidateStatusEnum, SpecialistCandidate


class SpecialistFeatureTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('talent_admin', password='test-only')
        self.user = User.objects.create_user('talent_user', password='test-only')
        self.candidate = SpecialistCandidate.objects.create(
            rut='12.345.678-5', first_name='Ana', last_name='Prueba', email='ana@example.test',
            category_code='7', specialty_title='Desarrollo de software', seniority='SENIOR', trl_level=7,
        )

    def form_data(self, **overrides):
        data = {
            'rut': '18.765.432-1', 'first_name': 'Carlos', 'last_name': 'Mendoza',
            'email': 'carlos@example.test', 'region': '', 'city': 'Santiago', 'category_code': '8',
            'subcategory_title': '', 'specialty_title': 'Gestión de proyectos', 'seniority': 'SENIOR',
            'trl_level': '7', 'availability': 'INMEDIATA_PART_TIME', 'summary': '',
            'audited_evidence_json': '', 'technical_skills_matrix_json': '',
        }
        data.update(overrides)
        return data

    def test_linkedin_and_chilean_contract_amounts_are_normalized(self):
        form = SpecialistCandidateForm(data=self.form_data(
            linkedin_url='cl.linkedin.com/in/carlos-mendoza?trk=profile',
            hourly_rate_clp='35.000', monthly_salary_target_clp='1.800.000,50',
        ))
        self.assertTrue(form.is_valid(), form.errors)
        candidate = form.save()
        self.assertEqual(candidate.linkedin_url, 'https://www.linkedin.com/in/carlos-mendoza')
        self.assertEqual(str(candidate.hourly_rate_clp), '35000.00')
        self.assertEqual(str(candidate.monthly_salary_target_clp), '1800000.50')
        self.assertNotIn('status', form.fields)

    def test_linkedin_rejects_foreign_domain_and_non_profile_path(self):
        for value in ('https://linkedin.example/in/persona', 'https://linkedin.com/company/efintel'):
            form = SpecialistCandidateForm(data=self.form_data(linkedin_url=value))
            self.assertFalse(form.is_valid())
            self.assertIn('linkedin_url', form.errors)

    def test_status_override_requires_admin_and_reason_and_is_audited(self):
        url = reverse('talent:candidate_status_override', args=[self.candidate.pk])
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(url, {'status': 'EN_RESERVA', 'reason': 'Revisión'}).status_code, 403)

        self.client.force_login(self.admin)
        self.client.post(url, {'status': 'EN_RESERVA', 'reason': 'Excepción aprobada por gerencia'})
        self.candidate.refresh_from_db()
        self.assertEqual(self.candidate.status, CandidateStatusEnum.EN_RESERVA)
        self.assertTrue(AuditLog.objects.filter(
            entity_name='SpecialistCandidate', entity_id=str(self.candidate.pk),
            action='TALENT_STATUS_OVERRIDE', description='Excepción aprobada por gerencia',
        ).exists())

    def test_new_evaluation_replaces_override_and_is_audited(self):
        self.candidate.status = CandidateStatusEnum.EN_RESERVA
        self.candidate.save(update_fields=['status'])
        self.client.force_login(self.user)
        payload = {
            'candidate': self.candidate.pk, 'evaluation_date': '2026-10-01',
            'dim_case_study': 90, 'dim_portfolio': 90, 'dim_tech_specific': 90,
            'dim_cardinal_skills': 90, 'dim_experience': 90,
            'dim_principles_safety': 90, 'dim_innovation_rndi': 90, 'feedback': 'Aprobado',
        }
        response = self.client.post(reverse('talent:evaluation_for_candidate', args=[self.candidate.pk]), payload)
        self.assertEqual(response.status_code, 302)
        self.candidate.refresh_from_db()
        self.assertEqual(self.candidate.status, CandidateStatusEnum.APROBADO_CARTERA)
        self.assertTrue(AuditLog.objects.filter(
            entity_name='SpecialistCandidate', entity_id=str(self.candidate.pk), action='EVALUATION_STATUS',
        ).exists())

    def test_candidate_pdf_is_authenticated_and_downloadable(self):
        url = reverse('talent:candidate_pdf', args=[self.candidate.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertTrue(response.content.startswith(b'%PDF-'))
