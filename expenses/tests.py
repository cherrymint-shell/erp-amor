from django.test import TestCase, Client
from django.contrib.auth.models import User, Group
from decimal import Decimal
from datetime import date
import os
from django.core.files.uploadedfile import SimpleUploadedFile
from expenses.models import (
    Expense, Project, Category, SystemSetting, Vendor, ProjectPhase, 
    ProjectStatusEnum, TaxTypeEnum, ExpenseTypeEnum, VehicleLog,
    Document, expense_evidence_path, ApprovalStatusEnum
)
from expenses.forms import ExpenseForm
from expenses.services.sii import SIIService
from talent.models import SpecialistCategoryEnum, SpecialistCandidate
from procurement.models import ItemCatalog, Category as ProcurementCategory

class ERPRequirementsTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser('admin_user', 'admin@efintel.cl', 'password123')
        self.pm_group, _ = Group.objects.get_or_create(name='Director de Proyecto')
        self.pm_user = User.objects.create_user('pm_user', 'pm@efintel.cl', 'password123')
        self.pm_user.groups.add(self.pm_group)
        
        self.setting = SystemSetting.objects.create(id=1, usd_exchange_rate=950.0, iva_rate=19.00)
        
        self.category_combustible = Category.objects.create(code='3101', name='Combustibles / Bencina')
        self.category_office = Category.objects.create(code='2301', name='Arriendo de Oficinas y Espacios de Trabajo')
        self.category_courses = Category.objects.create(code='4201', name='Cursos, Capacitación y Certificaciones Técnicas para Especialistas')
        self.category_ai = Category.objects.create(code='7000', name='Software, Datos, Inteligencia Artificial y Cloud')

        self.project_idi = Project.objects.create(
            code='CC-IDI-01',
            name='Centro I+D+i Central',
            assigned_budget_clp=10000000,
            payment_method='Mensual',
            total_income_clp=15000000,
            type=ExpenseTypeEnum.COSTO_DIRECTO,
            status=ProjectStatusEnum.ACTIVO,
            manager=self.pm_user
        )

    def test_req_1_and_5_dynamic_iva_and_settings(self):
        """Test Requerimiento 1 (No global_budget in dashboard) & Requerimiento 5 (Dynamic IVA)."""
        self.client.login(username='admin_user', password='password123')
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('PRESUPUESTO GENERAL I+D+i', response.content.decode())

        # Test Dynamic IVA (Change to 21%)
        self.setting.iva_rate = Decimal('21.00')
        self.setting.save()
        calc = SIIService.calculate_taxes(Decimal('100000'), 'IVA_19')
        self.assertEqual(calc['tax_amount'], Decimal('21000'))
        self.assertEqual(calc['total_amount'], Decimal('121000'))

    def test_req_2_exact_project_count(self):
        """Test Requerimiento 2: Exact project count by status."""
        portfolio = Project.objects.create(code='PORT-01', name='Portafolio Minería')
        program = Project.objects.create(code='PROG-01', name='Programa Automatización', parent=portfolio)
        self.project_idi.parent = program
        self.project_idi.save()

        Project.objects.create(code='PROY-P1', name='Pausado', status=ProjectStatusEnum.PAUSADA, parent=program)
        Project.objects.create(code='PROY-T1', name='Terminado', status=ProjectStatusEnum.TERMINADO, parent=program)
        Project.objects.create(code='PROY-D1', name='Borrador', status=ProjectStatusEnum.BORRADOR, parent=program)

        self.client.login(username='admin_user', password='password123')
        res = self.client.get('/proyectos/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['project_count_active'], 1)
        self.assertEqual(res.context['project_count_paused'], 1)
        self.assertEqual(res.context['project_count_completed'], 1)
        self.assertEqual(res.context['project_count_draft'], 1)
        self.assertEqual(res.context['project_count_total'], 4)

    def test_req_4_sii_integration(self):
        """Test Requerimiento 4: SII API service and taxpayer info query."""
        is_valid, formatted = SIIService.validate_rut('76543210-3')
        self.assertTrue(is_valid)
        self.assertEqual(formatted, '76.543.210-3')

        info = SIIService.get_taxpayer_info('76.543.210-3')
        self.assertTrue(info['valid'])
        self.assertEqual(info['rut'], '76.543.210-3')

    def test_req_6_vendor_draft_mitigation(self):
        """Test Requerimiento 6: Vendor registration error mitigation and draft in session."""
        self.client.login(username='admin_user', password='password123')
        # Submit invalid vendor form (RUT invalid - fails Modulo 11 check)
        response = self.client.post('/gestion/proveedores/nuevo/', {
            'rut': '12345678-0',
            'name': 'Vendor Test Draft',
            'payment_terms': 30
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('vendor_draft', self.client.session)

    def test_req_7_is_reimbursement_logic(self):
        """Test Requerimiento 7: Erogación rendición vs centro I+D+i."""
        expense = Expense.objects.create(
            project=self.project_idi,
            category=self.category_office,
            is_reimbursement=False,
            amount_clp=50000,
            date=date.today(),
            description='Gasto I+D+i directo',
            user=self.admin
        )
        self.assertFalse(expense.is_reimbursement)

        # Reimbursement expense
        expense_reimb = Expense.objects.create(
            project=self.project_idi,
            category=self.category_office,
            is_reimbursement=True,
            responsible_person=self.pm_user,
            amount_clp=30000,
            date=date.today(),
            description='Rendición de pasajes',
            user=self.admin
        )
        self.assertTrue(expense_reimb.is_reimbursement)
        self.assertEqual(expense_reimb.responsible_person, self.pm_user)

    def test_req_8_9_10_project_detail_and_phase_balances(self):
        """Test Requerimiento 8, 9, 10: Project detail, progressive creation, and phase balances (+ / -)."""
        phase1 = ProjectPhase.objects.create(
            project=self.project_idi,
            phase_number=1,
            name='Fase 1: Prototipado',
            planned_amount_clp=5000000,
            income_amount_clp=6000000,
            expense_amount_clp=2000000
        )
        self.assertEqual(phase1.balance_clp, Decimal('4000000')) # Positive balance +$4.000.000

        phase2 = ProjectPhase.objects.create(
            project=self.project_idi,
            phase_number=2,
            name='Fase 2: Pruebas Terreno',
            planned_amount_clp=3000000,
            income_amount_clp=1000000,
            expense_amount_clp=2500000
        )
        self.assertEqual(phase2.balance_clp, Decimal('-1500000')) # Negative balance -$1.500.000

        self.client.login(username='admin_user', password='password123')
        res = self.client.get(f'/proyectos/{self.project_idi.id}/')
        self.assertEqual(res.status_code, 200)
        self.assertIn('Fases de Pago e Hitos del Proyecto', res.content.decode())

    def test_req_11_12_13_categories_taxonomy(self):
        """Test Requerimiento 11, 12, 13: Talent category 7, Office Rental, and Specialist Courses."""
        # Req 11
        self.assertEqual(SpecialistCategoryEnum.CAT_7_SOFTWARE_DATOS_IA_CLOUD, '7')
        self.assertEqual(SpecialistCategoryEnum.CAT_7_SOFTWARE_DATOS_IA_CLOUD.label, '7. Software, Datos, IA y Cloud')
        
        # Req 12
        self.assertEqual(self.category_office.code, '2301')
        
        # Req 13
        self.assertEqual(self.category_courses.code, '4201')

    def test_req_14_vehicle_category_strict_combustible(self):
        """Test Requerimiento 14: Vehicle log applies ONLY to combustible category."""
        exp_combustible = Expense.objects.create(
            project=self.project_idi,
            category=self.category_combustible,
            amount_clp=40000,
            date=date.today(),
            description='Carga Combustible Copec',
            user=self.admin
        )
        self.assertTrue(exp_combustible.is_vehicle_category())

        exp_office = Expense.objects.create(
            project=self.project_idi,
            category=self.category_office,
            amount_clp=150000,
            date=date.today(),
            description='Pago Arriendo Oficina',
            user=self.admin
        )
        self.assertFalse(exp_office.is_vehicle_category())


class Milestone1EvidenceAndPreviewTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser('admin_m1', 'admin@m1.cl', 'password123')
        self.regular_user = User.objects.create_user('user_m1', 'user@m1.cl', 'password123')
        self.other_user = User.objects.create_user('user_other', 'other@m1.cl', 'password123')

        self.setting, _ = SystemSetting.objects.get_or_create(
            id=1,
            defaults={'usd_exchange_rate': 950.0, 'iva_rate': Decimal('19.00')}
        )

        self.portfolio = Project.objects.create(code='PORT-M1', name='Portafolio Minería')
        self.program = Project.objects.create(code='PROG-M1', name='Programa Automatización', parent=self.portfolio)
        self.cost_center = Project.objects.create(code='PRY-M1', name='Centro de Costo M1', parent=self.program)

        self.category = Category.objects.create(code='3101', name='Combustibles / Bencina')
        self.vendor = Vendor.objects.create(rut='76.543.210-3', name='Copec Chile')

        # Real header bytes for PDF and PNG
        self.pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<\n/Type /Catalog\n>>\nendobj\ntrailer\n<<\n/Root 1 0 R\n>>\n%%EOF"
        self.png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"

    def test_clean_receipt_accepts_pdf_and_images(self):
        """Test R1.1: clean_receipt allows PDF, PNG, JPG and rejects invalid extensions."""
        file_pdf = SimpleUploadedFile("recibo.pdf", self.pdf_bytes, content_type="application/pdf")
        file_png = SimpleUploadedFile("comprobante.png", self.png_bytes, content_type="image/png")
        
        form_data = {
            'project': self.cost_center.id,
            'category': self.category.id,
            'vendor': self.vendor.id,
            'amount_clp': '50.000',
            'tax_type': TaxTypeEnum.IVA_19,
            'tax_amount_clp': '9.500',
            'total_amount_clp': '59.500',
            'date': '2026-09-23',
            'description': 'Gasto de prueba con PDF y PNG'
        }
        
        # Valid files (PDF + PNG)
        form = ExpenseForm(data=form_data, files={'receipt': [file_pdf, file_png]})
        self.assertTrue(form.is_valid(), f"Form validation failed with errors: {form.errors}")

        # Invalid file (.exe)
        bad_file = SimpleUploadedFile("malware.exe", b"MZexecutabledata", content_type="application/octet-stream")
        form_bad = ExpenseForm(data=form_data, files={'receipt': [bad_file]})
        self.assertFalse(form_bad.is_valid())
        self.assertIn('receipt', form_bad.errors)

    def test_storage_naming_normalization_expense_evidence_path(self):
        """Test R1.3: Storage naming helper normalizes filename to {project_code}_{category}_{uuid}.{ext}."""
        expense = Expense.objects.create(
            project=self.cost_center,
            category=self.category,
            amount_clp=50000,
            date=date.today(),
            description='Gasto para test de naming',
            user=self.admin
        )
        doc = Document(expense=expense)
        generated_path = expense_evidence_path(doc, "Original_Client_Filename_Confidential_123.pdf")

        self.assertTrue(generated_path.startswith("evidences/"))
        self.assertTrue(generated_path.endswith(".pdf"))
        self.assertIn("PRY-M1", generated_path)
        self.assertIn("3101", generated_path)
        self.assertNotIn("Original_Client_Filename", generated_path)
        self.assertNotIn("Confidential", generated_path)

    def test_document_model_creation_and_properties(self):
        """Test R1.1 & R1.5: Document model properties is_pdf and is_image."""
        expense = Expense.objects.create(
            project=self.cost_center,
            category=self.category,
            amount_clp=60000,
            date=date.today(),
            description='Gasto propiedades de documento',
            user=self.admin
        )
        file_pdf = SimpleUploadedFile("factura.pdf", self.pdf_bytes, content_type="application/pdf")
        file_png = SimpleUploadedFile("boleta.png", self.png_bytes, content_type="image/png")

        doc_pdf = Document.objects.create(expense=expense, file=file_pdf, uploaded_by=self.admin)
        doc_png = Document.objects.create(expense=expense, file=file_png, uploaded_by=self.admin)

        self.assertTrue(doc_pdf.is_pdf)
        self.assertFalse(doc_pdf.is_image)

        self.assertTrue(doc_png.is_image)
        self.assertFalse(doc_png.is_pdf)

        # Confirm normalized storage path on saved Document
        self.assertIn("PRY-M1", doc_pdf.file.name)
        self.assertNotIn("factura.pdf", doc_pdf.file.name)

    def test_multiple_evidences_upload_via_view(self):
        """Test R1.1 & R1.2: Upload 2 or more files attached to an Expense via ExpenseCreateView."""
        self.client.login(username='admin_m1', password='password123')
        
        file1 = SimpleUploadedFile("evidence_invoice.pdf", self.pdf_bytes, content_type="application/pdf")
        file2 = SimpleUploadedFile("evidence_receipt.png", self.png_bytes, content_type="image/png")

        post_data = {
            'project': self.cost_center.id,
            'category': self.category.id,
            'vendor': self.vendor.id,
            'amount_clp': '120.000',
            'tax_type': TaxTypeEnum.IVA_19,
            'tax_amount_clp': '22.800',
            'total_amount_clp': '142.800',
            'date': '2026-09-23',
            'description': 'Múltiples evidencias subidas',
            'receipt': [file1, file2],
        }

        response = self.client.post('/gastos/nuevo/', post_data, follow=False)
        self.assertEqual(response.status_code, 302)

        created_expense = Expense.objects.filter(description='Múltiples evidencias subidas').first()
        self.assertIsNotNone(created_expense)
        self.assertEqual(created_expense.documents.count(), 2)

        docs = list(created_expense.documents.all())
        extensions = [os.path.splitext(d.file.name)[1].lower() for d in docs]
        self.assertIn('.pdf', extensions)
        self.assertIn('.png', extensions)

    def test_individual_evidence_deletion_success(self):
        """Test R1.4: Safe deletion of an individual evidence without affecting the expense record."""
        expense = Expense.objects.create(
            project=self.cost_center,
            category=self.category,
            amount_clp=80000,
            date=date.today(),
            description='Gasto para test de eliminación individual',
            user=self.admin
        )
        file1 = SimpleUploadedFile("doc1.pdf", self.pdf_bytes, content_type="application/pdf")
        file2 = SimpleUploadedFile("doc2.png", self.png_bytes, content_type="image/png")
        doc1 = Document.objects.create(expense=expense, file=file1, uploaded_by=self.admin)
        doc2 = Document.objects.create(expense=expense, file=file2, uploaded_by=self.admin)

        self.assertEqual(expense.documents.count(), 2)

        self.client.login(username='admin_m1', password='password123')
        del_response = self.client.post(f'/gastos/documento/{doc1.id}/eliminar/')
        self.assertEqual(del_response.status_code, 200)
        self.assertTrue(del_response.json().get('success'))

        # Document 1 deleted, Document 2 remains, Expense remains
        self.assertFalse(Document.objects.filter(id=doc1.id).exists())
        self.assertTrue(Document.objects.filter(id=doc2.id).exists())
        self.assertEqual(expense.documents.count(), 1)
        self.assertTrue(Expense.objects.filter(id=expense.id).exists())

    def test_individual_evidence_deletion_htmx(self):
        """Test R1.4: Individual evidence deletion via HTMX returns empty 200 response."""
        expense = Expense.objects.create(
            project=self.cost_center,
            category=self.category,
            amount_clp=45000,
            date=date.today(),
            description='Gasto HTMX delete',
            user=self.admin
        )
        file1 = SimpleUploadedFile("htmx_doc.pdf", self.pdf_bytes, content_type="application/pdf")
        doc = Document.objects.create(expense=expense, file=file1, uploaded_by=self.admin)

        self.client.login(username='admin_m1', password='password123')
        response = self.client.post(f'/gastos/documento/{doc.id}/eliminar/', HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'')
        self.assertFalse(Document.objects.filter(id=doc.id).exists())

    def test_individual_evidence_deletion_forbidden_in_finanzas_status(self):
        """Test R1.4: Evidence deletion blocked if expense is in SOLICITADO_FINANZAS or LIBERADO_PAGADO."""
        expense = Expense.objects.create(
            project=self.cost_center,
            category=self.category,
            amount_clp=50000,
            date=date.today(),
            description='Gasto en finanzas',
            user=self.admin,
            approval_status=ApprovalStatusEnum.SOLICITADO_FINANZAS
        )
        doc = Document.objects.create(
            expense=expense,
            file=SimpleUploadedFile("locked.pdf", self.pdf_bytes, content_type="application/pdf"),
            uploaded_by=self.admin
        )

        self.client.login(username='admin_m1', password='password123')
        response = self.client.post(f'/gastos/documento/{doc.id}/eliminar/')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json().get('success'))
        self.assertTrue(Document.objects.filter(id=doc.id).exists())

    def test_individual_evidence_deletion_permission_denied_for_other_user(self):
        """Test R1.4: Non-owner non-admin user cannot delete evidence."""
        expense = Expense.objects.create(
            project=self.cost_center,
            category=self.category,
            amount_clp=50000,
            date=date.today(),
            description='Gasto ajeno',
            user=self.regular_user
        )
        doc = Document.objects.create(
            expense=expense,
            file=SimpleUploadedFile("private.pdf", self.pdf_bytes, content_type="application/pdf"),
            uploaded_by=self.regular_user
        )

        self.client.login(username='user_other', password='password123')
        response = self.client.post(f'/gastos/documento/{doc.id}/eliminar/')
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Document.objects.filter(id=doc.id).exists())

    def test_expense_edit_adds_additional_documents(self):
        """Test R1.2: Adding more documents when editing an existing expense."""
        expense = Expense.objects.create(
            project=self.cost_center,
            category=self.category,
            amount_clp=90000,
            date=date.today(),
            description='Gasto inicial con 1 doc',
            user=self.admin
        )
        file1 = SimpleUploadedFile("initial.png", self.png_bytes, content_type="image/png")
        Document.objects.create(expense=expense, file=file1, uploaded_by=self.admin)
        self.assertEqual(expense.documents.count(), 1)

        self.client.login(username='admin_m1', password='password123')
        file2 = SimpleUploadedFile("second_evidence.pdf", self.pdf_bytes, content_type="application/pdf")
        post_data = {
            'project': self.cost_center.id,
            'category': self.category.id,
            'vendor': self.vendor.id,
            'amount_clp': '90.000',
            'tax_type': TaxTypeEnum.IVA_19,
            'tax_amount_clp': '17.100',
            'total_amount_clp': '107.100',
            'date': '2026-09-23',
            'description': 'Gasto editado con 2 docs',
            'receipt': [file2]
        }

        res = self.client.post(f'/gastos/{expense.id}/editar/', post_data, follow=False)
        self.assertEqual(res.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.documents.count(), 2)

    def test_preview_modal_present_in_templates(self):
        """Test R1.5: Interactive preview modal markup present in expense_list and gestion."""
        self.client.login(username='admin_m1', password='password123')

        res_list = self.client.get('/gastos/')
        self.assertEqual(res_list.status_code, 200)
        content_list = res_list.content.decode()
        self.assertIn('id="evidence-dialog"', content_list)
        self.assertIn('js/workspace.js', content_list)
        self.assertIn('js/workspace.js', content_list)

        res_gestion = self.client.get('/gestion/')
        self.assertEqual(res_gestion.status_code, 200)
        content_gestion = res_gestion.content.decode()
        self.assertIn('id="evidence-dialog"', content_gestion)
        self.assertIn('application/pdf', content_gestion)

