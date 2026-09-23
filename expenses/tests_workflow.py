from django.test import TestCase, Client
from django.contrib.auth.models import User, Group
from decimal import Decimal
from datetime import date
import json

from expenses.models import (
    Project, Category, Vendor, Expense, ProjectPhase, 
    SystemSetting, ProjectStatusEnum, ExpenseTypeEnum, TaxTypeEnum, ApprovalStatusEnum
)
from talent.models import (
    SpecialistCandidate, SpecialistCategoryEnum, AvailabilityEnum, 
    CandidateStatusEnum, EvaluationRubric7D
)
from talent.taxonomy import SPECIALTY_TAXONOMY

class FullUserWorkflowE2ETestCase(TestCase):
    """
    Suite de prueba focalizada en el flujo de trabajo completo como un usuario final real:
    1. Autenticación y navegación en Dashboard.
    2. Creación y gestión de proyectos con fases e hitos financieros.
    3. Ciclo de compras/erogaciones (Proveedor -> Gasto -> Aprobación multinivel -> Exportación).
    4. Ciclo de Talento y Especialistas (Registro con taxonomía oficial de 9 partidas, evidencias auditadas, matriz técnica y evaluación 7D).
    5. Verificación de trazabilidad y auditoría.
    """

    def setUp(self):
        self.client = Client()
        
        # 1. Configuración de Roles y Usuarios finales
        self.admin_group, _ = Group.objects.get_or_create(name='Administrador')
        self.pm_group, _ = Group.objects.get_or_create(name='Director de Proyecto')

        self.admin_user = User.objects.create_superuser(
            username='admin_efintel',
            email='admin@efintel.cl',
            password='Password123!'
        )
        self.admin_user.groups.add(self.admin_group)

        self.pm_user = User.objects.create_user(
            username='pm_gonzalo',
            email='gonzalo.pm@efintel.cl',
            password='Password123!'
        )
        self.pm_user.groups.add(self.pm_group)

        # 2. Configuración del Sistema (Valores dinámicos de IVA y tipo de cambio)
        self.system_setting = SystemSetting.objects.create(
            id=1,
            usd_exchange_rate=Decimal('950.00'),
            iva_rate=Decimal('19.00')
        )

        # 3. Categorías de Gastos
        self.cat_operacion = Category.objects.create(
            code='2000',
            name='Operaciones Generales'
        )
        self.cat_combustible = Category.objects.create(
            code='3101',
            name='Combustibles y Movilización Terreno',
            parent=self.cat_operacion
        )
        self.cat_software = Category.objects.create(
            code='7000',
            name='Software, Datos, Inteligencia Artificial y Cloud',
            parent=self.cat_operacion
        )

    def test_complete_end_to_end_user_journey(self):
        """
        Flujo de usuario final integral:
        Paso A: Login y Dashboard
        Paso B: Gestión de Proyectos e Hitos Financieros
        Paso C: Gestión de Proveedor y Registro de Gasto con Aprobación
        Paso D: Reclutamiento de Especialista con Taxonomía de 9 partidas y Matriz Técnica
        Paso E: Evaluación 7D y Seguimiento
        Paso F: Exportación de Reportes y Comprobación de Auditoría
        """

        # ============================================================
        # PASO A: Login y Dashboard
        # ============================================================
        self.client.force_login(self.admin_user)
        resp_dashboard = self.client.get('/')
        self.assertEqual(resp_dashboard.status_code, 200)
        self.assertContains(resp_dashboard, 'EFINTEL')

        # ============================================================
        # PASO B: Gestión de Proyectos e Hitos
        # ============================================================
        # Crear jerarquía Portafolio -> Programa -> Centro de Costos
        portfolio = Project.objects.create(
            code='PORT-ENERGIA-2026',
            name='Portafolio Estratégico Energía e Infraestructura',
            type=ExpenseTypeEnum.COSTO_DIRECTO,
            status=ProjectStatusEnum.ACTIVO,
            created_by=self.admin_user
        )

        program = Project.objects.create(
            code='PROG-SOLAR-01',
            name='Programa Parques Fotovoltaicos Norte',
            parent=portfolio,
            type=ExpenseTypeEnum.COSTO_DIRECTO,
            status=ProjectStatusEnum.ACTIVO,
            created_by=self.admin_user
        )

        resp_create_proj = self.client.post('/gestion/proyectos/nuevo/', {
            'code': 'CC-FV-ATACAMA-01',
            'name': 'Parque Fotovoltaico Atacama Fase 1',
            'parent': program.id,
            'manager': self.pm_user.id,
            'assigned_budget_clp': 45000000,
            'payment_method': 'Hitos por Entregable',
            'total_income_clp': 60000000,
            'type': ExpenseTypeEnum.COSTO_DIRECTO,
            'status': ProjectStatusEnum.ACTIVO,
        })
        self.assertEqual(resp_create_proj.status_code, 302)
        
        project = Project.objects.get(code='CC-FV-ATACAMA-01')
        self.assertEqual(project.manager, self.pm_user)
        self.assertEqual(project.parent, program)

        # Agregar Hito / Fase de Pago al Proyecto
        resp_phase = self.client.post(f'/proyectos/{project.id}/fase/nueva/', {
            'phase_number': 1,
            'name': 'Hito 1: Ingeniería Básica y Permisos SEC',
            'planned_amount_clp': 15000000,
            'income_amount_clp': 20000000,
            'expense_amount_clp': 5000000,
        })
        self.assertEqual(resp_phase.status_code, 302)
        phase = ProjectPhase.objects.get(project=project, phase_number=1)
        self.assertEqual(phase.balance_clp, Decimal('15000000')) # +15M balance positivo

        # Verificar lista de proyectos
        resp_proj_list = self.client.get('/proyectos/')
        self.assertEqual(resp_proj_list.status_code, 200)
        self.assertEqual(resp_proj_list.context['project_count_active'], 1)

        # ============================================================
        # PASO C: Proveedor, Gasto y Aprobación
        # ============================================================
        # 1. Crear Proveedor con RUT chileno válido (Módulo 11)
        resp_vendor = self.client.post('/gestion/proveedores/nuevo/', {
            'rut': '76.543.210-3',
            'name': 'Ingeniería Eléctrica y Equipos SpA',
            'email': 'contacto@ingeelectrica.cl',
            'phone': '+56987654321',
            'payment_terms': 30,
            'provider_type': 'SERVICIOS'
        })
        self.assertEqual(resp_vendor.status_code, 302)
        vendor = Vendor.objects.get(rut='76.543.210-3')

        # 2. Registrar Gasto asociado al Centro de Costo
        resp_expense = self.client.post('/gastos/nuevo/', {
            'project': project.id,
            'category': self.cat_software.id,
            'vendor': vendor.id,
            'amount_clp': '1.500.000',
            'tax_type': 'IVA_19',
            'tax_amount_clp': '285.000',
            'total_amount_clp': '1.785.000',
            'currency': 'CLP',
            'date': str(date.today()),
            'description': 'Licencias de Software de Simulación de Redes Eléctricas',
            'is_reimbursement': False,
        })
        self.assertEqual(resp_expense.status_code, 302)
        expense = Expense.objects.get(project=project, description__icontains='Simulación')
        self.assertEqual(expense.amount_clp, Decimal('1500000'))
        self.assertEqual(expense.tax_type, TaxTypeEnum.IVA_19)
        self.assertEqual(expense.approval_status, ApprovalStatusEnum.EN_REVISION)

        # 3. Flujo multinivel de Aprobación del Gasto (solicitar -> pagar)
        resp_elevate = self.client.post(f'/gastos/{expense.id}/aprobar/solicitar/')
        self.assertEqual(resp_elevate.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.approval_status, ApprovalStatusEnum.SOLICITADO_FINANZAS)

        resp_pay = self.client.post(f'/gastos/{expense.id}/aprobar/pagar/')
        self.assertEqual(resp_pay.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.approval_status, ApprovalStatusEnum.LIBERADO_PAGADO)

        # ============================================================
        # PASO D: Reclutamiento de Especialista (Módulo Talento)
        # ============================================================
        # Verificar catálogo oficial de 9 partidas
        self.assertEqual(len(SpecialistCategoryEnum.choices), 9)
        self.assertIn('8', SPECIALTY_TAXONOMY)
        self.assertIn('9', SPECIALTY_TAXONOMY)

        candidate_payload = {
            'rut': '17.890.123-4',
            'first_name': 'Camila',
            'last_name': 'Valenzuela Fuentes',
            'email': 'camila.valenzuela@efintel-talent.cl',
            'phone': '+56977112233',
            'region': 'Antofagasta',
            'city': 'Calama',
            'category_code': '8',
            'subcategory_title': '8.1 Planificación, Control de Hitos y Cronogramas',
            'specialty_title': 'Project Manager / Coordinador de Proyectos Tecnológicos (PMP, Scrum Master)',
            'seniority': 'SENIOR',
            'trl_level': 8,
            'availability': AvailabilityEnum.INMEDIATA_PART_TIME,
            'status': CandidateStatusEnum.POSTULANTE,
            'monthly_salary_target_clp': '2200000',
            'hourly_rate_clp': '',  # Opcional (null)
            'audited_evidence_json': json.dumps({
                'repos': {'checked': True, 'link': 'https://github.com/camilavalenzuela'},
                'certs': {'checked': True, 'link': 'https://www.credly.com/badges/pmp-certified'},
                'interviews': {'checked': True, 'notes': 'Filtro técnico inicial aprobado con 100% de pertinencia.'}
            }),
            'technical_skills_matrix_json': json.dumps([
                {
                    'tool': 'Primavera P6 & MS Project',
                    'level': 5,
                    'years': '7',
                    'requirement_type': 'Excluyentes (Knockout): Requisitos indispensables normativos/técnicos.'
                },
                {
                    'tool': 'PowerBI y Cuadros de Mando',
                    'level': 4,
                    'years': '4',
                    'requirement_type': 'Deseables: Suman puntaje pero no descartan.'
                }
            ]),
        }

        resp_candidate_create = self.client.post('/talento/especialistas/nuevo/', candidate_payload)
        self.assertEqual(resp_candidate_create.status_code, 302)

        candidate = SpecialistCandidate.objects.get(rut='17.890.123-4')
        self.assertEqual(candidate.category_code, '8')
        self.assertEqual(candidate.availability, AvailabilityEnum.INMEDIATA_PART_TIME)
        self.assertEqual(candidate.region, 'Antofagasta')
        self.assertEqual(candidate.city, 'Calama')
        self.assertIsNone(candidate.hourly_rate_clp)
        self.assertTrue(candidate.audited_evidence['certs']['checked'])
        self.assertEqual(len(candidate.technical_skills_matrix), 2)

        # Acceder a la ficha de detalle del especialista
        resp_cand_detail = self.client.get(f'/talento/especialistas/{candidate.id}/')
        self.assertEqual(resp_cand_detail.status_code, 200)
        self.assertContains(resp_cand_detail, 'Camila')
        self.assertContains(resp_cand_detail, '17.890.123-4')

        # ============================================================
        # PASO E: Evaluación 7D del Especialista
        # ============================================================
        evaluation = EvaluationRubric7D.objects.create(
            candidate=candidate,
            evaluator=self.admin_user,
            dim_case_study=Decimal('90.00'),
            dim_portfolio=Decimal('85.00'),
            dim_tech_specific=Decimal('95.00'),
            dim_cardinal_skills=Decimal('88.00'),
            dim_experience=Decimal('92.00'),
            dim_principles_safety=Decimal('100.00'),
            dim_innovation_rndi=Decimal('85.00'),
            total_weighted_score=Decimal('90.35'),
            result_status=CandidateStatusEnum.APROBADO_CARTERA,
            feedback='Candidata sobresaliente para coordinar el Hito 1 del Parque Fotovoltaico Atacama.'
        )
        self.assertGreaterEqual(evaluation.total_weighted_score, Decimal('80.00'))
        self.assertFalse(evaluation.is_knockout)

        # Transición de estado
        candidate.status = CandidateStatusEnum.APROBADO_CARTERA
        candidate.save()
        self.assertEqual(candidate.status, CandidateStatusEnum.APROBADO_CARTERA)

        # ============================================================
        # PASO F: Exportaciones y Reportabilidad
        # ============================================================
        resp_csv = self.client.get('/gastos/exportar/csv/')
        self.assertEqual(resp_csv.status_code, 200)
        self.assertIn('text/csv', resp_csv['Content-Type'])

        resp_excel = self.client.get('/exportar-excel/')
        self.assertEqual(resp_excel.status_code, 200)
        self.assertIn('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', resp_excel['Content-Type'])
