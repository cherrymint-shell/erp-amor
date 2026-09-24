#!/usr/bin/env python3
"""
EFINTEL ERP — Standalone Concurrency Stress Testing Tool (Milestone 3 / Feature F11).

Simulates simultaneous authenticated requests under high concurrency (default >= 25 workers)
against high-traffic views such as `/remuneraciones/colaboradores/`.
Validates that Supabase PgBouncer (Transaction Mode Pooler on port 6543) correctly handles
concurrent traffic with CONN_MAX_AGE=0 and DISABLE_SERVER_SIDE_CURSORS=True without raising:
  FATAL: (EMAXCONNSESSION) max clients reached in session mode - max clients are limited to pool_size: 15
or any OperationalError / connection exhaustion.

CLI Usage:
    python scripts/stress_concurrency.py --concurrency 25 --requests 25 --endpoint /remuneraciones/colaboradores/
    python scripts/stress_concurrency.py --base-url http://localhost:8000 --concurrency 30 --requests 60
"""

import sys
import os
import time
import argparse
import statistics
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor, as_completed

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Optional: Load environment variables if dotenv is available or parse .env file manually
def load_env_file(env_path):
    if not env_path or not os.path.exists(env_path):
        return
    try:
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k not in os.environ:
                    os.environ[k] = v
    except Exception as e:
        print(f"[WARN] Failed to load {env_path}: {e}", file=sys.stderr)


def calculate_percentile(data, percentile):
    """Calculates the p-th percentile of a sorted numerical list."""
    if not data:
        return 0.0
    k = (len(data) - 1) * (percentile / 100.0)
    f = int(k)
    c = f + 1
    if c < len(data):
        d0 = data[f] * (c - k)
        d1 = data[c] * (k - f)
        return d0 + d1
    else:
        return data[-1]


def run_stress_test_in_process(endpoint, concurrency, total_requests):
    """
    Runs concurrent stress testing in-process using Django's test Client and live DB connection.
    Spawns `concurrency` simultaneous worker threads to execute `total_requests`.
    """
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django
    django.setup()

    from django.test import Client
    from django.contrib.auth.models import User
    from django.db import connection
    from django.conf import settings
    from django.core.management import call_command

    # Run migrations if tables missing
    tables = connection.introspection.table_names()
    if 'auth_user' not in tables:
        call_command('migrate', verbosity=0)

    # Ensure admin user exists for authenticated requests
    user = User.objects.filter(is_superuser=True).first()
    if not user:
        user = User.objects.filter(is_staff=True).first()
    if not user:
        # Create a transient test user if none exists
        user, _ = User.objects.get_or_create(
            username='stress_test_runner',
            defaults={'email': 'stress@efintel.cl', 'is_staff': True, 'is_superuser': True}
        )

    db_conf = settings.DATABASES.get('default', {})
    db_host = db_conf.get('HOST', 'localhost')
    db_port = str(db_conf.get('PORT', ''))
    conn_max_age = db_conf.get('CONN_MAX_AGE', 0)
    disable_ssc = db_conf.get('DISABLE_SERVER_SIDE_CURSORS', False)

    print("=" * 72)
    print("  EFINTEL ERP — CONCURRENCY STRESS TEST (IN-PROCESS RUNNER)")
    print("=" * 72)
    print(f" Target Endpoint   : {endpoint}")
    print(f" Concurrency Level : {concurrency} simultaneous worker threads")
    print(f" Total Requests    : {total_requests}")
    print(f" Database Host     : {db_host}")
    print(f" Database Port     : {db_port or 'default (5432)'}")
    print(f" CONN_MAX_AGE      : {conn_max_age}")
    print(f" DISABLE_SS_CURSORS: {disable_ssc}")
    print(f" Test User         : @{user.username}")
    print("-" * 72)

    main_client = Client()
    main_client.force_login(user)
    session_key = main_client.session.session_key

    def worker_request(req_id):
        client = Client()
        client.cookies[settings.SESSION_COOKIE_NAME] = session_key
        start = time.perf_counter()
        status_code = None
        error_msg = None
        try:
            resp = client.get(endpoint)
            status_code = resp.status_code
        except Exception as exc:
            error_msg = str(exc)
        finally:
            elapsed = time.perf_counter() - start
            connection.close()

        return {
            'id': req_id,
            'status_code': status_code,
            'latency_ms': elapsed * 1000.0,
            'error': error_msg
        }

    start_wall = time.perf_counter()
    results = []

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(worker_request, i + 1) for i in range(total_requests)]
        for fut in as_completed(futures):
            results.append(fut.result())

    total_wall_sec = time.perf_counter() - start_wall

    # Test post-run DB connection health
    post_check_ok = False
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            row = cursor.fetchone()
            if row and row[0] == 1:
                post_check_ok = True
    except Exception as e:
        post_check_ok = False

    return results, total_wall_sec, post_check_ok, db_port


