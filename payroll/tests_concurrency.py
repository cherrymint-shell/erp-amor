"""
Automated Concurrency Test Suite for Payroll Module (Milestone 3 / Feature F13).
Simulates >=25 simultaneous requests to `/remuneraciones/colaboradores/` and key payroll endpoints
using ThreadPoolExecutor and Django test client.
Verifies:
- 100% HTTP 200 response rate under concurrent load.
- Zero connection exhaustion errors (NO EMAXCONNSESSION, NO OperationalError).
- Clean connection lifecycle and recycling (CONN_MAX_AGE = 0).
"""

import time
from decimal import Decimal
from datetime import date
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.test import TransactionTestCase, Client
from django.contrib.auth.models import User
from django.db import connection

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


class PayrollConcurrencyTestCase(TransactionTestCase):
    """
    Automated concurrency test case evaluating database connection resilience,
    transaction pooling, and thread safety under burst load (>= 25 concurrent workers).
    Uses TransactionTestCase so committed database state is visible across threads.
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_superuser(
            username='admin_stress',
            email='admin_stress@efintel.cl',
            password='testpassword123'
        )

        # Seed realistic employee roster for high-concurrency reading
        self.employees = []
        for i in range(1, 6):
            emp = EmployeeProfile.objects.create(
                rut=f"1{i}.123.456-{i}",
                first_name=f"Colaborador_{i}",
                last_name=f"Apellido_{i}",
                email=f"colaborador_{i}@efintel.cl",
                position=f"Investigador I+D+i {i}",
                department="I+D+i y Operaciones",
                contract_type=ContractTypeEnum.INDEFINIDO,
                work_schedule=WorkScheduleEnum.LEY_21561_40H,
                hire_date=date(2025, 1, 1),
                afp=AFPEnum.MODELO,
                afp_rate=Decimal('10.58'),
                health_system=HealthSystemEnum.FONASA,
                has_afc=True,
                base_salary_clp=Decimal('2000000.00') + Decimal(str(i * 100000)),
                colacion_clp=Decimal('70000.00'),
                movilizacion_clp=Decimal('70000.00'),
                bank_name='Banco Santander-Chile',
                account_type=BankAccountTypeEnum.CORRIENTE,
                account_number=f"0000000{i}",
                is_active=True,
            )
            self.employees.append(emp)

            # Generate sample salary slips
            SalarySlip.objects.create(
                employee=emp,
                month=9,
                year=2026,
                issue_date=date(2026, 9, 28),
                base_salary=emp.base_salary_clp,
                total_taxable_income=emp.base_salary_clp + Decimal('197917.00'),
                allowance_lunch=emp.colacion_clp,
                allowance_commute=emp.movilizacion_clp,
                total_non_taxable_income=emp.colacion_clp + emp.movilizacion_clp,
                total_gross_income=emp.base_salary_clp + Decimal('337917.00'),
                afp_deduction=Decimal('220000.00'),
                health_deduction=Decimal('150000.00'),
                total_deductions=Decimal('370000.00'),
                net_salary=emp.base_salary_clp - Decimal('32083.00'),
                total_company_cost=emp.base_salary_clp + Decimal('400000.00'),
                status=SalarySlipStatusEnum.EMITIDA,
            )

        PayrollCentralizationEntry.objects.create(
            month=9,
            year=2026,
            entry_date=date(2026, 9, 28),
            account_code='5101',
            account_name='Remuneraciones y Cargas Sociales I+D+i',
            total_taxable=Decimal('12000000.00'),
            total_non_taxable=Decimal('700000.00'),
            total_employer_charges=Decimal('600000.00'),
            total_net_payable=Decimal('10000000.00'),
            total_previred_payable=Decimal('2700000.00'),
            total_sii_payable=Decimal('600000.00'),
            total_debit=Decimal('13300000.00'),
            total_credit=Decimal('13300000.00'),
            is_balanced=True,
            status='CONTABILIZADO',
        )

        # Set busy_timeout for SQLite to prevent locking contention
        if connection.vendor == 'sqlite':
            with connection.cursor() as cursor:
                cursor.execute('PRAGMA busy_timeout = 30000;')

    def _execute_concurrent_requests(self, endpoint_url, concurrency=25):
        """
        Helper that dispatches N simultaneous requests using ThreadPoolExecutor.
        Each thread executes an authenticated GET request, recording status and latency.
        Explicitly closes thread connections in finally block.
        """
        from django.conf import settings
        main_client = Client()
        main_client.force_login(self.user)
        session_key = main_client.session.session_key

        def worker_task(thread_id):
            client = Client()
            client.cookies[settings.SESSION_COOKIE_NAME] = session_key
            start_ts = time.perf_counter()
            try:
                resp = client.get(endpoint_url)
                duration = time.perf_counter() - start_ts
                return {
                    'thread_id': thread_id,
                    'status_code': resp.status_code,
                    'duration_sec': duration,
                    'content_len': len(resp.content),
                    'error': None,
                }
            except Exception as e:
                duration = time.perf_counter() - start_ts
                return {
                    'thread_id': thread_id,
                    'status_code': None,
                    'duration_sec': duration,
                    'content_len': 0,
                    'error': str(e),
                }
            finally:
                connection.close()

        results = []
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = [executor.submit(worker_task, i) for i in range(concurrency)]
            for fut in as_completed(futures):
                results.append(fut.result())

        return results

    def test_colaboradores_concurrent_access_25_workers(self):
        """
        Feature F13 / Acceptance Criteria:
        Execute 25 concurrent requests to `/remuneraciones/colaboradores/`.
        Verify:
        - Exactly 25 requests dispatched and completed.
        - 100% of requests return HTTP 200.
        - Zero exceptions / OperationalError.
        - Latency is measured and bounded.
        """
        concurrency = 25
        results = self._execute_concurrent_requests('/remuneraciones/colaboradores/', concurrency=concurrency)

        self.assertEqual(len(results), concurrency)

        status_codes = [r['status_code'] for r in results]
        errors = [r['error'] for r in results if r['error'] is not None]

        self.assertEqual(errors, [], f"Encountered unexpected exceptions during concurrent load: {errors}")
        self.assertEqual(set(status_codes), {200}, f"Expected all 200 OK, got: {status_codes}")

        # Check latency profile
        durations_ms = [r['duration_sec'] * 1000 for r in results]
        min_ms = min(durations_ms)
        max_ms = max(durations_ms)
        mean_ms = sum(durations_ms) / len(durations_ms)

        self.assertGreater(len(durations_ms), 0)
        self.assertLess(mean_ms, 5000, f"Mean latency too high: {mean_ms:.2f}ms")

    def test_liquidaciones_concurrent_access_25_workers(self):
        """Verify 25 concurrent requests to `/remuneraciones/liquidaciones/` succeed with HTTP 200."""
        concurrency = 25
        results = self._execute_concurrent_requests('/remuneraciones/liquidaciones/', concurrency=concurrency)

        self.assertEqual(len(results), concurrency)
        status_codes = [r['status_code'] for r in results]
        self.assertEqual(set(status_codes), {200})

    def test_centralizacion_concurrent_access_25_workers(self):
        """Verify 25 concurrent requests to `/remuneraciones/centralizacion/` succeed with HTTP 200."""
        concurrency = 25
        results = self._execute_concurrent_requests('/remuneraciones/centralizacion/', concurrency=concurrency)

        self.assertEqual(len(results), concurrency)
        status_codes = [r['status_code'] for r in results]
        self.assertEqual(set(status_codes), {200})

    def test_concurrency_stress_no_emaxconnsession_or_operational_error(self):
        """
        Stress test with 30 concurrent workers (> 15 session limit of Supabase port 5432).
        Strictly asserts that NO EMAXCONNSESSION, OperationalError, or connection crash occurs.
        """
        concurrency = 30
        results = self._execute_concurrent_requests('/remuneraciones/colaboradores/', concurrency=concurrency)

        for res in results:
            error_msg = str(res['error'] or '')
            self.assertNotIn("EMAXCONNSESSION", error_msg)
            self.assertNotIn("OperationalError", error_msg)
            self.assertNotIn("max clients reached", error_msg)
            self.assertEqual(res['status_code'], 200)

        # Confirm database connection remains healthy and functional post-stress
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            row = cursor.fetchone()
            self.assertEqual(row[0], 1)
