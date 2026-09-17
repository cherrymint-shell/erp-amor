import logging
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from django.template.loader import render_to_string
from simple_history.models import HistoricalRecords

from .models import Expense, AuditLog, Vendor, Project
from talent.models import SpecialistCandidate

audit_logger = logging.getLogger('erp.audit')

def get_client_ip(request):
    if not request:
        return '-'
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '-')

def get_request_user():
    try:
        req = getattr(HistoricalRecords.thread, 'request', None)
        if req and hasattr(req, 'user') and req.user.is_authenticated:
            return req.user
    except Exception:
        pass
    return None

# ==========================================
# 1. Real-time WebSocket Updates for Expenses
# ==========================================
@receiver(post_save, sender=Expense)
def expense_saved(sender, instance, created, **kwargs):
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    
    html = render_to_string('expenses/partials/expense_row.html', {'expense': instance})
    
    if created:
        payload = f'<tbody id="expenses-tbody" hx-swap-oob="afterbegin">{html}</tbody>'
    else:
        payload = html.replace('<tr ', '<tr hx-swap-oob="true" ')

    try:
        async_to_sync(channel_layer.group_send)(
            'expenses_updates',
            {
                'type': 'expense_update',
                'html': payload
            }
        )
    except Exception as e:
        audit_logger.warning(f"WebSocket send error on expense save: {e}")

@receiver(post_delete, sender=Expense)
def expense_deleted(sender, instance, **kwargs):
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    payload = f'<tr id="expense-{instance.id}" hx-swap-oob="outerHTML"></tr>'
    
    try:
        async_to_sync(channel_layer.group_send)(
            'expenses_updates',
            {
                'type': 'expense_update',
                'html': payload
            }
        )
    except Exception as e:
        audit_logger.warning(f"WebSocket send error on expense delete: {e}")


# ==========================================
# 2. Authentication Audit Logging
# ==========================================
@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    ip = get_client_ip(request)
    msg = f"Inicio de sesión exitoso para @{user.username} desde IP: {ip}"
    AuditLog.objects.create(
        user=user,
        action="Inicio de Sesión",
        entity_name="Auth",
        entity_id=str(user.pk),
        description=msg
    )
    audit_logger.info(f"[AUTH LOGIN] {msg}")

@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    ip = get_client_ip(request)
    username = user.username if user else 'Desconocido'
    msg = f"Cierre de sesión de @{username} desde IP: {ip}"
    AuditLog.objects.create(
        user=user,
        action="Cierre de Sesión",
        entity_name="Auth",
        entity_id=str(user.pk) if user else "",
        description=msg
    )
    audit_logger.info(f"[AUTH LOGOUT] {msg}")

@receiver(user_login_failed)
def log_user_login_failed(sender, credentials, request, **kwargs):
    ip = get_client_ip(request)
    username = credentials.get('username', 'Desconocido') if credentials else 'Desconocido'
    msg = f"Intento fallido de inicio de sesión para el usuario '{username}' desde IP: {ip}"
    AuditLog.objects.create(
        user=None,
        action="Fallo de Autenticación",
        entity_name="Auth",
        entity_id=str(username)[:100],
        description=msg
    )
    audit_logger.warning(f"[AUTH FAILED] {msg}")


# ==========================================
# 3. Model Operational Audit Logging
# ==========================================
@receiver(post_save, sender=SpecialistCandidate)
def audit_specialist_saved(sender, instance, created, **kwargs):
    user = get_request_user()
    action = "Creación de Especialista" if created else "Actualización de Especialista"
    desc = f"{'Registrado' if created else 'Actualizado'} especialista {instance.full_name} (RUT: {instance.rut}) - Categoría: {instance.get_category_code_display()}"
    AuditLog.objects.create(
        user=user,
        action=action,
        entity_name="SpecialistCandidate",
        entity_id=str(instance.pk),
        description=desc
    )
    audit_logger.info(f"[AUDIT] {action}: {desc} by {user.username if user else 'Sistema'}")

@receiver(post_delete, sender=SpecialistCandidate)
def audit_specialist_deleted(sender, instance, **kwargs):
    user = get_request_user()
    desc = f"Eliminado especialista {instance.full_name} (RUT: {instance.rut})"
    AuditLog.objects.create(
        user=user,
        action="Eliminación de Especialista",
        entity_name="SpecialistCandidate",
        entity_id=str(instance.pk),
        description=desc
    )
    audit_logger.info(f"[AUDIT] Eliminación de Especialista: {desc} by {user.username if user else 'Sistema'}")

@receiver(post_save, sender=Vendor)
def audit_vendor_saved(sender, instance, created, **kwargs):
    user = get_request_user()
    action = "Creación de Proveedor" if created else "Actualización de Proveedor"
    desc = f"{'Registrado' if created else 'Actualizado'} proveedor {instance.name} (RUT: {instance.rut}) - Tipo: {instance.get_provider_type_display()}"
    AuditLog.objects.create(
        user=user,
        action=action,
        entity_name="Vendor",
        entity_id=str(instance.pk),
        description=desc
    )
    audit_logger.info(f"[AUDIT] {action}: {desc}")
