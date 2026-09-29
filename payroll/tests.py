"""
Comprehensive unit test suite for the payroll application.
Covers:
- EmployeeProfile model: validation, RUT uniqueness, enums, bank details, active flag.
- PayrollEngine: overtime (Ley 21.561 40h vs 44h), legal gratification (Art. 50),
  Impuesto Único Segunda Categoría (8 tramos), previsional caps in UF, digital signature hash.
- SalarySlip & PayrollCentralizationEntry: models, constraints, accounting balance (Cuenta 5101).
- Views: employee_list, employee_create, employee_edit, slip_list, slip_generate, slip_detail, slip_sign, centralization_view.
- Exporters: Previred 105-field format, DT LRE CSV format, Bank (Santander & Banco de Chile) formats.
"""

from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime
import hashlib
import uuid

from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from django.db import IntegrityError
from django.utils import timezone
from expenses.models import AuditLog

from payroll.models import (
    EmployeeProfile,
    SalarySlip,
    PayrollCentralizationEntry,
    ContractTypeEnum,
    WorkScheduleEnum,
    AFPEnum,
    HealthSystemEnum,
    BankAccountTypeEnum,
    SalarySlipStatusEnum,
)
from payroll.services.engine import (
    PayrollEngine,
    BankExportService,
    PreviredExportService,
    LREExportService,
)


