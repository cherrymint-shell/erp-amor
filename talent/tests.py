from django.test import TestCase
from django.contrib.auth.models import User
from talent.models import SpecialistCandidate, SpecialistCategoryEnum, AvailabilityEnum
from talent.forms import SpecialistCandidateForm
from talent.taxonomy import SPECIALTY_TAXONOMY
import json

class TalentSpecialistCandidateTests(TestCase):
    def test_specialist_category_enum_has_9_categories(self):
        """Verify that SpecialistCategoryEnum contains all 9 official categories."""
        self.assertEqual(len(SpecialistCategoryEnum.choices), 9)
        self.assertEqual(SpecialistCategoryEnum.CAT_8_PMO, '8')
        self.assertEqual(SpecialistCategoryEnum.CAT_9_ADMIN_COMERCIAL, '9')

    def test_taxonomy_structure(self):
        """Verify that SPECIALTY_TAXONOMY contains categories, subcategories, and specialties."""
        self.assertEqual(len(SPECIALTY_TAXONOMY), 9)
        # Check PMO subcategories
        pmo = SPECIALTY_TAXONOMY['8']
        self.assertIn("8.1 Planificación, Control de Hitos y Cronogramas", pmo['subcategories'])
        # Check Admin subcategories
        admin_cat = SPECIALTY_TAXONOMY['9']
        self.assertIn("9.1 Gestión Comercial, Cotizaciones y Propuestas Técnicas", admin_cat['subcategories'])

    def test_create_candidate_optional_hourly_rate_no_integrity_error(self):
        """Verify that hourly_rate_clp is optional (null/None) and does not raise IntegrityError."""
        candidate = SpecialistCandidate.objects.create(
            rut="25.099.560-1",
            first_name="Ginevra",
            last_name="Ortega Acuña",
            email="ortegaacunaginevra@gmail.com",
            phone="+56981564860",
            region="Región Metropolitana",
            city="Santiago",
            category_code="9",
            subcategory_title="9.2 Administración, Finanzas y Control de Presupuesto",
            specialty_title="Administrador de Finanzas y Control Presupuestario",
            hourly_rate_clp=None,  # Specifically test None to verify the fix
            monthly_salary_target_clp=530000.00,
            availability=AvailabilityEnum.INMEDIATA_PART_TIME,
            audited_evidence={
                "repos": {"checked": True, "link": "https://github.com/test"},
                "certs": {"checked": True, "link": "https://credly.com/test"}
            },
            technical_skills_matrix=[
                {
                    "tool": "Excel Avanzado",
                    "level": 4,
                    "years": "5",
                    "requirement_type": "Excluyentes (Knockout): Requisitos indispensables normativos/técnicos. Incumplimiento = Descarte."
                }
            ]
        )
        self.assertIsNotNone(candidate.pk)
        self.assertIsNone(candidate.hourly_rate_clp)
        self.assertEqual(candidate.region, "Región Metropolitana")
        self.assertEqual(candidate.category_code, "9")
        self.assertEqual(candidate.availability, AvailabilityEnum.INMEDIATA_PART_TIME)
        self.assertTrue(candidate.audited_evidence['repos']['checked'])
        self.assertEqual(len(candidate.technical_skills_matrix), 1)

    def test_form_validation_and_save(self):
        """Verify that SpecialistCandidateForm parses JSON payloads and saves cleanly."""
        form_data = {
            'rut': '18.765.432-1',
            'first_name': 'Carlos',
            'last_name': 'Mendoza',
            'email': 'carlos.mendoza@efintel.cl',
            'phone': '+56912345678',
            'region': 'Valparaíso',
            'city': 'Viña del Mar',
            'category_code': '8',
            'subcategory_title': '8.1 Planificación, Control de Hitos y Cronogramas',
            'specialty_title': 'Project Manager / Coordinador de Proyectos Tecnológicos (PMP, Scrum Master)',
            'seniority': 'SENIOR',
            'trl_level': 7,
            'availability': 'INMEDIATA_PART_TIME',
            'status': 'POSTULANTE',
            'monthly_salary_target_clp': '1800000',
            'audited_evidence_json': json.dumps({'certs': {'checked': True, 'link': 'https://pmi.org/cert/123'}}),
            'technical_skills_matrix_json': json.dumps([{'tool': 'Jira / Scrum', 'level': 5, 'years': '6', 'requirement_type': 'Excluyentes'}]),
        }
        form = SpecialistCandidateForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)
        candidate = form.save()
        self.assertEqual(candidate.category_code, '8')
        self.assertEqual(candidate.region, 'Valparaíso')
        self.assertEqual(candidate.city, 'Viña del Mar')
        self.assertTrue(candidate.audited_evidence['certs']['checked'])
        self.assertEqual(candidate.technical_skills_matrix[0]['tool'], 'Jira / Scrum')
