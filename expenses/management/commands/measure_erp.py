import json
import statistics
from time import perf_counter

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse


class Command(BaseCommand):
    help = 'Mide tiempos y consultas de pantallas críticas sin iniciar un navegador.'

    def add_arguments(self, parser):
        parser.add_argument('--username', required=True)
        parser.add_argument('--repeat', type=int, default=5)
        parser.add_argument('--json', action='store_true', dest='as_json')

    def handle(self, *args, **options):
        repeat = options['repeat']
        if repeat < 1 or repeat > 20:
            raise CommandError('--repeat debe estar entre 1 y 20.')
        user = get_user_model().objects.filter(username=options['username'], is_active=True).first()
        if not user:
            raise CommandError('No existe un usuario activo con ese nombre.')
        client = Client(HTTP_HOST='localhost')
        client.force_login(user)
        screens = (
            ('dashboard', reverse('dashboard')),
            ('gastos', reverse('expense_list')),
            ('proyectos', reverse('project_list')),
        )
        results = []
        for label, url in screens:
            client.get(url)  # calentamiento fuera de la medición
            durations, query_counts = [], []
            for _iteration in range(repeat):
                with CaptureQueriesContext(connection) as queries:
                    started = perf_counter()
                    response = client.get(url)
                    durations.append((perf_counter() - started) * 1000)
                if response.status_code != 200:
                    raise CommandError(f'{label} respondió HTTP {response.status_code}.')
                query_counts.append(len(queries))
            results.append({
                'screen': label,
                'median_ms': round(statistics.median(durations), 2),
                'median_queries': int(statistics.median(query_counts)),
                'runs': repeat,
            })
        if options['as_json']:
            self.stdout.write(json.dumps(results, ensure_ascii=False))
            return
        for result in results:
            self.stdout.write(
                f"{result['screen']}: {result['median_ms']} ms · "
                f"{result['median_queries']} consultas · {result['runs']} ejecuciones"
            )