class EmployeeProfileModelTestCase(TestCase):
    """Unit tests for EmployeeProfile model constraints, fields, and choices."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='carlos_dev',
            password='testpassword123',
            email='carlos.dev@efintel.cl'
        )

    def test_employee_creation_and_defaults(self):
        """Verify successful creation of an EmployeeProfile with defaults and string representation."""
        emp = EmployeeProfile.objects.create(
            user=self.user,
            rut='15.345.678-9',
            first_name='Carlos',
            last_name='Silva',
            email='carlos.silva@efintel.cl',
            phone='+56912345678',
            position='Ingeniero de Software Senior',
            department='I+D+i y Operaciones',
            contract_type=ContractTypeEnum.INDEFINIDO,
            work_schedule=WorkScheduleEnum.LEY_21561_40H,
            hire_date=date(2025, 3, 1),
            afp=AFPEnum.MODELO,
            afp_rate=Decimal('10.58'),
            health_system=HealthSystemEnum.FONASA,
            has_afc=True,
            base_salary_clp=Decimal('2000000.00'),
            colacion_clp=Decimal('70000.00'),
            movilizacion_clp=Decimal('70000.00'),
            bank_name='Banco Santander-Chile',
            account_type=BankAccountTypeEnum.CORRIENTE,
            account_number='12345678',
            is_active=True,
        )
        self.assertIsNotNone(emp.pk)
        self.assertEqual(emp.full_name, "Carlos Silva")
        self.assertEqual(str(emp), "15.345.678-9 - Carlos Silva (Ingeniero de Software Senior)")
        self.assertTrue(emp.is_active)
        self.assertEqual(emp.work_schedule, WorkScheduleEnum.LEY_21561_40H)

    def test_duplicate_rut_raises_integrity_error(self):
        """Verify that EmployeeProfile enforces RUT uniqueness at database level."""
        EmployeeProfile.objects.create(
            rut='16.111.222-3',
            first_name='Ana',
            last_name='Rojas',
            email='ana1@efintel.cl',
            hire_date=date(2025, 1, 1),
        )
        with self.assertRaises(IntegrityError):
            EmployeeProfile.objects.create(
                rut='16.111.222-3',
                first_name='Ana Maria',
                last_name='Rojas',
                email='ana2@efintel.cl',
                hire_date=date(2025, 2, 1),
            )

    def test_contract_type_choices(self):
        """Verify ContractTypeEnum contains required Chilean contract types."""
        expected_choices = {'INDEFINIDO', 'PLAZO_FIJO', 'HONORARIOS', 'PRACTICA'}
        actual_choices = {c[0] for c in ContractTypeEnum.choices}
        self.assertEqual(expected_choices, actual_choices)

    def test_work_schedule_choices_includes_ley_21561_40h(self):
        """Verify WorkScheduleEnum includes Ley 21.561 40h and other legal categories."""
        expected_schedules = {
            '40H_LEY_21561', '44H', '45H', '30H_PART_TIME', '20H_PART_TIME', 'ART_22_INC_2'
        }
        actual_schedules = {s[0] for s in WorkScheduleEnum.choices}
        self.assertTrue(expected_schedules.issubset(actual_schedules))
        self.assertEqual(WorkScheduleEnum.LEY_21561_40H.value, '40H_LEY_21561')

    def test_afp_and_health_choices(self):
        """Verify AFPEnum and HealthSystemEnum choices and defaults."""
        afp_values = {a[0] for a in AFPEnum.choices}
        self.assertIn('HABITAT', afp_values)
        self.assertIn('MODELO', afp_values)
        self.assertIn('CUPRUM', afp_values)
        self.assertIn('PROVIDA', afp_values)
        self.assertIn('PLANVITAL', afp_values)
        self.assertIn('CAPITAL', afp_values)
        self.assertIn('UNO', afp_values)

        health_values = {h[0] for h in HealthSystemEnum.choices}
        self.assertEqual(health_values, {'FONASA', 'ISAPRE'})

    def test_bank_account_type_choices(self):
        """Verify BankAccountTypeEnum choices."""
        account_types = {b[0] for b in BankAccountTypeEnum.choices}
        self.assertEqual(account_types, {'CORRIENTE', 'VISTA_RUT', 'AHORRO'})

    def test_active_flag_filtering(self):
        """Verify is_active filtering correctly isolates active employees."""
        EmployeeProfile.objects.create(
            rut='17.001.001-1',
            first_name='Activo',
            last_name='Uno',
            email='activo@efintel.cl',
            hire_date=date(2025, 1, 1),
            is_active=True,
        )
        EmployeeProfile.objects.create(
            rut='17.002.002-2',
            first_name='Inactivo',
            last_name='Dos',
            email='inactivo@efintel.cl',
            hire_date=date(2025, 1, 1),
            is_active=False,
        )
        active_count = EmployeeProfile.objects.filter(is_active=True).count()
        inactive_count = EmployeeProfile.objects.filter(is_active=False).count()
        self.assertEqual(active_count, 1)
        self.assertEqual(inactive_count, 1)


class PayrollEngineCalculationTestCase(TestCase):
    """Unit tests for PayrollEngine financial algorithms, legal caps, and SII tax tables."""

    def test_overtime_calculation_ley_21561_40h(self):
        """
        Verify overtime calculation with 40-hour work schedule (Ley 21.561).
        Formula: (BaseSalary / 40) * (7 / 30) * 1.5 * OvertimeHours.
        Factor = (1/40) * (7/30) * 1.5 = 0.00875.
        For base $1,000,000 CLP and 10 hours: 1,000,000 * 0.00875 * 10 = 87,500 CLP.
        """
        base_salary = Decimal('1000000')
        overtime_hours = Decimal('10')
        result = PayrollEngine.calculate_overtime(base_salary, weekly_hours=40, overtime_hours=overtime_hours)
        expected = Decimal('87500')
        self.assertEqual(result, expected)

    def test_overtime_calculation_44h(self):
        """
        Verify overtime calculation with 44-hour regular schedule.
        Formula: (1,000,000 / 44) * (7 / 30) * 1.5 * 10 = 79,545.45... -> 79,545 CLP.
        """
        base_salary = Decimal('1000000')
        overtime_hours = Decimal('10')
        result = PayrollEngine.calculate_overtime(base_salary, weekly_hours=44, overtime_hours=overtime_hours)
        expected = Decimal('79545')
        self.assertEqual(result, expected)

    def test_overtime_40h_yields_higher_hourly_pay_than_44h(self):
        """
        Verify that Ley 21.561 (40h) yields higher overtime compensation per hour than 44h.
        """
        base = Decimal('1500000')
        hours = Decimal('5')
        ot_40h = PayrollEngine.calculate_overtime(base, 40, hours)
        ot_44h = PayrollEngine.calculate_overtime(base, 44, hours)
        self.assertGreater(ot_40h, ot_44h)
        self.assertEqual(ot_40h, Decimal('65625'))
        self.assertEqual(ot_44h, Decimal('59659'))

    def test_overtime_zero_or_negative_returns_zero(self):
        """Verify boundary condition: 0 or negative hours / base salary returns Decimal('0')."""
        self.assertEqual(PayrollEngine.calculate_overtime(Decimal('1000000'), 40, Decimal('0')), Decimal('0'))
        self.assertEqual(PayrollEngine.calculate_overtime(Decimal('1000000'), 40, Decimal('-5')), Decimal('0'))
        self.assertEqual(PayrollEngine.calculate_overtime(Decimal('0'), 40, Decimal('10')), Decimal('0'))
        self.assertEqual(PayrollEngine.calculate_overtime(Decimal('-500'), 40, Decimal('10')), Decimal('0'))

    def test_legal_gratification_art_50_below_cap(self):
        """
        Verify Art. 50 legal gratification when 25% of taxable base is below the monthly cap.
        Cap = (4.75 * 500,000) / 12 = 197,917 CLP.
        For base $600,000 CLP: 25% = 150,000 CLP (< 197,917 CLP).
        """
        grat = PayrollEngine.calculate_legal_gratification(Decimal('600000'))
        self.assertEqual(grat, Decimal('150000'))

    def test_legal_gratification_art_50_capped(self):
        """
        Verify Art. 50 legal gratification is capped at (4.75 * IMM) / 12 when 25% exceeds cap.
        For base $2,000,000 CLP: 25% = 500,000 CLP (> 197,917 CLP).
        """
        grat = PayrollEngine.calculate_legal_gratification(Decimal('2000000'))
        expected_cap = ((Decimal('4.75') * PayrollEngine.IMM_2026) / Decimal('12')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        self.assertEqual(grat, expected_cap)
        self.assertEqual(grat, Decimal('197917'))

    def test_legal_gratification_includes_overtime_and_rd_bonus(self):
        """Verify legal gratification includes overtime amount and I+D+i bonus before applying cap."""
        base = Decimal('500000')
        overtime = Decimal('100000')
        bonus = Decimal('100000')
        # Total = 700,000 * 0.25 = 175,000 CLP (< 197,917 CLP)
        grat = PayrollEngine.calculate_legal_gratification(base, overtime, bonus)
        self.assertEqual(grat, Decimal('175000'))

    def test_second_category_tax_all_8_tramos(self):
        """
        Verify Chilean SII Impuesto Único de Segunda Categoría across all 8 tramos.
        UTM = 67,000 CLP.
        """
        utm = PayrollEngine.UTM_2026  # 67,000

        # Tramo 1: 0 - 13.5 UTM (0 - 904,500) -> Exento (0 CLP)
        t1_base = Decimal('800000')
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t1_base), Decimal('0'))

        # Tramo 2: 13.5 - 30 UTM (904,500 - 2,010,000) -> 4% (rebaja 0.54 UTM = 36,180)
        t2_base = Decimal('1500000')
        expected_t2 = (t2_base * Decimal('0.04')) - (Decimal('0.54') * utm)
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t2_base), expected_t2.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t2_base), Decimal('23820'))

        # Tramo 3: 30 - 50 UTM (2,010,000 - 3,350,000) -> 8% (rebaja 1.74 UTM = 116,580)
        t3_base = Decimal('2500000')
        expected_t3 = (t3_base * Decimal('0.08')) - (Decimal('1.74') * utm)
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t3_base), expected_t3.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t3_base), Decimal('83420'))

        # Tramo 4: 50 - 70 UTM (3,350,000 - 4,690,000) -> 13.5% (rebaja 4.49 UTM = 300,830)
        t4_base = Decimal('400000') * 10  # 4,000,000
        expected_t4 = (t4_base * Decimal('0.135')) - (Decimal('4.49') * utm)
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t4_base), expected_t4.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t4_base), Decimal('239170'))

        # Tramo 5: 70 - 90 UTM (4,690,000 - 6,030,000) -> 23% (rebaja 11.14 UTM = 746,380)
        t5_base = Decimal('5000000')
        expected_t5 = (t5_base * Decimal('0.23')) - (Decimal('11.14') * utm)
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t5_base), expected_t5.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t5_base), Decimal('403620'))

        # Tramo 6: 90 - 120 UTM (6,030,000 - 8,040,000) -> 30.4% (rebaja 17.80 UTM = 1,192,600)
        t6_base = Decimal('7000000')
        expected_t6 = (t6_base * Decimal('0.304')) - (Decimal('17.80') * utm)
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t6_base), expected_t6.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t6_base), Decimal('935400'))

        # Tramo 7: 120 - 310 UTM (8,040,000 - 20,770,000) -> 35% (rebaja 23.32 UTM = 1,562,440)
        t7_base = Decimal('10000000')
        expected_t7 = (t7_base * Decimal('0.35')) - (Decimal('23.32') * utm)
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t7_base), expected_t7.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t7_base), Decimal('1937560'))

        # Tramo 8: > 310 UTM (> 20,770,000) -> 40% (rebaja 38.82 UTM = 2,600,940)
        t8_base = Decimal('25000000')
        expected_t8 = (t8_base * Decimal('0.40')) - (Decimal('38.82') * utm)
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t8_base), expected_t8.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(t8_base), Decimal('7399060'))

    def test_second_category_tax_zero_or_negative_base(self):
        """Verify tax base <= 0 returns 0 CLP."""
        self.assertEqual(PayrollEngine.calculate_second_category_tax(Decimal('0')), Decimal('0'))
        self.assertEqual(PayrollEngine.calculate_second_category_tax(Decimal('-100000')), Decimal('0'))

    def test_previsional_caps_in_uf(self):
        """
        Verify that taxable base for previsional deductions is capped at:
        - AFP & Health: 84.3 UF (84.3 * 38,500 = 3,245,550 CLP).
        - AFC: 126.6 UF (126.6 * 38,500 = 4,874,100 CLP).
        """
        emp = EmployeeProfile(
            rut='18.999.888-7',
            first_name='High',
            last_name='Earner',
            email='high@efintel.cl',
            hire_date=date(2025, 1, 1),
            contract_type=ContractTypeEnum.INDEFINIDO,
            work_schedule=WorkScheduleEnum.LEY_21561_40H,
            afp=AFPEnum.HABITAT,
            afp_rate=Decimal('11.27'),
            health_system=HealthSystemEnum.FONASA,
            has_afc=True,
            base_salary_clp=Decimal('6000000.00'),  # Exceeds both caps
            colacion_clp=Decimal('80000.00'),
            movilizacion_clp=Decimal('80000.00'),
        )
        res = PayrollEngine.compute_salary_slip(emp, month=4, year=2026)

        afp_cap_clp = (PayrollEngine.AFP_HEALTH_CAP_UF * PayrollEngine.UF_2026).quantize(Decimal('1'))
        afc_cap_clp = (PayrollEngine.AFC_CAP_UF * PayrollEngine.UF_2026).quantize(Decimal('1'))

        self.assertEqual(afp_cap_clp, Decimal('3245550'))
        self.assertEqual(afc_cap_clp, Decimal('4874100'))

        # AFP deduction must be based on afp_cap_clp, not 6M+grat
        expected_afp = (afp_cap_clp * (Decimal('11.27') / Decimal('100'))).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        self.assertEqual(res['afp_deduction'], expected_afp)

        # Health deduction must be based on afp_cap_clp
        expected_health = (afp_cap_clp * Decimal('0.07')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        self.assertEqual(res['health_deduction'], expected_health)

        # AFC worker deduction must be based on afc_cap_clp
        expected_afc = (afc_cap_clp * Decimal('0.006')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        self.assertEqual(res['afc_deduction'], expected_afc)

    def test_compute_salary_slip_health_isapre_higher_than_7_pct(self):
        """Verify Isapre deduction takes max between pactado UF plan and 7% legal minimum."""
        emp = EmployeeProfile(
            rut='19.123.456-7',
            first_name='Isapre',
            last_name='User',
            email='isapre@efintel.cl',
            hire_date=date(2025, 1, 1),
            contract_type=ContractTypeEnum.INDEFINIDO,
            work_schedule=WorkScheduleEnum.LEY_21561_40H,
            afp=AFPEnum.MODELO,
            afp_rate=Decimal('10.58'),
            health_system=HealthSystemEnum.ISAPRE,
            health_institution='Colmena',
            health_plan_uf=Decimal('7.5'),  # 7.5 * 38,500 = 288,750 CLP
            base_salary_clp=Decimal('2000000.00'),
            has_afc=True,
        )
        res = PayrollEngine.compute_salary_slip(emp, month=5, year=2026)
        # Total taxable = 2,000,000 + 197,917 = 2,197,917.
        # 7% is 153,854 CLP. Plan is 288,750 CLP.
        expected_health = (Decimal('7.5') * PayrollEngine.UF_2026).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        self.assertEqual(res['health_deduction'], expected_health)
        self.assertEqual(res['health_deduction'], Decimal('288750'))

    def test_compute_salary_slip_proportional_days_worked(self):
        """Verify that working 15 days out of 30 halves the base salary."""
        emp = EmployeeProfile(
            rut='20.111.333-4',
            first_name='Half',
            last_name='Month',
            email='half@efintel.cl',
            hire_date=date(2025, 1, 1),
            base_salary_clp=Decimal('1000000.00'),
            colacion_clp=Decimal('0'),
            movilizacion_clp=Decimal('0'),
        )
        res = PayrollEngine.compute_salary_slip(emp, month=6, year=2026, days_worked=15)
        self.assertEqual(res['base_salary'], Decimal('500000'))
        self.assertEqual(res['days_worked'], 15)

    def test_digital_signature_hash_generation(self):
        """Verify digital signature token generates valid SHA-256 hash."""
        now = datetime(2026, 6, 30, 18, 0, 0)
        token = PayrollEngine.generate_signature_hash(slip_id=101, rut='15.345.678-9', net_amount=Decimal('1850000'), timestamp=now)
        expected_payload = f"EFINTEL-BUK|SLIP:101|RUT:15.345.678-9|NET:1850000|TS:{now.isoformat()}"
        expected_hash = hashlib.sha256(expected_payload.encode('utf-8')).hexdigest()
        self.assertEqual(token, expected_hash)
        self.assertEqual(len(token), 64)


class SalarySlipAndCentralizationTestCase(TestCase):
    """Unit tests for SalarySlip model, centralization accounting entry (5101), and constraints."""

    def setUp(self):
        self.emp = EmployeeProfile.objects.create(
            rut='15.987.654-3',
            first_name='Beatriz',
            last_name='Valenzuela',
            email='beatriz@efintel.cl',
            hire_date=date(2025, 1, 1),
            base_salary_clp=Decimal('1800000.00'),
            colacion_clp=Decimal('60000.00'),
            movilizacion_clp=Decimal('60000.00'),
        )

    def test_salary_slip_unique_together_constraint(self):
        """Verify unique_together on (employee, month, year)."""
        SalarySlip.objects.create(
            employee=self.emp,
            month=7,
            year=2026,
            issue_date=date(2026, 7, 28),
            base_salary=Decimal('1800000.00'),
            total_taxable_income=Decimal('1997917.00'),
            allowance_lunch=Decimal('60000.00'),
            allowance_commute=Decimal('60000.00'),
            total_non_taxable_income=Decimal('120000.00'),
            total_gross_income=Decimal('2117917.00'),
            afp_deduction=Decimal('211380.00'),
            health_deduction=Decimal('139854.00'),
            total_deductions=Decimal('351234.00'),
            net_salary=Decimal('1766683.00'),
            total_company_cost=Decimal('2170000.00'),
        )
        with self.assertRaises(IntegrityError):
            SalarySlip.objects.create(
                employee=self.emp,
                month=7,
                year=2026,
                issue_date=date(2026, 7, 28),
                base_salary=Decimal('1800000.00'),
                total_taxable_income=Decimal('1997917.00'),
                allowance_lunch=Decimal('60000.00'),
                allowance_commute=Decimal('60000.00'),
                total_non_taxable_income=Decimal('120000.00'),
                total_gross_income=Decimal('2117917.00'),
                afp_deduction=Decimal('211380.00'),
                health_deduction=Decimal('139854.00'),
                total_deductions=Decimal('351234.00'),
                net_salary=Decimal('1766683.00'),
                total_company_cost=Decimal('2170000.00'),
            )

    def test_salary_slip_period_display_and_uuid(self):
        """Verify period_display property and auto UUID generation."""
        slip = SalarySlip.objects.create(
            employee=self.emp,
            month=9,
            year=2026,
            issue_date=date(2026, 9, 28),
            base_salary=Decimal('1800000.00'),
            total_taxable_income=Decimal('1997917.00'),
            allowance_lunch=Decimal('60000.00'),
            allowance_commute=Decimal('60000.00'),
            total_non_taxable_income=Decimal('120000.00'),
            total_gross_income=Decimal('2117917.00'),
            afp_deduction=Decimal('211380.00'),
            health_deduction=Decimal('139854.00'),
            total_deductions=Decimal('351234.00'),
            net_salary=Decimal('1766683.00'),
            total_company_cost=Decimal('2170000.00'),
        )
        self.assertIsInstance(slip.slip_uuid, uuid.UUID)
        self.assertEqual(slip.period_display, "Septiembre 2026")
        self.assertIn("Beatriz Valenzuela", str(slip))

    def test_centralization_entry_balanced_debit_credit(self):
        """Verify PayrollCentralizationEntry double-entry balance and account 5101."""
        entry = PayrollCentralizationEntry.objects.create(
            month=8,
            year=2026,
            entry_date=date(2026, 8, 28),
            account_code='5101',
            account_name='Remuneraciones y Cargas Sociales I+D+i',
            total_taxable=Decimal('10000000.00'),
            total_non_taxable=Decimal('1000000.00'),
            total_employer_charges=Decimal('500000.00'),
            total_net_payable=Decimal('8500000.00'),
            total_previred_payable=Decimal('2500000.00'),
            total_sii_payable=Decimal('500000.00'),
            total_debit=Decimal('11500000.00'),
            total_credit=Decimal('11500000.00'),
            is_balanced=True,
            status='CONTABILIZADO',
        )
        self.assertTrue(entry.is_balanced)
        self.assertEqual(entry.total_debit, entry.total_credit)
        self.assertEqual(entry.account_code, '5101')
        self.assertIn("5101", str(entry))

    def test_centralization_entry_unique_month_year(self):
        """Verify unique_together on (month, year) for centralization entries."""
        PayrollCentralizationEntry.objects.create(
            month=10,
            year=2026,
            entry_date=date(2026, 10, 28),
            total_debit=Decimal('1000.00'),
            total_credit=Decimal('1000.00'),
        )
        with self.assertRaises(IntegrityError):
            PayrollCentralizationEntry.objects.create(
                month=10,
                year=2026,
                entry_date=date(2026, 10, 28),
                total_debit=Decimal('2000.00'),
                total_credit=Decimal('2000.00'),
            )


class PayrollViewsTestCase(TestCase):
    """Integration tests for Payroll HTTP views, permissions, forms, and actions."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username='admin_payroll',
            password='adminpassword123',
            email='admin@efintel.cl'
        )
        self.client = Client()
        self.client.force_login(self.user)

        self.emp1 = EmployeeProfile.objects.create(
            rut='12.345.678-9',
            first_name='Claudio',
            last_name='Bravo',
            email='claudio.bravo@efintel.cl',
            hire_date=date(2024, 1, 15),
            base_salary_clp=Decimal('2500000.00'),
            colacion_clp=Decimal('75000.00'),
            movilizacion_clp=Decimal('75000.00'),
            is_active=True,
        )
        self.emp2 = EmployeeProfile.objects.create(
            rut='13.456.789-0',
            first_name='Alexis',
            last_name='Sanchez',
            email='alexis.sanchez@efintel.cl',
            hire_date=date(2024, 2, 1),
            base_salary_clp=Decimal('3000000.00'),
            colacion_clp=Decimal('80000.00'),
            movilizacion_clp=Decimal('80000.00'),
            is_active=True,
        )

    def test_employee_list_unauthenticated_redirect(self):
        """Verify unauthenticated access to employee_list redirects to login."""
        anonymous_client = Client()
        response = anonymous_client.get(reverse('payroll:employee_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_employee_list_authenticated_200(self):
        """Verify employee_list returns HTTP 200 with employees and aggregate context."""
        response = self.client.get(reverse('payroll:employee_list'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'payroll/employee_list.html')
        self.assertIn('employees', response.context)
        self.assertEqual(len(response.context['employees']), 2)
        self.assertEqual(response.context['active_count'], 2)
        self.assertEqual(response.context['total_base_clp'], Decimal('5500000.00'))

    def test_payroll_index_resolves_and_renders(self):
        """Verify root payroll URL ('/') resolves and renders employee_list."""
        response = self.client.get(reverse('payroll:payroll_index'))
        self.assertEqual(response.status_code, 200)

    def test_employee_create_get(self):
        """Verify employee_create GET renders form template."""
        response = self.client.get(reverse('payroll:employee_create'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'payroll/employee_form.html')

    def test_employee_create_post_success(self):
        """Verify employee_create POST creates new employee profile and redirects."""
        post_data = {
            'rut': '14.567.890-1',
            'first_name': 'Gary',
            'last_name': 'Medel',
            'email': 'gary.medel@efintel.cl',
            'phone': '+56999887766',
            'position': 'Ingeniero de Calidad y Fiabilidad',
            'department': 'I+D+i y Operaciones',
            'contract_type': ContractTypeEnum.INDEFINIDO,
            'work_schedule': WorkScheduleEnum.LEY_21561_40H,
            'hire_date': '2025-04-01',
            'afp': AFPEnum.HABITAT,
            'afp_rate': '11.27',
            'health_system': HealthSystemEnum.FONASA,
            'health_institution': 'FONASA',
            'health_plan_uf': '0',
            'has_afc': 'on',
            'base_salary_clp': '1800000',
            'colacion_clp': '65000',
            'movilizacion_clp': '65000',
            'bank_name': 'Banco Santander-Chile',
            'account_type': BankAccountTypeEnum.CORRIENTE,
            'account_number': '9876543210',
            'is_active': 'on',
        }
        response = self.client.post(reverse('payroll:employee_create'), post_data)
        self.assertRedirects(response, reverse('payroll:employee_list'))
        self.assertTrue(EmployeeProfile.objects.filter(rut='14.567.890-1').exists())

    def test_employee_edit_get_and_post(self):
        """Verify employee_edit GET and POST updates employee attributes."""
        # GET
        response = self.client.get(reverse('payroll:employee_edit', args=[self.emp1.pk]))
        self.assertEqual(response.status_code, 200)

        # POST update position and salary
        post_data = {
            'rut': self.emp1.rut,
            'first_name': self.emp1.first_name,
            'last_name': self.emp1.last_name,
            'email': self.emp1.email,
            'phone': self.emp1.phone,
            'position': 'Arquitecto de Soluciones I+D+i',
            'department': self.emp1.department,
            'contract_type': self.emp1.contract_type,
            'work_schedule': self.emp1.work_schedule,
            'hire_date': self.emp1.hire_date.strftime('%Y-%m-%d'),
            'afp': self.emp1.afp,
            'afp_rate': str(self.emp1.afp_rate),
            'health_system': self.emp1.health_system,
            'health_institution': self.emp1.health_institution,
            'health_plan_uf': str(self.emp1.health_plan_uf),
            'has_afc': 'on',
            'base_salary_clp': '2800000',
            'colacion_clp': str(self.emp1.colacion_clp),
            'movilizacion_clp': str(self.emp1.movilizacion_clp),
            'bank_name': self.emp1.bank_name,
            'account_type': self.emp1.account_type,
            'account_number': self.emp1.account_number,
            'is_active': 'on',
        }
        response = self.client.post(reverse('payroll:employee_edit', args=[self.emp1.pk]), post_data)
        self.assertRedirects(response, reverse('payroll:employee_list'))
        self.emp1.refresh_from_db()
        self.assertEqual(self.emp1.position, 'Arquitecto de Soluciones I+D+i')
        self.assertEqual(self.emp1.base_salary_clp, Decimal('2800000.00'))

    def test_slip_list_view(self):
        """Verify slip_list view renders and filters by month/year."""
        response = self.client.get(reverse('payroll:slip_list'), {'month': '3', 'year': '2026'})
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'payroll/slip_list.html')
        self.assertIn('slips', response.context)

    def test_slip_generate_view_post_batch_all_active(self):
        """
        Verify slip_generate POST for all active employees:
        - Creates 2 SalarySlip records with status EMITIDA.
        - Creates/updates PayrollCentralizationEntry with balanced double-entry.
        """
        post_data = {
            'month': '3',
            'year': '2026',
        }
        response = self.client.post(reverse('payroll:slip_generate'), post_data)
        self.assertRedirects(response, reverse('payroll:slip_list'))

        slips = SalarySlip.objects.filter(month=3, year=2026)
        self.assertEqual(slips.count(), 2)
        for slip in slips:
            self.assertEqual(slip.status, SalarySlipStatusEnum.EMITIDA)
            self.assertGreater(slip.net_salary, Decimal('0'))

        entry = PayrollCentralizationEntry.objects.get(month=3, year=2026)
        self.assertIsNotNone(entry)
        self.assertTrue(entry.is_balanced)
        self.assertAlmostEqual(entry.total_debit, entry.total_credit, delta=Decimal('1.00'))

    def test_slip_generation_preview_does_not_write(self):
        response = self.client.post(reverse('payroll:slip_generate'), {
            'month': '3', 'year': '2026', 'action': 'preview',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['preview']['employee_count'], 2)
        self.assertGreater(response.context['preview']['net'], Decimal('0'))
        self.assertEqual(SalarySlip.objects.filter(month=3, year=2026).count(), 0)
        self.assertFalse(PayrollCentralizationEntry.objects.filter(month=3, year=2026).exists())

    def test_slip_generate_view_post_single_employee_with_overtime_and_bonus(self):
        """Verify slip_generate POST for a specific employee applying overtime and bonuses."""
        post_data = {
            'month': '4',
            'year': '2026',
            'employee': str(self.emp1.pk),
            'overtime_hours': '8.0',
            'rd_bonus': '150000',
            'other_deductions': '20000',
        }
        response = self.client.post(reverse('payroll:slip_generate'), post_data)
        self.assertRedirects(response, reverse('payroll:slip_list'))

        slip = SalarySlip.objects.get(employee=self.emp1, month=4, year=2026)
        self.assertEqual(slip.overtime_hours_50, Decimal('8.0'))
        self.assertGreater(slip.overtime_amount_50, Decimal('0'))
        self.assertEqual(slip.rd_bonus, Decimal('150000'))
        self.assertEqual(slip.other_deductions, Decimal('20000'))

    def test_slip_detail_view_success_and_404(self):
        """Verify slip_detail returns 200 for existing slip and 404 for non-existing."""
        # Create a slip first
        slip = SalarySlip.objects.create(
            employee=self.emp1,
            month=5,
            year=2026,
            issue_date=date(2026, 5, 28),
            base_salary=Decimal('2500000.00'),
            total_taxable_income=Decimal('2697917.00'),
            allowance_lunch=Decimal('75000.00'),
            allowance_commute=Decimal('75000.00'),
            total_non_taxable_income=Decimal('150000.00'),
            total_gross_income=Decimal('2847917.00'),
            afp_deduction=Decimal('285439.00'),
            health_deduction=Decimal('188854.00'),
            total_deductions=Decimal('474293.00'),
            net_salary=Decimal('2373624.00'),
            total_company_cost=Decimal('2950000.00'),
        )
        response = self.client.get(reverse('payroll:slip_detail', args=[slip.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'payroll/slip_detail.html')

        # 404
        response_404 = self.client.get(reverse('payroll:slip_detail', args=[999999]))
        self.assertEqual(response_404.status_code, 404)

    def test_slip_sign_post(self):
        """Verify slip_sign POST updates status to FIRMADA and generates SHA-256 token."""
        slip = SalarySlip.objects.create(
            employee=self.emp1,
            month=6,
            year=2026,
            issue_date=date(2026, 6, 28),
            base_salary=Decimal('2500000.00'),
            total_taxable_income=Decimal('2697917.00'),
            allowance_lunch=Decimal('75000.00'),
            allowance_commute=Decimal('75000.00'),
            total_non_taxable_income=Decimal('150000.00'),
            total_gross_income=Decimal('2847917.00'),
            afp_deduction=Decimal('285439.00'),
            health_deduction=Decimal('188854.00'),
            total_deductions=Decimal('474293.00'),
            net_salary=Decimal('2373624.00'),
            total_company_cost=Decimal('2950000.00'),
            status=SalarySlipStatusEnum.EMITIDA,
        )
        self.assertEqual(slip.status, SalarySlipStatusEnum.EMITIDA)
        self.assertEqual(slip.digital_signature_hash, "")

        response = self.client.post(reverse('payroll:slip_sign', args=[slip.pk]))
        self.assertRedirects(response, reverse('payroll:slip_detail', args=[slip.pk]))

        slip.refresh_from_db()
        self.assertEqual(slip.status, SalarySlipStatusEnum.FIRMADA)
        self.assertNotEqual(slip.digital_signature_hash, "")
        self.assertEqual(len(slip.digital_signature_hash), 64)
        self.assertIsNotNone(slip.signed_at)
        self.assertEqual(slip.signed_by, self.user)
        self.assertTrue(AuditLog.objects.filter(
            entity_name='SalarySlip', entity_id=str(slip.slip_uuid),
            action='SIGN_PAYSLIP', old_value='EMITIDA', new_value='FIRMADA', user=self.user,
        ).exists())

    def test_centralization_view(self):
        """Verify centralization_view renders properly."""
        PayrollCentralizationEntry.objects.create(
            month=7,
            year=2026,
            entry_date=date(2026, 7, 28),
            total_debit=Decimal('5000000.00'),
            total_credit=Decimal('5000000.00'),
            is_balanced=True,
        )
        response = self.client.get(reverse('payroll:centralization'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'payroll/centralization.html')
        self.assertIn('entries', response.context)


class PayrollExportersTestCase(TestCase):
    """Unit and HTTP tests for Previred 105, DT LRE, and Bank export services."""

    def setUp(self):
        self.user = User.objects.create_superuser('admin_exp', 'admin_exp@efintel.cl', 'pass123')
        self.client = Client()
        self.client.force_login(self.user)

        self.emp = EmployeeProfile.objects.create(
            rut='16.234.567-8',
            first_name='Clara',
            last_name='Gonzalez Perez',
            email='clara.gonzalez@efintel.cl',
            hire_date=date(2025, 1, 1),
            bank_name='Banco Santander-Chile',
            account_type=BankAccountTypeEnum.CORRIENTE,
            account_number='0001234567',
            base_salary_clp=Decimal('2000000.00'),
        )

        self.slip = SalarySlip.objects.create(
            employee=self.emp,
            month=8,
            year=2026,
            issue_date=date(2026, 8, 28),
            days_worked=30,
            base_salary=Decimal('2000000.00'),
            overtime_hours_50=Decimal('0'),
            overtime_amount_50=Decimal('0'),
            legal_gratification=Decimal('197917.00'),
            rd_bonus=Decimal('0'),
            other_taxable=Decimal('0'),
            total_taxable_income=Decimal('2197917.00'),
            allowance_lunch=Decimal('65000.00'),
            allowance_commute=Decimal('65000.00'),
            total_non_taxable_income=Decimal('130000.00'),
            total_gross_income=Decimal('2327917.00'),
            afp_deduction=Decimal('232540.00'),
            health_deduction=Decimal('153854.00'),
            afc_deduction=Decimal('13188.00'),
            second_category_tax=Decimal('35000.00'),
            other_deductions=Decimal('0'),
            total_deductions=Decimal('434582.00'),
            net_salary=Decimal('1893335.00'),
            employer_sis=Decimal('32749.00'),
            employer_mutual=Decimal('20441.00'),
            employer_afc=Decimal('52750.00'),
            total_company_cost=Decimal('2433857.00'),
        )

    def test_export_previred_105_service(self):
        """Verify PreviredExportService generates 105 semicolon-delimited fields per employee."""
        content = PreviredExportService.generate_previred_105([self.slip])
        lines = [l for l in content.strip().split('\n') if l]
        self.assertEqual(len(lines), 1)
        fields = lines[0].split(';')
        self.assertEqual(len(fields), 105)
        self.assertEqual(fields[0], '016234567')  # 9-digit zero padded rut
        self.assertEqual(fields[1], '8')          # DV
        self.assertIn('GONZALEZ', fields[2].upper())

    def test_export_previred_view_http(self):
        """Verify export_previred HTTP view returns attachment with correct filename and headers."""
        response = self.client.get(reverse('payroll:export_previred'), {'month': '8', 'year': '2026'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/plain', response['Content-Type'])
        self.assertIn('PREVIRED_105_2026_08.txt', response['Content-Disposition'])
        self.assertIn('016234567;8;', response.content.decode('iso-8859-1'))

    def test_export_previred_view_no_slips_redirects(self):
        """Verify export_previred redirects with warning when no slips exist for period."""
        response = self.client.get(reverse('payroll:export_previred'), {'month': '1', 'year': '2020'})
        self.assertRedirects(response, reverse('payroll:slip_list'))

    def test_export_lre_dt_csv_service(self):
        """Verify LREExportService generates Dirección del Trabajo standard CSV with codes."""
        csv_content = LREExportService.generate_dt_lre_csv([self.slip])
        lines = [l for l in csv_content.strip().split('\r\n') if l] or [l for l in csv_content.strip().split('\n') if l]
        self.assertGreaterEqual(len(lines), 2)  # Header + 1 row
        header = lines[0]
        self.assertIn('SUELDO_BASE_1101', header)
        self.assertIn('GRATIFICACION_LEGAL_1104', header)
        self.assertIn('COTIZACION_OBLIGATORIA_AFP_3101', header)
        self.assertIn('IMPUESTO_UNICO_SEGUNDA_CATEGORIA_3104', header)

    def test_export_lre_view_http(self):
        """Verify export_lre HTTP view returns CSV attachment."""
        response = self.client.get(reverse('payroll:export_lre'), {'month': '8', 'year': '2026'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn('LRE_DT_2026_08.csv', response['Content-Disposition'])

    def test_export_bank_santander_format(self):
        """Verify BankExportService Santander format generation and HTTP view."""
        csv_content = BankExportService.export_santander_format([self.slip])
        self.assertIn('RUT_BENEFICIARIO;NOMBRE_BENEFICIARIO;BANCO_DESTINO', csv_content)
        self.assertIn('16.234.567-8', csv_content)
        self.assertIn('1893335', csv_content)

        response = self.client.get(reverse('payroll:export_bank_txt'), {'month': '8', 'year': '2026'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn('NOMINA_BANCO_2026_08.csv', response['Content-Disposition'])

    def test_export_bank_banco_de_chile_flat_format(self):
        """Verify Banco de Chile flat file export format specifications."""
        content = BankExportService.export_banco_chile_txt([self.slip])
        self.assertTrue(content.startswith('01'))
        self.assertIn('0001234567', content)
        self.assertIn('00001893335', content)
