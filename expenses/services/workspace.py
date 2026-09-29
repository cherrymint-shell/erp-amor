from urllib.parse import parse_qsl

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.urls import reverse

from expenses.models import Expense, Project, SavedView, Vendor
from expenses.permissions import is_admin, is_finance, visible_expenses, visible_projects, visible_purchase_orders, visible_requisitions


VIEW_RULES = {
    'expense_list': ('finance', {'project', 'category', 'status', 'q', 'start_date', 'end_date', 'ordering'}),
    'project_list': ('finance', {'search', 'status', 'ordering'}),
    'expense_report_list': ('finance', {'status', 'q', 'ordering'}),
    'accounts_payable': ('finance', {'q', 'ordering'}),
    'work_inbox': ('finance', {'module', 'priority', 'status', 'ordering'}),
    'procurement:requisition_list': ('procurement', {'q', 'status', 'priority', 'ordering'}),
    'procurement:purchase_order_list': ('procurement', {'q', 'status', 'vendor', 'ordering'}),
    'procurement:three_way_match_list': ('procurement', {'q', 'status', 'ordering'}),
    'payroll:employee_list': ('payroll', {'q', 'status', 'ordering'}),
    'payroll:slip_list': ('payroll', {'q', 'month', 'year', 'status', 'ordering'}),
    'talent:candidate_list': ('talent', {'q', 'category', 'seniority', 'trl', 'status', 'ordering'}),
    'gestion_panel': ('admin', {'section', 'q', 'show_archived', 'ordering'}),
}


def sanitize_saved_view(route_name, raw_query):
    if route_name not in VIEW_RULES:
        raise ValidationError('Esta pantalla no admite vistas guardadas.')
    module, allowed = VIEW_RULES[route_name]
    pairs = parse_qsl(raw_query.lstrip('?'), keep_blank_values=False, max_num_fields=30)
    params = {}
    for key, value in pairs:
        if key in allowed and len(value) <= 200:
            params[key] = value
    return module, params


def saved_view_url(view):
    from urllib.parse import urlencode
    query = urlencode(view.query_params)
    return f"{reverse(view.route_name)}?{query}" if query else reverse(view.route_name)


def search_workspace(user, query, limit=8):
    """Permission-scoped global search. Each result contains only display metadata."""
    query = query.strip()[:100]
    if len(query) < 2:
        return []
    groups = []

    expenses = visible_expenses(user, Expense.objects.select_related('project', 'vendor')).filter(
        Q(expense_code__icontains=query) | Q(document_number__icontains=query) |
        Q(description__icontains=query) | Q(vendor__name__icontains=query)
    )[:limit]
    groups.append(('Gastos', [
        {'title': str(item.expense_code), 'subtitle': item.description, 'meta': item.get_approval_status_display(),
         'url': reverse('expense_edit', args=[item.pk])} for item in expenses
    ]))

    projects = visible_projects(user, Project.objects.all()).filter(
        Q(code__icontains=query) | Q(name__icontains=query) | Q(aliases__value__icontains=query)
    ).distinct()[:limit]
    groups.append(('Proyectos', [
        {'title': item.code, 'subtitle': item.name, 'meta': item.get_status_display(),
         'url': reverse('project_detail', args=[item.pk])} for item in projects
    ]))

    if is_finance(user):
        vendors = Vendor.objects.filter(is_active=True).filter(Q(rut__icontains=query) | Q(name__icontains=query))[:limit]
        groups.append(('Proveedores', [
            {'title': item.rut, 'subtitle': item.name, 'meta': 'Proveedor',
             'url': reverse('vendor_edit', args=[item.pk])} for item in vendors
        ]))

    from procurement.models import PurchaseOrder, PurchaseRequisition
    requisitions = visible_requisitions(user, PurchaseRequisition.objects.select_related('project')).filter(
        Q(code__icontains=query) | Q(purpose__icontains=query)
    )[:limit]
    orders = visible_purchase_orders(user, PurchaseOrder.objects.select_related('vendor')).filter(
        Q(code__icontains=query) | Q(vendor__name__icontains=query)
    )[:limit]
    groups.append(('Compras', [
        *[{'title': row.code, 'subtitle': row.purpose, 'meta': row.get_status_display(), 'url': reverse('procurement:requisition_detail', args=[row.pk])} for row in requisitions],
        *[{'title': row.code, 'subtitle': row.vendor.name, 'meta': row.get_status_display(), 'url': reverse('procurement:purchase_order_detail', args=[row.pk])} for row in orders],
    ][:limit]))

    from talent.models import SpecialistCandidate
    candidates = SpecialistCandidate.objects.filter(
        Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(rut__icontains=query) |
        Q(specialty_title__icontains=query)
    )[:limit]
    groups.append(('Talento', [
        {'title': row.full_name, 'subtitle': row.specialty_title, 'meta': row.get_status_display(),
         'url': reverse('talent:candidate_detail', args=[row.pk])} for row in candidates
    ]))

    if is_finance(user):
        from payroll.models import EmployeeProfile
        employees = EmployeeProfile.objects.filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(rut__icontains=query) |
            Q(position__icontains=query)
        )[:limit]
        groups.append(('Remuneraciones', [
            {'title': row.full_name, 'subtitle': row.position, 'meta': row.rut,
             'url': reverse('payroll:employee_edit', args=[row.pk])} for row in employees
        ]))

    return [{'label': label, 'items': items} for label, items in groups if items]


def dashboard_persona(user):
    roles = set(user.groups.values_list('name', flat=True))
    if user.is_superuser or 'Administrador' in roles:
        return 'Administración', 'Control del sistema, riesgos operativos y actividad reciente.'
    if 'Administrador Finanzas' in roles:
        return 'Finanzas', 'Pagos, importaciones, rendiciones y cierres pendientes.'
    if roles.intersection({'Director de Proyecto', 'Project Manager'}):
        return 'Dirección de proyectos', 'Presupuesto, compromisos, hitos y aprobaciones de tus proyectos.'
    return 'Equipo EFINTEL', 'Tus registros, pendientes y actividad operativa.'
