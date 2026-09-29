"""Shared pagination and navigation metadata for server-rendered pages."""
from django.core.paginator import Paginator
from django.shortcuts import render as django_render
from django.urls import reverse
from .permissions import is_admin, is_finance
from .models import SavedView, WorkspacePreference
from .services.workspace import VIEW_RULES, saved_view_url

LISTS = {
    'expenses/work_inbox.html': 'notifications',
    'expenses/project_list.html': 'projects', 'expenses/expense_report_list.html': 'reports',
    'expenses/accounts_payable.html': 'debts', 'payroll/employee_list.html': 'employees',
    'payroll/slip_list.html': 'slips', 'payroll/centralization.html': 'entries',
    'procurement/catalog_list.html': 'items', 'procurement/requisition_list.html': 'requisitions',
    'procurement/purchase_order_list.html': 'orders', 'procurement/three_way_match.html': 'matches',
    'talent/candidate_list.html': 'candidates',
}

def render(request, template, context=None, **kwargs):
    context = dict(context or {})
    key = LISTS.get(template)
    if key and key in context:
        items = context[key]
        if hasattr(items, 'ordered') and not items.ordered:
            items = items.order_by('pk')
        page = Paginator(items, 25).get_page(request.GET.get('page'))
        context.update({key: page, 'page_obj': page, 'is_paginated': page.has_other_pages()})
    return django_render(request, template, context, **kwargs)


def navigation(request):
    groups = [
        ('Inicio', [('dashboard', 'Resumen financiero', 'layout-dashboard'), ('work_inbox', 'Pendientes', 'inbox')]),
        ('Finanzas y proyectos', [('expense_list', 'Gastos', 'receipt'), ('expense_report_list', 'Rendiciones', 'files'), ('project_list', 'Proyectos', 'folder-kanban')]),
        ('Operaciones', [('procurement:catalog_list', 'Compras', 'shopping-cart'), ('talent:candidate_list', 'Talento', 'users'), ('taxonomy_dictionary', 'Diccionario', 'book-open')]),
    ]
    if is_finance(request.user):
        groups[1][1].extend([('accounts_payable', 'Cuentas por pagar', 'wallet'), ('f29_simulator', 'Simulador F29', 'calculator')])
        groups[2][1].insert(1, ('payroll:employee_list', 'Remuneraciones', 'briefcase'))
    if is_admin(request.user):
        groups.append(('Administración', [('gestion_panel', 'Gestión ERP', 'settings')]))
    match = request.resolver_match
    name = match.view_name if match else ''
    module = name.split(':')[0] if ':' in name else ''
    active = name
    pending_count = 0
    if request.user.is_authenticated:
        pending_count = request.user.work_notifications.filter(status='UNREAD').count()
    if module == 'procurement': active = 'procurement:catalog_list'
    elif module == 'payroll': active = 'payroll:employee_list'
    elif module == 'talent' and 'dictionary' not in name: active = 'talent:candidate_list'
    elif 'project' in name: active = 'project_list'
    elif 'expense_report' in name: active = 'expense_report_list'
    elif 'expense' in name and name != 'export_expenses_excel': active = 'expense_list'
    title, module_url = 'ERP EFINTEL', '/'
    navigation_groups = []
    for label, links in groups:
        entries = []
        for route, text, icon in links:
            selected = route == active
            url = reverse(route)
            entries.append({
                'url': url, 'label': text, 'icon': icon, 'active': selected,
                'badge': pending_count if route == 'work_inbox' else 0,
            })
            if selected: title, module_url = text, url
        navigation_groups.append({'label': label, 'links': entries})
    saved_views = []
    density = WorkspacePreference.Density.COMPACT
    can_save_current_view = False
    saved_view_module = ''
    if request.user.is_authenticated:
        preference = WorkspacePreference.objects.filter(user=request.user).only('density').first()
        if preference:
            density = preference.density
        if name in VIEW_RULES:
            saved_view_module = VIEW_RULES[name][0]
            can_save_current_view = not (
                (saved_view_module == SavedView.Module.ADMIN and not is_admin(request.user)) or
                (saved_view_module == SavedView.Module.PAYROLL and not is_finance(request.user))
            )
            if can_save_current_view:
                saved_views = list(request.user.saved_views.filter(module=saved_view_module, route_name=name))
                for item in saved_views:
                    item.target_url = saved_view_url(item)
    return {
        'navigation_groups': navigation_groups, 'module_title': title, 'module_url': module_url,
        'erp_admin': is_admin(request.user), 'erp_finance': is_finance(request.user),
        'workspace_density': density, 'saved_views': saved_views,
        'can_save_current_view': can_save_current_view, 'current_route_name': name,
        'current_query_string': request.GET.urlencode(), 'saved_view_module': saved_view_module,
    }
