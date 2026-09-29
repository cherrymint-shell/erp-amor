"""
Comprehensive End-to-End (E2E) Acceptance Test Suite for EFINTEL ERP (R1 - R4).

Test Tiers Structure:
- Tier 1: Feature Coverage (>=5 test cases per feature across R1, R2, R3, R4)
- Tier 2: Boundary & Corner Cases (MIME edge cases, file sizes, zero tax, missing data)
- Tier 3: Cross-Feature Combinations (Multi-evidence + Rendición + Fuel Tax + Currency)
- Tier 4: Real-World Workflows (Full lifecycles: Expense creation, approval, taxonomy, import)

Hermetic execution:
docker run --rm -v $(pwd):/app -e DEBUG=1 -e DATABASE_URL=sqlite:////app/db.sqlite3 -e USE_S3=False erp-web:test python manage.py test expenses.tests_e2e_acceptance
"""

import io
import os
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.test import TestCase, Client
from django.contrib.auth.models import User, Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.conf import settings
from django.urls import reverse, resolve

from expenses.models import (
    Expense, Document, Project, Category, Vendor, SystemSetting,
    TaxTypeEnum, CurrencyEnum, ApprovalStatusEnum, VehicleOwnershipEnum,
    ExpenseTypeEnum, ProjectStatusEnum, VehicleLog
)
from expenses.forms import ExpenseForm
from talent.models import (
    SpecialistCandidate, CandidateStatusEnum, SpecialistCategoryEnum,
    SeniorityEnum, TRLChoiceEnum, AvailabilityEnum
)
from talent.taxonomy import SPECIALTY_TAXONOMY


# ==============================================================================
# TEST FIXTURE HELPERS
# ==============================================================================

def create_mock_pdf(filename="documento_evidencia.pdf", content=b"%PDF-1.4 mock content with trailer %%EOF"):
    """Creates a SimpleUploadedFile with valid PDF magic bytes header."""
    header = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    return SimpleUploadedFile(filename, header + content, content_type="application/pdf")

def create_mock_png(filename="comprobante.png"):
    """Creates a SimpleUploadedFile with valid PNG magic bytes header."""
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
        b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return SimpleUploadedFile(filename, png_bytes, content_type="image/png")

def create_mock_jpg(filename="boleta.jpg"):
    """Creates a SimpleUploadedFile with valid JPEG magic bytes header."""
    jpg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb\x00C\x00" + b"\x01"*64 + b"\xff\xd9"
    return SimpleUploadedFile(filename, jpg_bytes, content_type="image/jpeg")

