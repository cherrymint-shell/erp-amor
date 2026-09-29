import logging
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from django.template.loader import render_to_string
from simple_history.models import HistoricalRecords

from .models import Expense, ExpenseReport, AuditLog, Vendor, Project
from talent.models import SpecialistCandidate, EvaluationRubric7D
from procurement.models import PurchaseOrder, PurchaseRequisition
from payroll.models import SalarySlip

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
def notify_expenses():
    channel_layer = get_channel_layer()
    if channel_layer:
        try:
            async_to_sync(channel_layer.group_send)('expenses_updates', {'type': 'expense_update'})
        except Exception:
            audit_logger.warning('No fue posible publicar la actualización de gastos.', exc_info=True)


@receiver(post_save, sender=Expense)
@receiver(post_delete, sender=Expense)
def expense_changed(sender, instance, **kwargs):
    from django.db import transaction
    if kwargs.get('signal') is post_save and not kwargs.get('raw'):
        from expenses.services.notifications import sync_expense
        sync_expense(instance)
    transaction.on_commit(notify_expenses)


@receiver(post_save, sender=ExpenseReport)
def expense_report_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        from expenses.services.notifications import sync_expense_report
        sync_expense_report(instance)


@receiver(post_save, sender=PurchaseRequisition)
def requisition_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        from expenses.services.notifications import sync_requisition
        sync_requisition(instance)


@receiver(post_save, sender=PurchaseOrder)
def purchase_order_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        from expenses.services.notifications import sync_purchase_order
        sync_purchase_order(instance)


@receiver(post_save, sender=SalarySlip)
def salary_slip_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        from expenses.services.notifications import sync_salary_slip
        sync_salary_slip(instance)


@receiver(post_save, sender=SpecialistCandidate)
def candidate_work_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        from expenses.services.notifications import sync_candidate
        sync_candidate(instance)


@receiver(post_save, sender=EvaluationRubric7D)
def evaluation_work_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        from expenses.services.notifications import sync_candidate
        sync_candidate(instance.candidate)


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
    update_fields = set(kwargs.get('update_fields') or ())
    if not created and update_fields and update_fields <= {'is_active', 'updated_at'}:
        # The lifecycle service records archive/restore with actor and old/new state.
        return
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