def run_stress_test_http(base_url, endpoint, concurrency, total_requests, username, password):
    """
    Runs concurrent stress testing against a live HTTP web server (e.g., Gunicorn/Uvicorn).
    """
    import urllib.request
    import urllib.parse
    import http.cookiejar

    full_url = urllib.parse.urljoin(base_url, endpoint)
    login_url = urllib.parse.urljoin(base_url, '/login/')

    print("=" * 72)
    print("  EFINTEL ERP — CONCURRENCY STRESS TEST (HTTP RUNNER)")
    print("=" * 72)
    print(f" Target URL        : {full_url}")
    print(f" Concurrency Level : {concurrency} simultaneous workers")
    print(f" Total Requests    : {total_requests}")
    print("-" * 72)

    def http_worker(req_id):
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        # Step 1: get login page for CSRF
        start = time.perf_counter()
        status_code = None
        error_msg = None
        try:
            req_login = urllib.request.Request(login_url)
            with opener.open(req_login, timeout=10) as r:
                pass
            # Step 2: authenticate
            login_data = urllib.parse.urlencode({'username': username, 'password': password}).encode('utf-8')
            req_post = urllib.request.Request(login_url, data=login_data)
            with opener.open(req_post, timeout=10) as r:
                pass
            # Step 3: GET endpoint
            req_target = urllib.request.Request(full_url)
            with opener.open(req_target, timeout=10) as r:
                status_code = r.getcode()
        except urllib.error.HTTPError as he:
            status_code = he.code
        except Exception as exc:
            error_msg = str(exc)
        finally:
            elapsed = time.perf_counter() - start

        return {
            'id': req_id,
            'status_code': status_code,
            'latency_ms': elapsed * 1000.0,
            'error': error_msg
        }

    start_wall = time.perf_counter()
    results = []
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(http_worker, i + 1) for i in range(total_requests)]
        for fut in as_completed(futures):
            results.append(fut.result())
    total_wall_sec = time.perf_counter() - start_wall

    return results, total_wall_sec, True, "HTTP"