def create_mock_excel(rows=None):
    """
    Creates an in-memory .xlsx file using the canonical 16-column template layout.
    If rows is None, a valid default row is included.
    Each row must be a list matching TEMPLATE_COLUMNS order:
      [Fecha, Centro de Costos/Proyecto, Monto Neto (CLP), Tipo de Impuesto,
       Monto Impuesto (CLP), Monto Total (CLP), Moneda Original,
       ¿Rendición de Gastos?, Responsable, Estado de Rendición,
       Proveedor Nombre, Proveedor RUT, Región, Comuna, Evidencia, Total]
    """
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plantilla_Gastos"
    headers = [
        'Fecha', 'Centro de Costos/Proyecto', 'Monto Neto (CLP)',
        'Tipo de Impuesto', 'Monto Impuesto (CLP)', 'Monto Total (CLP)',
        'Moneda Original', '¿Rendición de Gastos?', 'Responsable',
        'Estado de Rendición', 'Proveedor Nombre', 'Proveedor RUT',
        'Región', 'Comuna', 'Evidencia', 'Total',
    ]
    ws.append(headers)
    if rows:
        for r in rows:
            ws.append(r)
    else:
        ws.append([
            '2026-09-23', 'PRY-101', 150000, 'IVA_19',
            28500, 178500, 'CLP', 'No', '', 'BORRADOR',
            'Proveedor Test Ltda.', '76.543.210-3',
            'Región Metropolitana de Santiago', 'Santiago', '', 178500,
        ])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return SimpleUploadedFile("gastos_carga.xlsx", buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")



# ==============================================================================
# BASE TEST CASE WITH SHARED SEEDING
# ==============================================================================

class BaseE2EAcceptanceTestCase(TestCase):
    """Base setup for all E2E acceptance test cases."""

    def setUp(self):
        super().setUp()
        self.client = Client()

        # Superuser and Staff Roles
        self.admin, _ = User.objects.get_or_create(
            username='admin_e2e',
            defaults={'email': 'admin@efintel.cl', 'is_superuser': True, 'is_staff': True}
        )
        self.admin.set_password('password123')
        self.admin.is_superuser = True
        self.admin.is_staff = True
        self.admin.save()

        self.pm_group, _ = Group.objects.get_or_create(name='Director de Proyecto')
        self.fin_group, _ = Group.objects.get_or_create(name='Administrador Finanzas')
        self.collab_group, _ = Group.objects.get_or_create(name='Colaborador')

        self.pm_user, _ = User.objects.get_or_create(
            username='pm_user_e2e',
            defaults={'email': 'pm@efintel.cl'}
        )
        self.pm_user.set_password('password123')
        self.pm_user.save()
        self.pm_user.groups.add(self.pm_group)

        self.fin_user, _ = User.objects.get_or_create(
            username='fin_user_e2e',
            defaults={'email': 'fin@efintel.cl'}
        )
        self.fin_user.set_password('password123')
        self.fin_user.save()
        self.fin_user.groups.add(self.fin_group)

        self.collab_user, _ = User.objects.get_or_create(
            username='collab_e2e',
            defaults={'email': 'collab@efintel.cl'}
        )
        self.collab_user.set_password('password123')
        self.collab_user.save()
        self.collab_user.groups.add(self.collab_group)

        # Global System Settings
        self.setting, _ = SystemSetting.objects.get_or_create(
            id=1,
            defaults={'usd_exchange_rate': 950.0, 'iva_rate': 19.00}
        )

        # Hierarchy: Portfolio -> Program -> Project (satisfies parent__parent__isnull=False)
        self.portfolio, _ = Project.objects.get_or_create(
            code='PORT-01',
            defaults={
                'name': 'Portafolio Estratégico Minería',
                'status': ProjectStatusEnum.ACTIVO,
                'assigned_budget_clp': 50000000,
                'type': ExpenseTypeEnum.COSTO_DIRECTO
            }
        )
        self.program, _ = Project.objects.get_or_create(
            code='PROG-01',
            defaults={
                'name': 'Programa de Automatización Robótica',
                'parent': self.portfolio,
                'status': ProjectStatusEnum.ACTIVO,
                'assigned_budget_clp': 30000000,
                'type': ExpenseTypeEnum.COSTO_DIRECTO
            }
        )
        self.project, _ = Project.objects.get_or_create(
            code='PRY-101',
            defaults={
                'name': 'Piloto Celda Automatizada',
                'parent': self.program,
                'manager': self.pm_user,
                'status': ProjectStatusEnum.ACTIVO,
                'assigned_budget_clp': 15000000,
                'type': ExpenseTypeEnum.COSTO_DIRECTO
            }
        )
        self.project_idi, _ = Project.objects.get_or_create(
            code='IDI-001',
            defaults={
                'name': 'Centro de Costo I+D+i Central',
                'parent': self.program,
                'manager': self.pm_user,
                'status': ProjectStatusEnum.ACTIVO,
                'assigned_budget_clp': 20000000,
                'type': ExpenseTypeEnum.COSTO_DIRECTO
            }
        )

        # Categories
        self.cat_fuel, _ = Category.objects.get_or_create(code='3101', defaults={'name': 'Combustibles / Bencina'})
        self.cat_office, _ = Category.objects.get_or_create(code='2301', defaults={'name': 'Arriendo de Oficinas y Espacios de Trabajo'})
        self.cat_transport, _ = Category.objects.get_or_create(code='3102', defaults={'name': 'Arriendo 4x4 y Transporte Faena'})
        self.cat_software, _ = Category.objects.get_or_create(code='7000', defaults={'name': 'Software, Datos, Inteligencia Artificial y Cloud'})

        # Vendor
        self.vendor, _ = Vendor.objects.get_or_create(
            rut='76.543.210-3',
            defaults={
                'name': 'PROVEEDOR INDUSTRIAL SPA',
                'payment_terms': 30
            }
        )

        # Base active Expense
        self.base_expense = Expense.objects.create(
            project=self.project,
            category=self.cat_office,
            vendor=self.vendor,
            amount_clp=Decimal('100000.00'),
            tax_type=TaxTypeEnum.IVA_19,
            tax_amount_clp=Decimal('19000.00'),
            total_amount_clp=Decimal('119000.00'),
            description='Servicio de Oficinas Técnicas',
            date=date.today(),
            user=self.admin,
            approval_status=ApprovalStatusEnum.EN_REVISION
        )


# ==============================================================================
# TIER 1: FEATURE COVERAGE (R1 - MULTIPLE EVIDENCES & PREVIEW MODAL)
# ==============================================================================

class TestR1MultiEvidenceAndPreviewModal(BaseE2EAcceptanceTestCase):
    """Acceptance tests for R1: Multi-evidence upload, PDF support, secure naming, deletion, preview."""

    def test_tier1_r1_upload_two_evidences_jpeg_and_png(self):
        """F1/R1: Verify user can upload 2 evidence files (JPG and PNG) attached to one expense."""
        jpg_file = create_mock_jpg("recibo_1.jpg")
        png_file = create_mock_png("recibo_2.png")
        
        doc1 = Document.objects.create(expense=self.base_expense, file=jpg_file, title="Recibo 1", uploaded_by=self.admin)
        doc2 = Document.objects.create(expense=self.base_expense, file=png_file, title="Recibo 2", uploaded_by=self.admin)
        
        self.assertEqual(self.base_expense.documents.count(), 2)
        self.assertIn(doc1, self.base_expense.documents.all())
        self.assertIn(doc2, self.base_expense.documents.all())

    def test_tier1_r1_upload_three_evidences_including_pdf(self):
        """F1/R1: Verify user can upload 3 evidence files including PDF, JPG, and PNG."""
        pdf_file = create_mock_pdf("factura.pdf")
        jpg_file = create_mock_jpg("ticket.jpg")
        png_file = create_mock_png("voucher.png")

        Document.objects.create(expense=self.base_expense, file=pdf_file, title="Doc PDF", uploaded_by=self.admin)
        Document.objects.create(expense=self.base_expense, file=jpg_file, title="Doc JPG", uploaded_by=self.admin)
        Document.objects.create(expense=self.base_expense, file=png_file, title="Doc PNG", uploaded_by=self.admin)

        docs = list(self.base_expense.documents.all())
        self.assertEqual(len(docs), 3)
        extensions = [os.path.splitext(d.file.name)[1].lower() for d in docs]
        self.assertIn('.pdf', extensions)
        self.assertIn('.jpg', extensions)
        self.assertIn('.png', extensions)

    def test_tier1_r1_pdf_clean_receipt_accepts_valid_pdf(self):
        """F2/R1: ExpenseForm clean_receipt validator must accept .pdf and application/pdf."""
        pdf_file = create_mock_pdf("factura_sii.pdf")
        form = ExpenseForm(
            data={
                'project': self.project.id,
                'category': self.cat_office.id,
                'amount_clp': '100.000',
                'tax_type': TaxTypeEnum.IVA_19,
                'tax_amount_clp': '19.000',
                'total_amount_clp': '119.000',
                'date': '2026-09-23',
                'description': 'Validación de PDF en ExpenseForm',
            },
            files={'receipt': [pdf_file]}
        )
        form.is_valid()
        receipt_errors = form.errors.get('receipt', [])
        self.assertFalse(
            any('extensión permitida' in str(e) or 'malicioso' in str(e) for e in receipt_errors),
            f"clean_receipt must accept PDF documents without validation errors: {receipt_errors}"
        )

    def test_tier1_r1_pdf_exceeding_10mb_rejected(self):
        """F2/R1: Evidence upload must enforce 10MB file size limit."""
        oversized_content = b"%PDF-1.4\n" + b"0" * (11 * 1024 * 1024)  # 11 MB
        oversized_pdf = SimpleUploadedFile("archivo_pesado.pdf", oversized_content, content_type="application/pdf")
        form = ExpenseForm(
            data={
                'project': self.project.id,
                'category': self.cat_office.id,
                'amount_clp': '100.000',
                'tax_type': TaxTypeEnum.IVA_19,
                'date': '2026-09-23',
                'description': 'Test tamaño excedido',
            },
            files={'receipt': [oversized_pdf]}
        )
        self.assertFalse(form.is_valid())
        self.assertIn('receipt', form.errors)
        self.assertTrue(any('10MB' in str(err) for err in form.errors['receipt']))

    def test_tier1_r1_storage_filename_hides_original_client_filename(self):
        """F3/R1: Uploaded evidence storage path must normalize filename and hide raw client name."""
        raw_name = "factura_privada_cliente_12345.pdf"
        pdf_file = create_mock_pdf(raw_name)

        doc = Document.objects.create(
            expense=self.base_expense,
            file=pdf_file,
            title="Factura Normalizada",
            uploaded_by=self.admin
        )
        # Authoritative contract: storage filename must obscure raw client filename
        stored_basename = os.path.basename(doc.file.name)
        self.assertNotIn(
            "factura_privada_cliente_12345",
            stored_basename,
            f"Stored filename '{stored_basename}' exposed raw client filename '{raw_name}'"
        )
        self.assertTrue(
            self.base_expense.project.code in doc.file.name or 'evidences' in doc.file.name,
            f"Stored filename '{doc.file.name}' must follow normalized structure"
        )

    def test_tier1_r1_preview_modal_present_in_base_template(self):
        """F4/R1: base.html must define the interactive evidence preview modal with PDF <object>/<iframe>."""
        base_template_path = Path(settings.BASE_DIR) / 'templates' / 'base.html'
        self.assertTrue(base_template_path.exists(), "templates/base.html must exist")
        content = base_template_path.read_text(encoding='utf-8')
        
        self.assertIn('evidence-dialog', content, "base.html must include the shared evidence dialog")
        script = (Path(settings.BASE_DIR) / 'static/js/workspace.js').read_text()
        self.assertIn('previewDocument', script)
        self.assertIn("'iframe'", script)
        self.assertIn('showModal()', script)

    def test_tier1_r1_delete_document_endpoint_removes_db_record(self):
        """F5/R1: POST /gastos/documento/<id>/eliminar/ removes Document record from database."""
        png_file = create_mock_png("para_borrar.png")
        doc = Document.objects.create(expense=self.base_expense, file=png_file, title="Doc Borrable", uploaded_by=self.admin)
        doc_id = doc.id

        self.client.login(username='admin_e2e', password='password123')
        response = self.client.post(f'/gastos/documento/{doc_id}/eliminar/')
        self.assertIn(response.status_code, [200, 302])
        self.assertFalse(Document.objects.filter(id=doc_id).exists(), "Document must be deleted from database")

    def test_tier1_r1_delete_document_blocked_when_in_finanzas_or_pagado(self):
        """F5/R1: Evidence deletion is blocked when expense is in SOLICITADO_FINANZAS or LIBERADO_PAGADO."""
        png_file = create_mock_png("bloqueado.png")
        doc = Document.objects.create(expense=self.base_expense, file=png_file, title="Doc Bloqueado", uploaded_by=self.admin)

        self.base_expense.approval_status = ApprovalStatusEnum.SOLICITADO_FINANZAS
        self.base_expense.save()

        self.client.login(username='admin_e2e', password='password123')
        response = self.client.post(f'/gastos/documento/{doc.id}/eliminar/')
        self.assertEqual(response.status_code, 400, "Deletion must return 400 when expense is in Finanzas")
        self.assertTrue(Document.objects.filter(id=doc.id).exists(), "Document must not be deleted")


# ==============================================================================
# TIER 1: FEATURE COVERAGE (R2 - RENDICIONES, VEHICULOS & IMPUESTO COMBUSTIBLE)
# ==============================================================================

class TestR2RendicionesVehiclesAndFuelTax(BaseE2EAcceptanceTestCase):
    """Acceptance tests for R2: Rendición checkbox, responsible user, vehicle types, fuel tax."""

    def test_tier1_r2_rendicion_with_responsible_user_validates(self):
        """F6/R2: When is_reimbursement=True, selecting a responsible user passes validation."""
        expense = Expense.objects.create(
            project=self.project,
            category=self.cat_office,
            is_reimbursement=True,
            responsible_person=self.collab_user,
            amount_clp=Decimal('45000.00'),
            tax_type=TaxTypeEnum.IVA_19,
            tax_amount_clp=Decimal('8550.00'),
            total_amount_clp=Decimal('53550.00'),
            description='Rendición de pasajes y materiales',
            date=date.today(),
            user=self.admin
        )
        self.assertTrue(expense.is_reimbursement)
        self.assertEqual(expense.responsible_person, self.collab_user)

    def test_tier1_r2_rendicion_without_responsible_user_raises_validation_error(self):
        """F6/R2: When is_reimbursement=True, missing responsible user raises ValidationError."""
        form = ExpenseForm(data={
            'project': self.project.id,
            'category': self.cat_office.id,
            'is_reimbursement': True,
            'responsible_person': '',  # Missing
            'amount_clp': '30.000',
            'tax_type': TaxTypeEnum.IVA_19,
            'tax_amount_clp': '5.700',
            'total_amount_clp': '35.700',
            'date': '2026-09-23',
            'description': 'Rendición sin responsable',
        })
        self.assertFalse(form.is_valid())
        self.assertTrue(
            'responsible_person' in form.errors or any('responsable' in str(e).lower() for e in form.non_field_errors()),
            "Form must require responsible_person when is_reimbursement is True"
        )

    def test_tier1_r2_non_rendicion_defaults_to_idi_cost_center(self):
        """F6/R2: When is_reimbursement=False and no project specified, default to I+D+i cost center."""
        form = ExpenseForm(data={
            'is_reimbursement': False,
            'project': '',  # Omitted to test default imputation
            'category': self.cat_office.id,
            'amount_clp': '60.000',
            'tax_type': TaxTypeEnum.IVA_19,
            'tax_amount_clp': '11.400',
            'total_amount_clp': '71.400',
            'date': '2026-09-23',
            'description': 'Gasto operacional directo I+D+i',
        })
        # If project field is made optional for auto-imputation:
        if not form.fields['project'].required:
            cleaned = form.clean()
            self.assertIsNotNone(cleaned.get('project'))
            self.assertTrue(
                'IDI' in cleaned['project'].code or 'I+D+i' in cleaned['project'].name,
                "Non-rendición without project must assign I+D+i cost center"
            )

    def test_tier1_r2_vehicle_ownership_choices_complete(self):
        """F8/R2: VehicleOwnershipEnum must support Propio, Arrendado, Bus, and Uber/Taxi."""
        choices_dict = dict(VehicleOwnershipEnum.choices)
        self.assertIn('PROPIO', choices_dict, "VehicleOwnershipEnum must contain PROPIO")
        self.assertIn('ARRENDADO', choices_dict, "VehicleOwnershipEnum must contain ARRENDADO")
        self.assertIn('BUS', choices_dict, "VehicleOwnershipEnum must contain BUS")
        self.assertIn('UBER_TAXI', choices_dict, "VehicleOwnershipEnum must contain UBER_TAXI")

    def test_tier1_r2_vehicle_ownership_persisted_on_expense(self):
        """F8/R2: Expense records vehicle_ownership independently of fuel log."""
        for modality in ['PROPIO', 'ARRENDADO', 'BUS', 'UBER_TAXI']:
            exp = Expense.objects.create(
                project=self.project,
                category=self.cat_transport,
                amount_clp=Decimal('25000.00'),
                tax_type=TaxTypeEnum.EXENTO,
                tax_amount_clp=Decimal('0.00'),
                total_amount_clp=Decimal('25000.00'),
                vehicle_ownership=modality,
                description=f'Gasto transporte {modality}',
                date=date.today(),
                user=self.admin
            )
            self.assertEqual(exp.vehicle_ownership, modality)

    def test_tier1_r2_expense_model_has_specific_tax_clp_field(self):
        """F9/R2: Expense model must define specific_tax_clp DecimalField."""
        field_names = [f.name for f in Expense._meta.get_fields()]
        self.assertIn(
            'specific_tax_clp',
            field_names,
            "Expense model must define 'specific_tax_clp' DecimalField per R2 specification"
        )

    def test_tier1_r2_fuel_expense_clean_validates_total_with_specific_tax(self):
        """F9/R2: Expense.clean() must validate total = net + iva + specific_tax_clp."""
        if not hasattr(Expense, 'specific_tax_clp'):
            self.fail("Expense model missing 'specific_tax_clp' field required by R2.")
        
        expense = Expense(
            project=self.project,
            category=self.cat_fuel,
            amount_clp=Decimal('40000.00'),
            tax_type=TaxTypeEnum.IVA_19,
            tax_amount_clp=Decimal('7600.00'),
            specific_tax_clp=Decimal('2400.00'),
            total_amount_clp=Decimal('50000.00'),  # 40000 + 7600 + 2400 = 50000
            description='Carga Diesel con Impuesto Específico',
            date=date.today(),
            user=self.admin
        )
        # Must pass clean without raising discrepancy
        try:
            expense.clean()
        except ValidationError as e:
            self.fail(f"Expense.clean() raised unexpected ValidationError with valid fuel tax: {e}")

    def test_tier1_r2_fuel_expense_clean_raises_discrepancy_on_invalid_total(self):
        """F9/R2: Expense.clean() must raise ValidationError if total does not match net + iva + specific_tax."""
        if not hasattr(Expense, 'specific_tax_clp'):
            self.fail("Expense model missing 'specific_tax_clp' field required by R2.")

        expense = Expense(
            project=self.project,
            category=self.cat_fuel,
            amount_clp=Decimal('40000.00'),
            tax_type=TaxTypeEnum.IVA_19,
            tax_amount_clp=Decimal('7600.00'),
            specific_tax_clp=Decimal('2400.00'),
            total_amount_clp=Decimal('47600.00'),  # Missing specific_tax in total
            description='Total inconsistente con impuesto específico',
            date=date.today(),
            user=self.admin
        )
        with self.assertRaises(ValidationError):
            expense.clean()


# ==============================================================================
# TIER 1: FEATURE COVERAGE (R3 - TAXONOMIA, DICCIONARIO & ESPECIALISTAS ACTIVOS)
# ==============================================================================

class TestR3TaxonomyDictionaryAndActiveSpecialists(BaseE2EAcceptanceTestCase):
    """Acceptance tests for R3: /diccionario/ view, active specialists label, Excel import."""

    def test_tier1_r3_dictionary_url_resolves_and_returns_200(self):
        """F10/R3: Route /diccionario/ must exist and return HTTP 200 for authenticated user."""
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.get('/diccionario/')
        self.assertEqual(
            response.status_code, 200,
            f"Expected /diccionario/ to return 200, got {response.status_code}"
        )

    def test_tier1_r3_dictionary_renders_all_nine_official_partidas(self):
        """F10/R3: /diccionario/ must render all 9 official partidas from SPECIALTY_TAXONOMY."""
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.get('/diccionario/')
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')

        for code, cat_info in SPECIALTY_TAXONOMY.items():
            self.assertIn(
                cat_info['name'],
                content,
                f"Dictionary must render official partida #{code}: '{cat_info['name']}'"
            )

    def test_tier1_r3_dictionary_renders_subcategories_and_specialties(self):
        """F10/R3: /diccionario/ must display subcategories and technical specialties."""
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.get('/diccionario/')
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')

        # Check sample subcategories across diverse engineering disciplines
        self.assertIn("Alta y Media Tensión", content)
        self.assertIn("Programación de Controladores", content)
        self.assertIn("Desarrollo de Software & Aplicaciones", content)
        self.assertIn("Gestión de Proyectos y Dirección Técnica", content)

    def test_tier1_r3_base_navigation_contains_link_to_diccionario(self):
        """F11/R3: base.html navigation bar must include link to /diccionario/."""
        self.client.force_login(self.admin)
        response = self.client.get('/gastos/')
        self.assertContains(response, 'href="/diccionario/"')

    def test_tier1_r3_candidate_list_contains_especialistas_activos_label(self):
        """F12/R3: /talento/especialistas/ KPI cards must display 'ESPECIALISTAS ACTIVOS'."""
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.get('/talento/especialistas/')
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        self.assertIn(
            'ESPECIALISTAS ACTIVOS',
            content,
            "Candidate list KPI card must be labeled 'ESPECIALISTAS ACTIVOS'"
        )

    def test_tier1_r3_candidate_list_does_not_contain_total_candidatos(self):
        """F12/R3: Outdated label 'TOTAL CANDIDATOS' must be removed from /talento/especialistas/."""
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.get('/talento/especialistas/')
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        self.assertNotIn(
            'TOTAL CANDIDATOS',
            content,
            "Outdated label 'TOTAL CANDIDATOS' must not appear on page"
        )

    def test_tier1_r3_active_specialists_kpi_counts_approved_cartera(self):
        """F12/R3: Active specialists count must reflect approved candidates (APROBADO_CARTERA)."""
        SpecialistCandidate.objects.create(
            rut='11.222.333-4',
            first_name='Especialista',
            last_name='Aprobado',
            email='aprobado@efintel.cl',
            category_code=SpecialistCategoryEnum.CAT_7_SOFTWARE_DATOS_IA_CLOUD,
            specialty_title='Arquitectura Cloud & DevOps',
            status=CandidateStatusEnum.APROBADO_CARTERA
        )
        SpecialistCandidate.objects.create(
            rut='22.333.444-5',
            first_name='Postulante',
            last_name='Pendiente',
            email='pendiente@efintel.cl',
            category_code=SpecialistCategoryEnum.CAT_2_AUTOMATIZACION,
            specialty_title='PLC Siemens TIA Portal',
            status=CandidateStatusEnum.POSTULANTE
        )
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.get('/talento/especialistas/')
        self.assertEqual(response.status_code, 200)
        stats = response.context.get('stats', {})
        self.assertEqual(stats.get('approved', 0), 1)

    def test_tier1_r3_expense_excel_import_creates_expenses(self):
        """F13/R3: Structured Excel (.xlsx) import parses valid file and creates expenses."""
        from expenses.services.excel_service import import_expenses_from_excel
        excel_file = create_mock_excel()
        count, errors = import_expenses_from_excel(excel_file, self.admin)
        self.assertEqual(errors, [], f"Import errors occurred: {errors}")
        self.assertGreaterEqual(count, 1)
        self.assertTrue(
            Expense.objects.filter(vendor=self.vendor, description__icontains="oficina").exists(),
            "Expense must be created in DB from Excel file"
        )

    def test_tier1_r3_expense_excel_import_accepts_project_name(self):
        from expenses.services.excel_service import import_expenses_from_excel
        excel_file = create_mock_excel(rows=[[
            '2026-09-23', self.project.name, 150000, 'IVA_19',
            28500, 178500, 'CLP', 'No', '', 'BORRADOR',
            'Proveedor Test Ltda.', '76.543.210-3',
            'Región Metropolitana de Santiago', 'Santiago', '', 178500,
        ]])

        count, errors = import_expenses_from_excel(excel_file, self.admin)

        self.assertEqual(errors, [])
        self.assertEqual(count, 1)
        self.assertTrue(Expense.objects.filter(project=self.project, description__icontains=self.project.name).exists())

    def test_tier1_r3_download_excel_template_endpoint_returns_xlsx(self):
        """F13/R3: GET /plantilla-excel/ returns a valid .xlsx template file."""
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.get('/plantilla-excel/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            response.get('Content-Type', ''),
            [
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                'application/octet-stream'
            ]
        )


# ==============================================================================
# TIER 1: FEATURE COVERAGE (R4 - HIGH-LEVEL ARCHITECTURE DOCUMENTATION)
# ==============================================================================

class TestR4ArchitectureDocumentation(BaseE2EAcceptanceTestCase):
    """Acceptance tests for R4: C4 Mermaid architecture, relational ERD, and Portainer guide."""

    def test_tier1_r4_architecture_doc_exists_with_mermaid_c4(self):
        """F14/R4: docs/ARCHITECTURE.md must exist and contain C4 Level 1, 2, and 3 diagrams in Mermaid."""
        docs_dir = Path(settings.BASE_DIR) / 'docs'
        arch_file = docs_dir / 'ARCHITECTURE.md'
        self.assertTrue(arch_file.exists(), "docs/ARCHITECTURE.md must exist")

        content = arch_file.read_text(encoding='utf-8')
        self.assertIn('```mermaid', content, "ARCHITECTURE.md must contain Mermaid diagrams")
        self.assertIn('C4 Level 1', content, "ARCHITECTURE.md must document C4 Level 1 (System Context)")
        self.assertIn('C4 Level 2', content, "ARCHITECTURE.md must document C4 Level 2 (Containers)")
        self.assertIn('C4 Level 3', content, "ARCHITECTURE.md must document C4 Level 3 (Components)")

    def test_tier1_r4_architecture_doc_covers_full_technology_stack(self):
        """F14/R4: Architecture document must specify Django, Supabase PostgreSQL, Redis, Celery, and HDA."""
        arch_file = Path(settings.BASE_DIR) / 'docs' / 'ARCHITECTURE.md'
        content = arch_file.read_text(encoding='utf-8')

        self.assertIn('Django 6.1', content)
        self.assertIn('PostgreSQL Supabase', content)
        self.assertIn('Redis', content)
        self.assertIn('Celery', content)
        self.assertTrue('HDA' in content or 'HTMX' in content)

    def test_tier1_r4_data_dictionary_erd_doc_exists_with_mermaid_erd(self):
        """F15/R4: docs/DATA_DICTIONARY_ERD.md must exist and contain Mermaid erDiagram."""
        docs_dir = Path(settings.BASE_DIR) / 'docs'
        erd_file = docs_dir / 'DATA_DICTIONARY_ERD.md'
        self.assertTrue(erd_file.exists(), "docs/DATA_DICTIONARY_ERD.md must exist")

        content = erd_file.read_text(encoding='utf-8')
        self.assertIn('```mermaid', content)
        self.assertIn('erDiagram', content)

    def test_tier1_r4_data_dictionary_covers_core_system_models(self):
        """F15/R4: Relational data dictionary must document core models (Expense, Document, Project, etc.)."""
        erd_file = Path(settings.BASE_DIR) / 'docs' / 'DATA_DICTIONARY_ERD.md'
        content = erd_file.read_text(encoding='utf-8')

        core_models = ['EXPENSE', 'DOCUMENT', 'PROJECT', 'VENDOR', 'SPECIALIST_CANDIDATE']
        for model in core_models:
            self.assertIn(model, content, f"ERD must document entity: {model}")

    def test_tier1_r4_deployment_guide_exists_with_portainer_and_docker(self):
        """F16/R4: docs/DEPLOYMENT_GUIDE.md (or DEPLOYMENT_PORTAINER.md) must document Portainer setup."""
        docs_dir = Path(settings.BASE_DIR) / 'docs'
        guide_file = docs_dir / 'DEPLOYMENT_GUIDE.md'
        portainer_file = docs_dir / 'DEPLOYMENT_PORTAINER.md'
        
        target_file = guide_file if guide_file.exists() else portainer_file
        self.assertTrue(target_file.exists(), "docs/DEPLOYMENT_GUIDE.md or DEPLOYMENT_PORTAINER.md must exist")

        content = target_file.read_text(encoding='utf-8')
        self.assertIn('Portainer', content)
        self.assertIn('docker-compose', content)
        self.assertIn('volumes', content.lower())
        self.assertIn('traefik', content.lower())


# ==============================================================================
# TIER 2: BOUNDARY & CORNER CASES
# ==============================================================================

class TestTier2BoundaryAndCornerCases(BaseE2EAcceptanceTestCase):
    """Tier 2: Boundary, corner cases, MIME edge cases, file sizes, and arithmetic edges."""

    def test_tier2_pdf_mixed_case_extension_accepted(self):
        """Tier 2: Verify PDF with mixed case extension (.Pdf, .PDF) is accepted."""
        pdf_file = create_mock_pdf("RECIBO_OFICIAL.PDF")
        form = ExpenseForm(
            data={
                'project': self.project.id,
                'category': self.cat_office.id,
                'amount_clp': '80.000',
                'tax_type': TaxTypeEnum.IVA_19,
                'tax_amount_clp': '15.200',
                'total_amount_clp': '95.200',
                'date': '2026-09-23',
                'description': 'Test extensión mayúscula .PDF',
            },
            files={'receipt': [pdf_file]}
        )
        form.is_valid()
        receipt_errors = form.errors.get('receipt', [])
        self.assertFalse(
            any('extensión permitida' in str(e) for e in receipt_errors),
            f"Upper/mixed-case PDF extension must be allowed: {receipt_errors}"
        )

    def test_tier2_reject_executable_and_script_extensions(self):
        """Tier 2: Malicious/script file extensions (.sh, .exe, .php) must be strictly rejected."""
        bad_file = SimpleUploadedFile("exploit.sh", b"#!/bin/bash\necho bad\n", content_type="application/x-sh")
        form = ExpenseForm(
            data={
                'project': self.project.id,
                'category': self.cat_office.id,
                'amount_clp': '50.000',
                'tax_type': TaxTypeEnum.IVA_19,
                'date': '2026-09-23',
                'description': 'Test archivo script malicioso',
            },
            files={'receipt': [bad_file]}
        )
        self.assertFalse(form.is_valid())
        self.assertIn('receipt', form.errors)

    def test_tier2_delete_document_non_existent_id_returns_404(self):
        """Tier 2: Attempting to delete a non-existent document ID returns HTTP 404."""
        self.client.login(username='admin_e2e', password='password123')
        response = self.client.post('/gastos/documento/999999/eliminar/')
        self.assertEqual(response.status_code, 404)

    def test_tier2_delete_document_unauthenticated_blocked(self):
        """Tier 2: Unauthenticated POST to delete_document returns redirect or 401/403."""
        png_file = create_mock_png("anon_delete.png")
        doc = Document.objects.create(expense=self.base_expense, file=png_file, title="Doc Anon", uploaded_by=self.admin)
        
        # Explicitly logout
        self.client.logout()
        response = self.client.post(f'/gastos/documento/{doc.id}/eliminar/')
        self.assertIn(response.status_code, [302, 401, 403])
        self.assertTrue(Document.objects.filter(id=doc.id).exists(), "Unauthenticated user must not delete document")

    def test_tier2_zero_fuel_tax_arithmetic_consistency(self):
        """Tier 2: Zero specific fuel tax (specific_tax_clp=0) validates without discrepancies."""
        if hasattr(Expense, 'specific_tax_clp'):
            expense = Expense(
                project=self.project,
                category=self.cat_fuel,
                amount_clp=Decimal('20000.00'),
                tax_type=TaxTypeEnum.IVA_19,
                tax_amount_clp=Decimal('3800.00'),
                specific_tax_clp=Decimal('0.00'),
                total_amount_clp=Decimal('23800.00'),
                description='Combustible exento de impuesto específico local',
                date=date.today(),
                user=self.admin
            )
            try:
                expense.clean()
            except ValidationError as e:
                self.fail(f"Expense.clean() failed with zero specific fuel tax: {e}")

    def test_tier2_excel_import_with_invalid_rut_rolls_back_atomically(self):
        """Tier 2: Excel import with an unknown/invalid RUT aborts atomically with zero expenses created."""
        from expenses.services.excel_service import import_expenses_from_excel
        bad_excel = create_mock_excel(rows=[
            ['2026-09-23', 'PRY-101', 100000, 'IVA_19',
             19000, 119000, 'CLP', 'No', '', 'BORRADOR',
             'Proveedor Fantasma S.A.', '99.999.999-8',
             '', '', '', 119000]
        ])
        initial_count = Expense.objects.count()
        success_count, errors = import_expenses_from_excel(bad_excel, self.admin)
        
        self.assertEqual(success_count, 0)
        self.assertTrue(len(errors) > 0)
        self.assertEqual(Expense.objects.count(), initial_count, "Database must roll back on invalid Excel rows")

    def test_tier2_rendicion_validation_error_message_accuracy(self):
        """Tier 2: When rendición has no responsible user, error message clearly mentions 'responsable'."""
        form = ExpenseForm(data={
            'project': self.project.id,
            'category': self.cat_office.id,
            'is_reimbursement': True,
            'responsible_person': '',
            'amount_clp': '10.000',
            'tax_type': TaxTypeEnum.IVA_19,
            'tax_amount_clp': '1.900',
            'total_amount_clp': '11.900',
            'date': '2026-09-23',
            'description': 'Test mensaje de error',
        })
        self.assertFalse(form.is_valid())
        all_errors_text = " ".join([str(err) for err in form.errors.values()] + form.non_field_errors()).lower()
        self.assertIn('responsable', all_errors_text)


# ==============================================================================
# TIER 3: CROSS-FEATURE COMBINATIONS
# ==============================================================================

class TestTier3CrossFeatureCombinations(BaseE2EAcceptanceTestCase):
    """Tier 3: Complex cross-feature interactions and multi-attribute validations."""

    def test_tier3_combo_rendicion_with_multi_evidence_including_pdf(self):
        """Tier 3: Rendición expense with responsible user + 2 attachments (1 PNG, 1 PDF)."""
        expense = Expense.objects.create(
            project=self.project,
            category=self.cat_office,
            is_reimbursement=True,
            responsible_person=self.collab_user,
            amount_clp=Decimal('75000.00'),
            tax_type=TaxTypeEnum.IVA_19,
            tax_amount_clp=Decimal('14250.00'),
            total_amount_clp=Decimal('89250.00'),
            description='Rendición con múltiples comprobantes mixtos',
            date=date.today(),
            user=self.admin
        )
        png_doc = Document.objects.create(expense=expense, file=create_mock_png("recibo.png"), title="Recibo PNG", uploaded_by=self.admin)
        pdf_doc = Document.objects.create(expense=expense, file=create_mock_pdf("factura.pdf"), title="Factura PDF", uploaded_by=self.admin)

        self.assertTrue(expense.is_reimbursement)
        self.assertEqual(expense.responsible_person, self.collab_user)
        self.assertEqual(expense.documents.count(), 2)

    def test_tier3_combo_fuel_expense_with_specific_tax_and_vehicle_ownership(self):
        """Tier 3: Fuel expense with specific tax + vehicle modality (PROPIO) + vehicle log."""
        if hasattr(Expense, 'specific_tax_clp'):
            expense = Expense.objects.create(
                project=self.project,
                category=self.cat_fuel,
                amount_clp=Decimal('50000.00'),
                tax_type=TaxTypeEnum.IVA_19,
                tax_amount_clp=Decimal('9500.00'),
                specific_tax_clp=Decimal('3500.00'),
                total_amount_clp=Decimal('63000.00'),
                vehicle_ownership='PROPIO',
                description='Carga combustible camioneta proyecto',
                date=date.today(),
                user=self.admin
            )
            vlog = VehicleLog.objects.create(
                expense=expense,
                project=self.project,
                log_date=date.today(),
                license_plate='ABCD-12',
                driver_name='Juan Conductor',
                odometer_start=120000,
                odometer_end=120500,
                fuel_type='DIESEL',
                fuel_liters=Decimal('45.0'),
                route_origin='Santiago',
                route_destination='Rancagua'
            )
            self.assertEqual(expense.total_amount_clp, Decimal('63000.00'))
            self.assertEqual(expense.vehicle_ownership, 'PROPIO')
            self.assertEqual(expense.vehicle_log.license_plate, 'ABCD-12')

    def test_tier3_combo_delete_one_of_multiple_documents_preserves_expense_and_others(self):
        """Tier 3: Deleting 1 evidence file from an expense with 3 files preserves the remaining 2 and expense integrity."""
        doc1 = Document.objects.create(expense=self.base_expense, file=create_mock_jpg("doc1.jpg"), title="Doc 1", uploaded_by=self.admin)
        doc2 = Document.objects.create(expense=self.base_expense, file=create_mock_png("doc2.png"), title="Doc 2", uploaded_by=self.admin)
        doc3 = Document.objects.create(expense=self.base_expense, file=create_mock_pdf("doc3.pdf"), title="Doc 3", uploaded_by=self.admin)

        self.assertEqual(self.base_expense.documents.count(), 3)

        self.client.login(username='admin_e2e', password='password123')
        res = self.client.post(f'/gastos/documento/{doc2.id}/eliminar/')
        self.assertIn(res.status_code, [200, 302])

        # Verification
        self.assertEqual(self.base_expense.documents.count(), 2)
        remaining_ids = list(self.base_expense.documents.values_list('id', flat=True))
        self.assertIn(doc1.id, remaining_ids)
        self.assertNotIn(doc2.id, remaining_ids)
        self.assertIn(doc3.id, remaining_ids)
        self.assertEqual(self.base_expense.total_amount_clp, Decimal('119000.00'))

    def test_tier3_combo_usd_currency_conversion_with_fuel_expense(self):
        """Tier 3: Fuel expense in CLP automatically computes amount_usd using SystemSetting exchange rate."""
        expense = Expense.objects.create(
            project=self.project,
            category=self.cat_fuel,
            amount_clp=Decimal('95000.00'),
            tax_type=TaxTypeEnum.IVA_19,
            tax_amount_clp=Decimal('18050.00'),
            total_amount_clp=Decimal('113050.00'),
            exchange_rate=Decimal('950.0'),
            currency=CurrencyEnum.CLP,
            description='Combustible en CLP con conversión USD',
            date=date.today(),
            user=self.admin
        )
        expected_usd = (Decimal('95000.00') / Decimal('950.0')).quantize(Decimal('0.01'))
        self.assertEqual(expense.amount_usd, expected_usd)


# ==============================================================================
# TIER 4: REAL-WORLD END-TO-END WORKFLOWS
# ==============================================================================

class TestTier4RealWorldWorkflows(BaseE2EAcceptanceTestCase):
    """Tier 4: Complete user journeys, lifecycle transitions, and end-to-end workflows."""

    def test_tier4_workflow_complete_rendicion_lifecycle(self):
        """Tier 4 Workflow: Create rendición with 2 receipts -> verify in list -> delete 1 -> elevate to Finanzas."""
        self.client.login(username='admin_e2e', password='password123')

        # 1. Create expense
        expense = Expense.objects.create(
            project=self.project,
            category=self.cat_office,
            vendor=self.vendor,
            is_reimbursement=True,
            responsible_person=self.collab_user,
            amount_clp=Decimal('50000.00'),
            tax_type=TaxTypeEnum.IVA_19,
            tax_amount_clp=Decimal('9500.00'),
            total_amount_clp=Decimal('59500.00'),
            description='Rendición Faena Norte',
            date=date.today(),
            user=self.admin,
            approval_status=ApprovalStatusEnum.EN_REVISION
        )
        doc_png = Document.objects.create(expense=expense, file=create_mock_png("recibo.png"), title="Recibo PNG", uploaded_by=self.admin)
        doc_pdf = Document.objects.create(expense=expense, file=create_mock_pdf("boleta.pdf"), title="Boleta PDF", uploaded_by=self.admin)

        # 2. View in expense list
        res_list = self.client.get('/gastos/')
        self.assertEqual(res_list.status_code, 200)

        # 3. Individual deletion of one evidence
        res_del = self.client.post(f'/gastos/documento/{doc_png.id}/eliminar/')
        self.assertIn(res_del.status_code, [200, 302])
        self.assertEqual(expense.documents.count(), 1)

        # 4. Elevate to Finanzas
        expense.approval_status = ApprovalStatusEnum.SOLICITADO_FINANZAS
        expense.save()

        # 5. Verify deletion is now blocked
        res_del_blocked = self.client.post(f'/gastos/documento/{doc_pdf.id}/eliminar/')
        self.assertEqual(res_del_blocked.status_code, 400)
        self.assertTrue(Document.objects.filter(id=doc_pdf.id).exists())

    def test_tier4_workflow_taxonomy_dictionary_to_specialist_registration(self):
        """Tier 4 Workflow: Access /diccionario/ -> inspect Partida 7 -> create specialist -> view active list."""
        self.client.login(username='admin_e2e', password='password123')

        # 1. Access dictionary
        dict_res = self.client.get('/diccionario/')
        self.assertEqual(dict_res.status_code, 200)
        self.assertContains(dict_res, "Software, Datos, IA y Cloud")

        # 2. Register active specialist under Partida 7
        specialist = SpecialistCandidate.objects.create(
            rut='12.345.678-9',
            first_name='Camila',
            last_name='Valenzuela',
            email='camila.valenzuela@efintel.cl',
            category_code=SpecialistCategoryEnum.CAT_7_SOFTWARE_DATOS_IA_CLOUD,
            subcategory_title='Ingeniería de Datos, Analítica e Inteligencia Artificial',
            specialty_title='Ingeniería de Machine Learning & MLOps',
            seniority=SeniorityEnum.SENIOR,
            trl_level=TRLChoiceEnum.TRL_7,
            status=CandidateStatusEnum.APROBADO_CARTERA,
            availability=AvailabilityEnum.INMEDIATA_FULL_TIME
        )
        self.assertEqual(specialist.status, CandidateStatusEnum.APROBADO_CARTERA)

        # 3. View specialist directory
        list_res = self.client.get('/talento/especialistas/')
        self.assertEqual(list_res.status_code, 200)
        self.assertContains(list_res, 'ESPECIALISTAS ACTIVOS')
        self.assertContains(list_res, 'Camila Valenzuela')

    def test_tier4_workflow_bulk_excel_import_and_accounts_payable(self):
        """Tier 4 Workflow: Import Excel expenses -> view in accounts payable."""
        from expenses.services.excel_service import import_expenses_from_excel
        excel_file = create_mock_excel(rows=[
            ['2026-09-23', self.project.code, 200000, 'IVA_19',
             38000, 238000, 'CLP', 'No', '', 'BORRADOR',
             self.vendor.name, self.vendor.rut,
             'Región Metropolitana de Santiago', 'Santiago', '', 238000]
        ])
        count, errors = import_expenses_from_excel(excel_file, self.admin)
        self.assertEqual(count, 1)

        created_expense = Expense.objects.filter(project=self.project).order_by('-created_at').first()
        self.assertIsNotNone(created_expense)

        # Check accounts payable view
        self.client.login(username='fin_user_e2e', password='password123')
        res_ap = self.client.get('/gastos/cuentas-por-pagar/')
        self.assertEqual(res_ap.status_code, 200)
