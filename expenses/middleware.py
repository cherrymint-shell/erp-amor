import time
import logging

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
        start_time = time.time()
        
        # Ignorar rutas estáticas para no saturar el log
        is_static = request.path.startswith('/static/') or request.path.startswith('/media/') or request.path == '/favicon.ico'
        
        response = self.get_response(request)
        
        if not is_static:
            duration_ms = (time.time() - start_time) * 1000
            
            # Obtener IP real del cliente (considerando proxies inversos como Traefik/Nginx)
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip = x_forwarded_for.split(',')[0].strip()
            else:
                ip = request.META.get('REMOTE_ADDR', '-')

            # Obtener usuario
            user = request.user.username if getattr(request, 'user', None) and request.user.is_authenticated else 'Anon'

            status_code = response.status_code
            log_msg = f"[HTTP] {request.method} {request.path} {status_code} ({duration_ms:.1f}ms) - User: {user} - IP: {ip}"

            if status_code >= 500:
                logger.error(log_msg)
            elif status_code >= 400:
                logger.warning(log_msg)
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
