import time
import logging
from django.conf import settings
from django.db import connection

logger = logging.getLogger('erp.requests')
error_logger = logging.getLogger('erp.errors')

class RequestLoggingMiddleware:
    """
    Middleware de observabilidad y trazabilidad HTTP.
    Registra cada solicitud con método, ruta, código HTTP, tiempo de respuesta, usuario e IP.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start_time = time.perf_counter()
        initial_queries = len(connection.queries) if settings.DEBUG else 0
        
        # Ignorar rutas estáticas para no saturar el log
        is_static = request.path.startswith('/static/') or request.path.startswith('/media/') or request.path == '/favicon.ico'
        
        response = self.get_response(request)
        
        if not is_static:
            duration_ms = (time.perf_counter() - start_time) * 1000
            response.headers['Server-Timing'] = f'app;dur={duration_ms:.1f}'
            query_count = len(connection.queries) - initial_queries if settings.DEBUG else None
            
            # Obtener IP real del cliente (considerando proxies inversos como Traefik/Nginx)
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip = x_forwarded_for.split(',')[0].strip()
            else:
                ip = request.META.get('REMOTE_ADDR', '-')

            # Obtener usuario
            user = request.user.username if getattr(request, 'user', None) and request.user.is_authenticated else 'Anon'

            status_code = response.status_code
            query_text = f' - Queries: {query_count}' if query_count is not None else ''
            log_msg = f"[HTTP] {request.method} {request.path} {status_code} ({duration_ms:.1f}ms){query_text} - User: {user} - IP: {ip}"

            if status_code >= 500:
                logger.error(log_msg)
            elif status_code >= 400:
                logger.warning(log_msg)
            elif duration_ms >= 2000:
                logger.warning(f'[SLOW] {log_msg}')
            else:
                logger.info(log_msg)

        return response

    def process_exception(self, request, exception):
        user = request.user.username if getattr(request, 'user', None) and request.user.is_authenticated else 'Anon'
        error_logger.error(
            f"[EXCEPTION] {request.method} {request.path} - User: {user} - Error: {str(exception)}",
            exc_info=True
        )
        return None