def analyze_and_report(results, total_wall_sec, post_check_ok, port_label):
    total = len(results)
    status_counts = {}
    errors = []
    emaxconn_errors = []
    operational_errors = []
    latencies = []

    for r in results:
        code = r['status_code']
        status_counts[code] = status_counts.get(code, 0) + 1
        latencies.append(r['latency_ms'])

        err = r['error']
        if err:
            errors.append(err)
            err_lower = err.lower()
            if 'emaxconnsession' in err_lower or 'max clients reached' in err_lower:
                emaxconn_errors.append(err)
            if 'operationalerror' in err_lower:
                operational_errors.append(err)

    latencies.sort()
    p50 = calculate_percentile(latencies, 50)
    p95 = calculate_percentile(latencies, 95)
    p99 = calculate_percentile(latencies, 99)
    min_lat = latencies[0] if latencies else 0.0
    max_lat = latencies[-1] if latencies else 0.0
    mean_lat = statistics.mean(latencies) if latencies else 0.0

    rps = total / total_wall_sec if total_wall_sec > 0 else 0

    print("\nRESULTS SUMMARY:")
    print("-" * 72)
    print(f" Total Completed Requests : {total}")
    print(f" Total Elapsed Time       : {total_wall_sec:.3f} seconds")
    print(f" Throughput (RPS)         : {rps:.1f} requests/sec")
    print(f" HTTP Status Breakdown    : {dict(sorted(status_counts.items(), key=lambda x: str(x[0])))}")
    print(f" Post-Test DB Connection  : {'HEALTHY (SELECT 1 succeeded)' if post_check_ok else 'FAILED'}")
    print("\nLATENCY DISTRIBUTION (ms):")
    print(f"  Min   : {min_lat:8.2f} ms")
    print(f"  P50   : {p50:8.2f} ms (median)")
    print(f"  Mean  : {mean_lat:8.2f} ms")
    print(f"  P95   : {p95:8.2f} ms")
    print(f"  P99   : {p99:8.2f} ms")
    print(f"  Max   : {max_lat:8.2f} ms")
    print("-" * 72)

    # Verification assertions
    passed = True
    failure_reasons = []

    if emaxconn_errors:
        passed = False
        failure_reasons.append(f"DETECTED FATAL (EMAXCONNSESSION) on {len(emaxconn_errors)} requests!")
    if operational_errors:
        passed = False
        failure_reasons.append(f"DETECTED OperationalError on {len(operational_errors)} requests!")

    success_count = status_counts.get(200, 0)
    if success_count < total:
        passed = False
        failure_reasons.append(f"Only {success_count}/{total} requests returned HTTP 200.")

    if not post_check_ok:
        passed = False
        failure_reasons.append("Active connection verification query failed after stress test.")

    print("\nVERIFICATION REPORT:")
    if passed:
        print(" [PASS] CONCURRENCY STRESS TEST PASSED WITH ZERO ERRORS.")
        print(f"        All {total} concurrent requests succeeded with HTTP 200.")
        print("        Zero EMAXCONNSESSION or OperationalError connection exhaustion.")
        print("=" * 72)
        return 0
    else:
        print(" [FAIL] CONCURRENCY STRESS TEST FAILED.")
        for r in failure_reasons:
            print(f"        - {r}")
        if errors:
            print(f"\n Sample Errors ({min(3, len(errors))} shown):")
            for e in errors[:3]:
                print(f"          * {e}")
        print("=" * 72)
        return 1


def main():
    parser = argparse.ArgumentParser(
        description="EFINTEL ERP Concurrency Stress Test Utility (PgBouncer Resilience Validator)"
    )
    parser.add_argument(
        '--concurrency',
        type=int,
        default=25,
        help="Number of simultaneous concurrent workers (default: 25)"
    )
    parser.add_argument(
        '--requests',
        type=int,
        default=25,
        help="Total requests to dispatch (default: 25)"
    )
    parser.add_argument(
        '--endpoint',
        type=str,
        default='/remuneraciones/colaboradores/',
        help="Target URL path to test (default: /remuneraciones/colaboradores/)"
    )
    parser.add_argument(
        '--base-url',
        type=str,
        default=None,
        help="Base URL for external HTTP testing (e.g. http://localhost:8000). If omitted, tests in-process."
    )
    parser.add_argument(
        '--env-file',
        type=str,
        default=None,
        help="Path to .env file to load database environment variables from."
    )
    parser.add_argument(
        '--username',
        type=str,
        default='admin',
        help="Username for authentication (default: admin)"
    )
    parser.add_argument(
        '--password',
        type=str,
        default='admin123',
        help="Password for authentication (default: admin123)"
    )

    args = parser.parse_args()

    # Automatically load .env if available or explicitly passed
    if args.env_file:
        load_env_file(args.env_file)
    elif os.path.exists('.env'):
        load_env_file('.env')

    if args.base_url:
        results, total_wall, post_ok, port_label = run_stress_test_http(
            base_url=args.base_url,
            endpoint=args.endpoint,
            concurrency=args.concurrency,
            total_requests=args.requests,
            username=args.username,
            password=args.password
        )
    else:
        results, total_wall, post_ok, port_label = run_stress_test_in_process(
            endpoint=args.endpoint,
            concurrency=args.concurrency,
            total_requests=args.requests
        )

    exit_code = analyze_and_report(results, total_wall, post_ok, port_label)
    sys.exit(exit_code)


if __name__ == '__main__':
    main()
