import csv
import io
import logging

logger = logging.getLogger(__name__)
from decimal import Decimal
from django.views.generic import ListView, CreateView, UpdateView, DeleteView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from .mixins import RoleRequiredMixin

from django.shortcuts import redirect, get_object_or_404
from expenses.ui import render
from .services.excel_service import (
    export_expenses_to_excel,
    generate_expense_template,
    generate_import_error_report,
    import_expenses_from_excel_result,
    preview_expenses_from_excel,
)

from django.contrib.auth.decorators import login_required

from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import PermissionDenied, ValidationError
from django.views.decorators.http import require_GET, require_POST
from .permissions import is_admin, is_finance, visible_projects, can_manage_project
from .services.workflow import transition_expense
from .services.audit import record_state_transition

def admin_or_finance_required(view_func):
    def check_perms(user):
        if not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        groups = user.groups.values_list('name', flat=True)
        return 'Administrador' in groups or 'Administrador Finanzas' in groups
    
    actual_decorator = user_passes_test(
        check_perms,
        login_url='/',  # Redirects to home or login
    )
    return actual_decorator(view_func)

from django.views.decorators.cache import cache_page
from django.contrib.auth import login, authenticate, logout
from django.contrib import messages
from django.db.models import Sum, Count, F
from django.db import connections, transaction
from django.utils import timezone
from datetime import date
from django.http import FileResponse, JsonResponse, HttpResponse
import json
import os
import redis
from django.conf import settings

from .models import Expense, ExpenseExportJob, ExpenseImportJob, Project, Category, SystemSetting, UserProfile, AuditLog, ApprovalStatusEnum, CurrencyEnum, Vendor, Document, TaxTypeEnum
from .forms import ExpenseForm, ProjectForm, SystemSettingForm, ResponsableForm, CategoryForm, VendorForm
from .decorators import role_required
from django.contrib.auth.models import User, Group
from .chile_regions import REGIONS_COMMUNES

def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('dashboard')
        else:
            messages.error(request, 'Usuario o contraseña incorrectos.')
    return render(request, 'registration/login.html')

@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
def dashboard(request):
    today = date.today()
    first_day_of_month = today.replace(day=1)

    total_month_clp = Expense.objects.filter(
        date__gte=first_day_of_month
    ).aggregate(total=Sum('amount_clp'))['total'] or 0

    total_all_clp = Expense.objects.aggregate(
        total=Sum('amount_clp')
    )['total'] or 0

    # Requerimiento 2: Conteo exacto de proyectos reales (excluyendo portafolios)
    from .models import ProjectStatusEnum
    real_projects = Project.objects.filter(parent__parent__isnull=False)
    from django.db.models import Q
    counts = real_projects.aggregate(
        active=Count('pk', filter=Q(status=ProjectStatusEnum.ACTIVO)),
        paused=Count('pk', filter=Q(status=ProjectStatusEnum.PAUSADA)),
        completed=Count('pk', filter=Q(status=ProjectStatusEnum.TERMINADO)),
        draft=Count('pk', filter=Q(status=ProjectStatusEnum.BORRADOR)), total=Count('pk'))
    project_count_active, project_count_paused = counts['active'], counts['paused']
    project_count_completed, project_count_draft = counts['completed'], counts['draft']
    project_count_total = counts['total']

    today_count = Expense.objects.filter(date=today).count()

    recent_expenses = Expense.objects.select_related(
        'project', 'category', 'user', 'responsible_person', 'project__manager'
    ).prefetch_related('documents').order_by('-date', '-pk')[:10]

    # Chart Data: Gastos por Categoría
    cat_expenses = Expense.objects.values('category__name').annotate(total=Sum('amount_clp')).order_by('-total')
    category_labels = [item['category__name'] or 'Sin Categoría' for item in cat_expenses]
    category_data = [float(item['total'] or 0) for item in cat_expenses]

    # Chart Data: Gastos por Proyecto
    proj_expenses = Expense.objects.values('project__name').annotate(total=Sum('amount_clp')).order_by('-total')
    project_labels = [item['project__name'] or 'Sin Proyecto' for item in proj_expenses]
    project_data = [float(item['total'] or 0) for item in proj_expenses]

    context = {
        'total_month': total_month_clp,
        'total_all': total_all_clp,
        'project_count_active': project_count_active,
        'project_count_paused': project_count_paused,
        'project_count_completed': project_count_completed,
        'project_count_draft': project_count_draft,
        'project_count_total': project_count_total,
        'today_count': today_count,
        'recent_expenses': recent_expenses,
        # Legacy chart data (kept for backward compat, not used by new Plotly dashboard)
        'category_labels_json': json.dumps(category_labels),
        'category_data_json': json.dumps(category_data),
        'project_labels_json': json.dumps(project_labels),
        'project_data_json': json.dumps(project_data),
        # Slicer options
        'projects': Project.objects.filter(parent__parent__isnull=False).only('id', 'name', 'code').order_by('name'),
        'categories': Category.objects.filter(children__isnull=True).only('id', 'name').order_by('name'),
    }
    return render(request, 'expenses/dashboard.html', context)


# ──────────────────────────────────────────────────────────────────────────────
# Dashboard Data API  –  serves JSON to the Plotly front-end
# Designed for scalability: uses only ORM aggregations (no Python-side loops),
# supports horizontal scaling (stateless), and respects DB indexes.
# ──────────────────────────────────────────────────────────────────────────────
@login_required
def dashboard_data(request):
    from django.db.models.functions import TruncMonth, TruncYear
    from django.db.models import Q

    qs = Expense.objects.all()

    # ── Apply slicer filters ────────────────────────────────────────────────
    start_date = request.GET.get('start_date')
    end_date   = request.GET.get('end_date')
    project_id = request.GET.get('project_id')
    category_id = request.GET.get('category_id')
    currency   = request.GET.get('currency')
    status     = request.GET.get('approval_status')

    if start_date:
        try:
            qs = qs.filter(date__gte=start_date)
        except Exception:
            pass
    if end_date:
        try:
            qs = qs.filter(date__lte=end_date)
        except Exception:
            pass
    if project_id and project_id.isdigit():
        qs = qs.filter(project_id=project_id)
    if category_id and category_id.isdigit():
        qs = qs.filter(category_id=category_id)
    if currency and currency in ['CLP', 'USD']:
        qs = qs.filter(currency=currency)
    if status:
        qs = qs.filter(approval_status=status)

    # ── Chart 1: Gastos por Categoría (doughnut) ────────────────────────────
    cat_qs = (
        qs.values('category__name')
          .annotate(total=Sum('amount_clp'))
          .order_by('-total')
    )
    category_labels = [r['category__name'] or 'Sin Categoría' for r in cat_qs]
    category_data   = [float(r['total'] or 0) for r in cat_qs]

    # ── Chart 2: Gastos por Proyecto (bar) ─────────────────────────────────
    proj_qs = (
        qs.values('project__code', 'project__name')
          .annotate(total=Sum('amount_clp'))
          .order_by('-total')[:20]   # top 20 for readability
    )
    project_labels = [f"{r['project__code']}" for r in proj_qs]
    project_names  = [r['project__name'] or 'Sin Proyecto' for r in proj_qs]
    project_data   = [float(r['total'] or 0) for r in proj_qs]

    # ── Chart 3: Evolución Mensual (line) ───────────────────────────────────
    monthly_qs = (
        qs.annotate(month=TruncMonth('date'))
          .values('month')
          .annotate(total=Sum('amount_clp'))
          .order_by('month')
    )
    monthly_labels = [r['month'].strftime('%Y-%m') if r['month'] else '' for r in monthly_qs]
    monthly_data   = [float(r['total'] or 0) for r in monthly_qs]

    # ── Chart 4: Distribución por Estado de Aprobación (pie) ───────────────
    status_qs = (
        qs.values('approval_status')
          .annotate(total=Sum('amount_clp'), count=Count('id'))
          .order_by('-total')
    )
    STATUS_LABELS = {
        'EN_REVISION_DOCUMENTAL': 'En Revisión',
        'SOLICITADO_FINANZAS': 'Solicitado Finanzas',
        'LIBERADO_PAGADO': 'Pagado',
        'OBSERVADO_RECHAZADO': 'Rechazado',
    }
    approval_labels = [STATUS_LABELS.get(r['approval_status'], r['approval_status']) for r in status_qs]
    approval_amounts = [float(r['total'] or 0) for r in status_qs]
    approval_counts  = [r['count'] for r in status_qs]

    # ── Chart 5: Gastos por Moneda (bar) ────────────────────────────────────
    currency_qs = (
        qs.values('currency')
          .annotate(total=Sum('amount_clp'))
          .order_by('-total')
    )
    currency_labels = [r['currency'] for r in currency_qs]
    currency_data   = [float(r['total'] or 0) for r in currency_qs]

    # ── Chart 6: Top 10 Proveedores (bar horizontal) ────────────────────────
    vendor_qs = (
        qs.filter(vendor__isnull=False)
          .values('vendor__name')
          .annotate(total=Sum('amount_clp'))
          .order_by('-total')[:10]
    )
    vendor_labels = [r['vendor__name'] for r in vendor_qs]
    vendor_data   = [float(r['total'] or 0) for r in vendor_qs]

    # ── KPIs ────────────────────────────────────────────────────────────────
    kpis = qs.aggregate(
        total_clp=Sum('amount_clp'),
        total_usd=Sum('amount_usd'),
        count=Count('id'),
    )

    payload = {
        'kpis': {
            'total_clp': float(kpis['total_clp'] or 0),
            'total_usd': float(kpis['total_usd'] or 0),
            'count': kpis['count'] or 0,
        },
        'category':  {'labels': category_labels,  'values': category_data},
        'project':   {'labels': project_labels,   'names': project_names,  'values': project_data},
        'monthly':   {'labels': monthly_labels,   'values': monthly_data},
        'approval':  {'labels': approval_labels,  'amounts': approval_amounts, 'counts': approval_counts},
        'currency':  {'labels': currency_labels,  'values': currency_data},
        'vendor':    {'labels': vendor_labels,    'values': vendor_data},
    }
    return JsonResponse(payload)


def filtered_expenses(request, queryset):
    for field, aliases in [('project_id', ('project',)), ('category_id', ('category', 'category_id'))]:
        value = next((request.GET.get(key) for key in aliases if request.GET.get(key)), None)
        if value and value.isdigit():
            queryset = queryset.filter(**{field: value})
    return queryset


class ExpenseListView(LoginRequiredMixin, ListView):
    model = Expense
    template_name = 'expenses/expense_list.html'
    context_object_name = 'expenses'
    paginate_by = 25

    def get_queryset(self):
        queryset = super().get_queryset().select_related('project', 'category', 'user', 'responsible_person', 'vendor', 'project__manager').prefetch_related('documents').order_by('-date', '-pk')
        return filtered_expenses(self.request, queryset)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Solo mostrar centros de costo (sin portafolios padres)
        context['projects'] = Project.objects.filter(parent__parent__isnull=False)
        # Solo mostrar categorías hijas
        context['categories'] = Category.objects.filter(children__isnull=True)
        context['selected_project'] = self.request.GET.get('project')
        context['selected_category'] = self.request.GET.get('category')
        return context


from django.utils.decorators import method_decorator

@method_decorator(transaction.atomic, name='dispatch')
class ExpenseCreateView(LoginRequiredMixin, CreateView):
    model = Expense
    form_class = ExpenseForm
    template_name = 'expenses/expense_form.html'
    success_url = reverse_lazy('expense_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['regions_communes_json'] = json.dumps(REGIONS_COMMUNES)
        return context

    def form_valid(self, form):
        expense = form.save(commit=False)
        expense.user = self.request.user
        
        setting, _ = SystemSetting.objects.get_or_create(id=1)
        if expense.currency == CurrencyEnum.CLP:
            expense.amount_usd = expense.amount_clp / setting.usd_exchange_rate
        else:
            expense.amount_usd = expense.amount_clp
            expense.amount_clp = expense.amount_usd * setting.usd_exchange_rate
            
        expense.save()
        self.object = expense
        
        receipts = self.request.FILES.getlist('receipt')
        if receipts:
            from .models import Document
            import os
            cat_name = expense.category.name if expense.category else 'Evidencia'
            proj_code = expense.project.code if expense.project else 'PROY'
            for idx, f in enumerate(receipts, start=1):
                ext = os.path.splitext(f.name)[1].lower()
                semantic_title = f"{proj_code} · {cat_name} · Doc {idx:02d}{ext}"
                Document.objects.create(
                    expense=expense,
                    file=f,
                    title=semantic_title,
                    uploaded_by=self.request.user,
                    file_type='application/pdf' if ext == '.pdf' else 'image'
                )
                
        AuditLog.objects.create(
            user=self.request.user,
            action="Gasto Creado",
            entity_name="Expense",
            entity_id=expense.expense_code,
            description=f"Se creó el gasto por {expense.amount_clp} CLP"
        )
        messages.success(self.request, 'Gasto registrado exitosamente.')
        from django.http import HttpResponseRedirect
        return HttpResponseRedirect(self.get_success_url())


@login_required
@transaction.atomic
def expense_edit(request, pk):
    expense = get_object_or_404(Expense.objects.select_for_update(), pk=pk)
    user_groups = request.user.groups.values_list('name', flat=True)
    if not (request.user.is_superuser or 'Administrador' in user_groups or expense.user == request.user):
        messages.error(request, 'No tienes permisos para editar este gasto.')
        return redirect('expense_list')

    if expense.approval_status in [ApprovalStatusEnum.SOLICITADO_FINANZAS, ApprovalStatusEnum.LIBERADO_PAGADO]:
        messages.error(request, 'Gasto bloqueado. No puedes editar un comprobante que ya está en finanzas o pagado.')
        return redirect('expense_list')

    old_amount = expense.amount_clp

    if request.method == 'POST':
        form = ExpenseForm(request.POST, request.FILES, instance=expense)
        if form.is_valid():
            exp = form.save(commit=False)
            setting, _ = SystemSetting.objects.get_or_create(id=1)
            exp.amount_usd = exp.amount_clp / setting.usd_exchange_rate
            
            # Reset status if it was rejected
            if exp.approval_status == ApprovalStatusEnum.OBSERVADO_RECHAZADO:
                exp.approval_status = ApprovalStatusEnum.EN_REVISION
            
            exp.save()
            
            receipts = request.FILES.getlist('receipt')
            if receipts:
                from .models import Document
                import os
                cat_name = exp.category.name if exp.category else 'Evidencia'
                proj_code = exp.project.code if exp.project else 'PROY'
                existing_count = exp.documents.count()
                for idx, f in enumerate(receipts, start=existing_count + 1):
                    ext = os.path.splitext(f.name)[1].lower()
                    semantic_title = f"{proj_code} · {cat_name} · Doc {idx:02d}{ext}"
                    Document.objects.create(
                        expense=exp,
                        file=f,
                        title=semantic_title,
                        uploaded_by=request.user,
                        file_type='application/pdf' if ext == '.pdf' else 'image'
                    )
            
            AuditLog.objects.create(
                user=request.user,
                action="Gasto Editado",
                entity_name="Expense",
                entity_id=exp.expense_code,
                field_changed="amount_clp",
                old_value=str(old_amount),
                new_value=str(exp.amount_clp),
                description=f"Se editó el monto del gasto"
            )
            messages.success(request, 'Gasto actualizado exitosamente.')
            return redirect('expense_list')
    else:
        form = ExpenseForm(instance=expense)
        
    context = {
        'form': form,
        'regions_communes_json': json.dumps(REGIONS_COMMUNES)
    }
    return render(request, 'expenses/expense_form.html', context)


@login_required
@transaction.atomic
def expense_delete(request, pk):
    expense = get_object_or_404(Expense.objects.select_for_update(), pk=pk)
    user_groups = request.user.groups.values_list('name', flat=True)
    if not (request.user.is_superuser or 'Administrador' in user_groups):
        messages.error(request, 'Solo administradores pueden eliminar gastos.')
        return redirect('expense_list')

    if expense.approval_status in [ApprovalStatusEnum.SOLICITADO_FINANZAS, ApprovalStatusEnum.LIBERADO_PAGADO]:
        messages.error(request, 'Gasto bloqueado. No puedes eliminar un comprobante que ya está en finanzas o pagado.')
        return redirect('expense_list')

    if request.method == 'POST':
        code = expense.expense_code
        expense.delete()
        AuditLog.objects.create(
            user=request.user,
            action="Gasto Eliminado",
            entity_name="Expense",
            entity_id=code,
            description="Se eliminó el gasto de la base de datos"
        )
        messages.success(request, 'Gasto eliminado.')
    return redirect('expense_list')


# Flujo de 3 pasos
@login_required
@require_POST
@transaction.atomic
def approve_expense(request, pk, action):
    expense = get_object_or_404(Expense.objects.select_for_update(), pk=pk)
    if expense.report_id:
        report = ExpenseReport.objects.get(pk=expense.report_id)
        if report.status not in (ExpenseReportStatusEnum.BORRADOR, ExpenseReportStatusEnum.OBSERVADO):
            messages.error(request, 'Gestiona este gasto desde su rendición para mantener sus estados sincronizados.')
            return redirect('expense_report_detail', pk=report.pk)
    try:
        transition_expense(expense, request.user, action, request.POST.get('reason', ''))
        messages.success(request, expense.get_approval_status_display())
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    return redirect('expense_list')


@login_required
def export_expenses_csv(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="Gastos_EFINTEL_{date.today()}.csv"'

    writer = csv.writer(response, delimiter=';')
    writer.writerow([
        'ID_Gasto', 'Codigo_Transaccion', 'Fecha', 'Proyecto_Codigo', 'Proyecto_Nombre',
        'Monto_CLP', 'Monto_USD', 'Moneda_Original', 'Estado_Aprobacion', 
        'Responsable', 'Detalle', 'Region', 'Comuna', 'Proveedor'
    ])

    expenses = filtered_expenses(request, Expense.objects.all()).select_related('project', 'responsible_person', 'vendor')
    for exp in expenses:
        writer.writerow([
            exp.id,
            exp.expense_code,
            exp.date,
            exp.project.code if exp.project else '',
            exp.project.name if exp.project else '',
            exp.amount_clp,
            exp.amount_usd,
            exp.currency,
            exp.get_approval_status_display(),
            exp.responsible_person.username if exp.responsible_person else '',
            exp.description,
            exp.region,
            exp.comuna,
            exp.vendor
        ])

    AuditLog.objects.create(
        user=request.user,
        action="EXPORT_CSV",
        description="Se descargó la matriz de gastos en formato CSV."
    )

    return response


@login_required
@role_required('Administrador', 'Administrador Finanzas')
def export_bank_transfer_csv(request):
    # Get all expenses requested for payment that are linked to a vendor
    pending_expenses = Expense.objects.filter(
        approval_status=ApprovalStatusEnum.SOLICITADO_FINANZAS, 
        vendor__isnull=False
    )
    
    # Group debts by vendor to perform single bank transfer per supplier
    debts = pending_expenses.values(
        'vendor__id', 'vendor__rut', 'vendor__name', 'vendor__bank', 'vendor__account_type', 'vendor__account_number'
    ).annotate(
        total_clp=Sum('total_amount_clp'),
        total_usd=Sum('amount_usd'),
        expense_count=Count('id')
    ).order_by('vendor__name')

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="Nomina_Transferencias_{date.today()}.csv"'

    # Write BOM for Excel Spanish compatibility
    response.write('\ufeff'.encode('utf-8'))

    writer = csv.writer(response, delimiter=';')
    writer.writerow([
        'RUT Proveedor', 'Nombre / Razón Social', 'Banco', 'Tipo Cuenta', 
        'Número Cuenta', 'Monto Transferir (CLP)', 'Monto Transferir (USD)', 
        'Comprobantes Pendientes', 'Glosa / Comentario'
    ])

    for debt in debts:
        writer.writerow([
            debt['vendor__rut'],
            debt['vendor__name'],
            debt['vendor__bank'] or 'No Registrado',
            debt['vendor__account_type'] or 'No Registrado',
            debt['vendor__account_number'] or 'No Registrado',
            int(debt['total_clp']),
            round(debt['total_usd'], 2),
            debt['expense_count'],
            'Pago Facturas Pendientes EFINTEL ERP'
        ])

    AuditLog.objects.create(
        user=request.user,
        action="EXPORT_BANK_TRANSFER",
        description="Se exportó la nómina bancaria de transferencias a proveedores."
    )

    return response


@login_required
def project_list(request):
    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups or 'Administrador Finanzas' in user_groups
    is_pm = 'Director de Proyecto' in user_groups or 'Project Manager' in user_groups

    projects = visible_projects(request.user, Project.objects.all()).annotate(
        expense_count=Count('expenses', distinct=True),
    ).select_related('manager', 'category', 'parent').prefetch_related('phases').filter(
        parent__parent__isnull=False
    ).order_by('-created_at')

    # If PM and not admin, show managed or assigned projects
    from django.db.models import Q
    if is_pm and not is_admin:
        projects = projects.filter(Q(manager=request.user) | Q(created_by=request.user))

    # Filters
    status_filter = request.GET.get('status')
    search_query = request.GET.get('search')

    if status_filter:
        projects = projects.filter(status=status_filter)
    if search_query:
        projects = projects.filter(Q(name__icontains=search_query) | Q(code__icontains=search_query))


    # Requerimiento 2: Conteos exactos por estado
    from .models import ProjectStatusEnum
    from django.db.models import Q
    counts = projects.aggregate(
        active=Count('pk', filter=Q(status=ProjectStatusEnum.ACTIVO)),
        paused=Count('pk', filter=Q(status=ProjectStatusEnum.PAUSADA)),
        completed=Count('pk', filter=Q(status=ProjectStatusEnum.TERMINADO)),
        draft=Count('pk', filter=Q(status=ProjectStatusEnum.BORRADOR)), total=Count('pk'))
    project_count_active, project_count_paused = counts['active'], counts['paused']
    project_count_completed, project_count_draft = counts['completed'], counts['draft']
    project_count_total = counts['total']
    from .services.project_budget import get_project_budget_summaries
    project_rows = list(projects)
    budget_summaries = get_project_budget_summaries(project_rows)
    for project in project_rows:
        project.budget_summary = budget_summaries[project.pk]

    context = {
        'projects': project_rows,
        'is_admin': is_admin,
        'is_pm': is_pm,
        'project_count_active': project_count_active,
        'project_count_paused': project_count_paused,
        'project_count_completed': project_count_completed,
        'project_count_draft': project_count_draft,
        'project_count_total': project_count_total,
    }
    return render(request, 'expenses/project_list.html', context)


@login_required
@role_required('Administrador')
def gestion_panel(request):
    projects = Project.objects.all().select_related('manager', 'created_by', 'parent', 'category')
    categories = Category.objects.all().select_related('parent')
    vendors = Vendor.objects.all()
    responsables = User.objects.all().select_related('profile').prefetch_related('groups', 'profile__specialties')
    settings_obj, _ = SystemSetting.objects.get_or_create(id=1)
    logs = AuditLog.objects.all().select_related('user')[:100]

    context = {
        'projects': projects,
        'categories': categories,
        'vendors': vendors,
        'responsables': responsables,
        'settings': settings_obj,
        'logs': logs,
    }
    return render(request, 'expenses/gestion.html', context)


@login_required
@role_required('Administrador')
def settings_edit(request):
    setting, _ = SystemSetting.objects.get_or_create(id=1)
    if request.method == 'POST':
        form = SystemSettingForm(request.POST, instance=setting)
        if form.is_valid():
            form.save()
            messages.success(request, 'Configuración actualizada.')
            return redirect('gestion_panel')
    else:
        form = SystemSettingForm(instance=setting)
    return render(request, 'expenses/settings_form.html', {'form': form})


@login_required
def project_detail(request, pk):
    """
    Requerimiento 9 & 10: Detalle del Proyecto con Presupuesto asignado, Forma de pago,
    Ingresos, Egresos, Saldo neto y Fases de pago con saldo a favor (+ / -).
    """
    project = get_object_or_404(
        visible_projects(request.user, Project.objects.all()).select_related('manager', 'category', 'parent', 'created_by')
        .prefetch_related('phases', 'expenses__vendor', 'expenses__documents', 'purchase_orders'),
        pk=pk
    )

    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups or 'Administrador Finanzas' in user_groups
    is_pm = can_manage_project(request.user, project)

    phases = project.phases.all()
    expenses = project.expenses.select_related('vendor', 'category', 'user').order_by('-date')

    from .services.project_budget import get_project_budget_summary
    budget_summary = get_project_budget_summary(project)
    total_income = project.total_income_clp or Decimal('0.00')
    total_expenses = budget_summary['paid_clp']
    net_balance = budget_summary['net_balance_clp']
    budget_balance = budget_summary['remaining_clp']

    context = {
        'project': project,
        'phases': phases,
        'expenses': expenses,
        'total_income': total_income,
        'total_expenses': total_expenses,
        'net_balance': net_balance,
        'budget_balance': budget_balance,
        'budget_summary': budget_summary,
        'is_admin': is_admin,
        'is_pm': is_pm,
    }
    return render(request, 'expenses/project_detail.html', context)


@login_required
def project_add_phase(request, pk):
    """
    Requerimiento 10: Agregar / actualizar fases de pago para un proyecto.
    """
    project = get_object_or_404(visible_projects(request.user, Project.objects.all()), pk=pk)
    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups
    if not can_manage_project(request.user, project):
        messages.error(request, 'No tienes permisos para modificar las fases de este proyecto.')
        return redirect('project_detail', pk=pk)

    from .forms import ProjectPhaseForm
    if request.method == 'POST':
        form = ProjectPhaseForm(request.POST)
        if form.is_valid():
            phase = form.save(commit=False)
            phase.project = project
            phase.save()
            messages.success(request, f"Fase {phase.phase_number} ({phase.name}) agregada al proyecto.")
            return redirect('project_detail', pk=pk)
    else:
        next_num = project.phases.count() + 1
        form = ProjectPhaseForm(initial={'phase_number': next_num})

    return render(request, 'expenses/project_phase_form.html', {'form': form, 'project': project})


@login_required
def project_create(request):
    """
    Requerimiento 8: Creación progresiva para director de proyectos y RBAC granular.
    """
    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups
    is_pm = 'Director de Proyecto' in user_groups or 'Project Manager' in user_groups or is_admin

    if not is_pm:
        messages.error(request, 'No tienes permisos para crear proyectos.')
        return redirect('project_list')

    if request.method == 'POST':
        form = ProjectForm(request.POST)
        from .forms import ProjectAliasFormSet
        alias_formset = ProjectAliasFormSet(request.POST, instance=form.instance)
        if form.is_valid() and alias_formset.is_valid():
            with transaction.atomic():
                project = form.save(commit=False)
                project.created_by = request.user
                if not project.manager and is_pm and not is_admin:
                    project.manager = request.user
                project.save()
                alias_formset.instance = project
                alias_formset.save()
            messages.success(request, f"Proyecto {project.code} - {project.name} creado exitosamente.")
            return redirect('project_detail', pk=project.pk)
    else:
        # Default code generation
        count = Project.objects.count() + 1
        default_code = f"PROY-2026-{count:03d}"
        form = ProjectForm(initial={'code': default_code, 'manager': request.user})
        from .forms import ProjectAliasFormSet
        alias_formset = ProjectAliasFormSet(instance=form.instance)

    return render(request, 'expenses/project_form.html', {
        'form': form,
        'alias_formset': alias_formset,
        'title': 'Nuevo Proyecto / Centro de Costo',
    })


@login_required
def project_edit(request, pk):
    project = get_object_or_404(visible_projects(request.user, Project.objects.all()), pk=pk)
    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups
    is_pm = can_manage_project(request.user, project) or is_admin

    if not is_pm:
        messages.error(request, 'No tienes permisos para editar este proyecto.')
        return redirect('project_list')

    from .forms import ProjectAliasFormSet
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        alias_formset = ProjectAliasFormSet(request.POST, instance=form.instance)
        if form.is_valid() and alias_formset.is_valid():
            with transaction.atomic():
                form.save()
                alias_formset.save()
            messages.success(request, f"Proyecto {project.code} actualizado exitosamente.")
            return redirect('project_detail', pk=project.pk)
    else:
        form = ProjectForm(instance=project)
        alias_formset = ProjectAliasFormSet(instance=project)

    return render(request, 'expenses/project_form.html', {
        'form': form,
        'alias_formset': alias_formset,
        'project': project,
        'title': f'Editar Proyecto: {project.code}',
    })


@login_required
@role_required('Administrador')
def project_delete(request, pk):
    project = get_object_or_404(visible_projects(request.user, Project.objects.all()), pk=pk)
    if request.method == 'POST':
        project.delete()
        messages.success(request, 'Proyecto eliminado.')
    return redirect('project_list')


@login_required
@role_required('Administrador')
def category_create(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Categoría creada exitosamente.')
            return redirect('gestion_panel')
    else:
        form = CategoryForm()
    return render(request, 'expenses/category_form.html', {'form': form})


@login_required
@role_required('Administrador')
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            messages.success(request, 'Categoría actualizada exitosamente.')
            return redirect('gestion_panel')
    else:
        form = CategoryForm(instance=category)
    return render(request, 'expenses/category_form.html', {'form': form})


@login_required
@role_required('Administrador')
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == 'POST':
        category.delete()
        messages.success(request, 'Categoría eliminada.')
    return redirect('gestion_panel')


@login_required
def vendor_create(request):
    """
    Requerimiento 6: Plan de mitigación de errores para registro de proveedores.
    Preserva datos en borrador (session/context) si ocurre un fallo o error de validación.
    """
    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups or 'Administrador Finanzas' in user_groups
    if not is_admin:
        messages.error(request, 'No tienes permisos para registrar proveedores.')
        return redirect('dashboard')

    draft_data = request.session.get('vendor_draft', {})

    if request.method == 'POST':
        form = VendorForm(request.POST)
        if form.is_valid():
            vendor = form.save()
            if 'vendor_draft' in request.session:
                del request.session['vendor_draft']
            messages.success(request, f"Proveedor {vendor.rut} - {vendor.name} registrado exitosamente.")
            return redirect('gestion_panel')
        else:
            # Save POST data into session as draft mitigation
            request.session['vendor_draft'] = request.POST.dict()
            messages.warning(request, "Error en el formulario. Los datos ingresados han sido preservados para prevenir pérdida de información.")
    else:
        initial = draft_data if draft_data else None
        form = VendorForm(initial=initial)

    return render(request, 'expenses/vendor_form.html', {'form': form, 'title': 'Nuevo Proveedor', 'has_draft': bool(draft_data)})


@login_required
def vendor_edit(request, pk):
    vendor = get_object_or_404(Vendor, pk=pk)
    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups or 'Administrador Finanzas' in user_groups
    if not is_admin:
        messages.error(request, 'No tienes permisos para editar proveedores.')
        return redirect('dashboard')

    if request.method == 'POST':
        form = VendorForm(request.POST, instance=vendor)
        if form.is_valid():
            form.save()
            messages.success(request, f"Proveedor {vendor.rut} actualizado exitosamente.")
            return redirect('gestion_panel')
        else:
            messages.warning(request, "Error de validación al actualizar el proveedor. Se conservan los cambios parciales.")
    else:
        form = VendorForm(instance=vendor)

    return render(request, 'expenses/vendor_form.html', {'form': form, 'title': f'Editar Proveedor: {vendor.rut}'})


@login_required
@role_required('Administrador')
def vendor_delete(request, pk):
    vendor = get_object_or_404(Vendor, pk=pk)
    if request.method == 'POST':
        vendor.delete()
        messages.success(request, 'Proveedor eliminado.')
    return redirect('gestion_panel')


@login_required
@role_required('Administrador')
def responsable_create(request):
    if request.method == 'POST':
        form = ResponsableForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Responsable creado exitosamente.')
            return redirect('gestion_panel')
    else:
        form = ResponsableForm()
    return render(request, 'expenses/responsable_form.html', {'form': form})


@login_required
@role_required('Administrador')
def responsable_edit(request, pk):
    user = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        form = ResponsableForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Responsable actualizado exitosamente.')
            return redirect('gestion_panel')
    else:
        form = ResponsableForm(instance=user)
    return render(request, 'expenses/responsable_form.html', {'form': form, 'edit_mode': True, 'target_user': user})


@login_required
@role_required('Administrador')
def responsable_delete(request, pk):
    user = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        user.delete()
        messages.success(request, 'Responsable eliminado.')
    return redirect('gestion_panel')


from django.db.models import Sum, Count

@login_required
@admin_or_finance_required
def accounts_payable(request):
    user_groups = request.user.groups.values_list('name', flat=True)
    is_finanzas = 'Administrador Finanzas' in user_groups or request.user.is_superuser or 'Administrador' in user_groups
    if not is_finanzas:
        messages.error(request, 'No tienes permisos para ver Cuentas por Pagar.')
        return redirect('dashboard')
        
    debts = Expense.objects.filter(approval_status=ApprovalStatusEnum.SOLICITADO_FINANZAS).exclude(vendor__isnull=True).values(
        'vendor__id', 'vendor__rut', 'vendor__name', 'vendor__bank', 'vendor__account_type', 'vendor__account_number'
    ).annotate(
        total_clp=Sum('total_amount_clp'),
        total_usd=Sum('amount_usd'),
        expense_count=Count('id')
    ).order_by('-total_clp')
    
    return render(request, 'expenses/accounts_payable.html', {'debts': debts})



@login_required
def delete_document(request, pk):
    if request.method in ['POST', 'DELETE']:
        doc = get_object_or_404(Document, pk=pk)
        
        # Permissions check
        user_groups = request.user.groups.values_list('name', flat=True)
        if not (request.user.is_superuser or 'Administrador' in user_groups or doc.expense.user == request.user):
            if request.headers.get('HX-Request'):
                return HttpResponse("No tienes permisos para eliminar este documento.", status=403)
            return JsonResponse({'success': False, 'error': 'No tienes permisos para eliminar este documento.'}, status=403)
            
        # Status check
        if doc.expense.approval_status in [ApprovalStatusEnum.SOLICITADO_FINANZAS, ApprovalStatusEnum.LIBERADO_PAGADO]:
            if request.headers.get('HX-Request'):
                return HttpResponse("No puedes eliminar evidencias de un gasto en finanzas o pagado.", status=400)
            return JsonResponse({'success': False, 'error': 'No puedes eliminar evidencias de un gasto en finanzas o pagado.'}, status=400)
            
        # Delete file safely across local filesystem and S3 storage
        if doc.file:
            try:
                doc.file.delete(save=False)
            except Exception as e:
                logger.error(f"Error removing file from storage: {e}", exc_info=True)
                
        # Delete object from database
        doc.delete()
        
        if request.headers.get('HX-Request'):
            return HttpResponse("", status=200)
        return JsonResponse({'success': True, 'message': 'Evidencia eliminada correctamente.'})
    return JsonResponse({'success': False, 'error': 'Método no permitido.'}, status=405)


# ----------------- EXPENSE REPORTS (RENDICIONES AGRUPADAS) -----------------
from .models import ExpenseReport, VehicleLog, ExpenseReportStatusEnum
from .forms import ExpenseReportForm, VehicleLogForm
from .services.sii import SIIService

@login_required
def expense_report_list(request):
    reports = ExpenseReport.objects.select_related('user', 'project', 'approved_by').prefetch_related('expenses').all()
    
    # Filter by user if not admin
    user_groups = request.user.groups.values_list('name', flat=True)
    is_admin = request.user.is_superuser or 'Administrador' in user_groups or 'Administrador Finanzas' in user_groups
    
    status_filter = request.GET.get('status')
    if status_filter:
        reports = reports.filter(status=status_filter)
        
    return render(request, 'expenses/expense_report_list.html', {
        'reports': reports,
        'selected_status': status_filter,
        'is_admin': is_admin,
    })

@login_required
def expense_report_create(request):
    if request.method == 'POST':
        form = ExpenseReportForm(request.POST)
        if form.is_valid():
            rep = form.save(commit=False)
            rep.user = request.user
            from uuid import uuid4
            rep.report_code = f"EXP-REP-{date.today().year}-{uuid4().hex[:12]}"
            rep.status = ExpenseReportStatusEnum.BORRADOR
            rep.save()
            messages.success(request, f"Informe de Rendición {rep.report_code} creado exitosamente. Ahora puede adjuntar gastos.")
            return redirect('expense_report_detail', pk=rep.pk)
    else:
        form = ExpenseReportForm()
    return render(request, 'expenses/expense_report_form.html', {'form': form, 'title': 'Nuevo Informe de Rendición de Gastos'})

@login_required
def expense_report_detail(request, pk):
    report = get_object_or_404(ExpenseReport.objects.select_related('user', 'project', 'approved_by').prefetch_related('expenses__vendor', 'expenses__category', 'expenses__documents', 'expenses__vehicle_log'), pk=pk)
    
    # Available standalone expenses for this project and user
    available_expenses = Expense.objects.filter(
        report__isnull=True,
        user=report.user,
        project=report.project, approval_status=ApprovalStatusEnum.EN_REVISION
    ).order_by('-date')

    return render(request, 'expenses/expense_report_detail.html', {
        'report': report,
        'available_expenses': available_expenses,
    })

@login_required
@require_POST
@transaction.atomic
def expense_report_action(request, pk, action):
    report = get_object_or_404(ExpenseReport.objects.select_for_update(), pk=pk)
    owner = report.user_id == request.user.pk or is_admin(request.user)
    finance = is_finance(request.user)
    editable = report.status in (ExpenseReportStatusEnum.BORRADOR, ExpenseReportStatusEnum.OBSERVADO)
    if action in ('submit', 'add_expense', 'remove_expense'):
        if not owner:
            raise PermissionDenied
        valid_state = editable
    elif action in ('approve', 'observe', 'reimburse'):
        if not finance:
            raise PermissionDenied
        valid_state = report.status == (ExpenseReportStatusEnum.APROBADO if action == 'reimburse' else ExpenseReportStatusEnum.ENVIADO)
    else:
        return HttpResponse('Acción desconocida.', status=400)
    if not valid_state:
        messages.error(request, 'La rendición cambió de estado o esta acción ya fue realizada.')
        return redirect('expense_report_detail', pk=pk)
    old_status = report.status
    changed_expense = None
    expenses = list(report.expenses.select_for_update().order_by('project_id', 'pk'))
    if action in ('add_expense', 'remove_expense'):
        try:
            expense_id = int(request.POST.get('expense_id', ''))
        except ValueError:
            return HttpResponse('Selecciona un gasto válido.', status=400)
        qs = Expense.objects.select_for_update().filter(pk=expense_id, user=report.user,
                project=report.project, approval_status__in=[ApprovalStatusEnum.EN_REVISION, ApprovalStatusEnum.OBSERVADO_RECHAZADO])
        qs = qs.filter(report__isnull=True) if action == 'add_expense' else qs.filter(report=report)
        expense = get_object_or_404(qs)
        changed_expense = expense
        expense.report = report if action == 'add_expense' else None
        expense.save(update_fields=['report'])
    else:
        expected = ApprovalStatusEnum.SOLICITADO_FINANZAS if action == 'reimburse' else ApprovalStatusEnum.EN_REVISION
        if action != 'observe' and (not expenses or any(e.approval_status != expected for e in expenses)):
            messages.error(request, 'Revisa los gastos: la rendición debe contener comprobantes en el estado correspondiente.')
            return redirect('expense_report_detail', pk=pk)
        if action == 'submit':
            report.status = ExpenseReportStatusEnum.ENVIADO
        elif action == 'approve':
            report.status = ExpenseReportStatusEnum.APROBADO
            report.approved_by, report.approved_at = request.user, timezone.now()
            for expense in expenses:
                expense.approval_status = ApprovalStatusEnum.SOLICITADO_FINANZAS
                expense.elevated_by = request.user
                expense.save()
        elif action == 'reimburse':
            for expense in expenses:
                transition_expense(expense, request.user, 'pagar')
            report.status = ExpenseReportStatusEnum.REEMBOLSADO
        elif action == 'observe':
            reason = request.POST.get('reason', '').strip()
            if not reason:
                messages.error(request, 'Indica el motivo de la observación.')
                return redirect('expense_report_detail', pk=pk)
            report.status = ExpenseReportStatusEnum.OBSERVADO
            report.notes += f"\n{request.user.username}: {reason}"
        report.save()
    if action in ('add_expense', 'remove_expense'):
        AuditLog.objects.create(
            user=request.user,
            action='ADD_EXPENSE' if action == 'add_expense' else 'REMOVE_EXPENSE',
            entity_name='ExpenseReport',
            entity_id=report.report_code,
            field_changed='expenses',
            old_value='sin rendición' if action == 'add_expense' else report.report_code,
            new_value=report.report_code if action == 'add_expense' else 'sin rendición',
            description=f'Gasto {changed_expense.expense_code} asociado/desasociado.',
        )
    else:
        record_state_transition(
            request.user,
            'ExpenseReport',
            report.report_code,
            action.upper(),
            old_status,
            report.status,
            request.POST.get('reason', '') if action == 'observe' else '',
        )
    messages.success(request, 'Rendición actualizada.')
    return redirect('expense_report_detail', pk=pk)

# API / AJAX helper for SII RUT check, taxpayer info & tax calculation
@login_required
def api_sii_validate_rut(request):
    rut = request.GET.get('rut', '')
    is_valid, formatted = SIIService.validate_rut(rut)
    return JsonResponse({'valid': is_valid, 'formatted': formatted})


@login_required
@require_GET
def project_purchase_orders(request, project_id):
    get_object_or_404(
        visible_projects(request.user, Project.objects.filter(parent__parent__isnull=False)),
        pk=project_id,
    )
    from procurement.models import PurchaseOrder, PurchaseOrderStatusEnum
    orders = PurchaseOrder.objects.filter(project_id=project_id).exclude(
        status=PurchaseOrderStatusEnum.CANCELADA,
    )
    vendor_id = request.GET.get('vendor')
    if vendor_id and vendor_id.isdigit():
        orders = orders.filter(vendor_id=vendor_id)
    return JsonResponse({
        'orders': [{'id': order.pk, 'code': order.code} for order in orders.order_by('-issue_date')],
    })


@require_GET
def health_readiness(request):
    checks = {'database': False, 'redis': False}
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute('SELECT 1')
            checks['database'] = cursor.fetchone()[0] == 1
    except Exception:
        logger.warning('Readiness check failed for database')

    client = None
    try:
        broker_url = settings.CELERY_BROKER_URL
        if broker_url.startswith(('redis://', 'rediss://', 'unix://')):
            client = redis.Redis.from_url(
                broker_url,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
            checks['redis'] = bool(client.ping())
    except Exception:
        logger.warning('Readiness check failed for Redis')
    finally:
        if client:
            client.close()

    ready = all(checks.values())
    return JsonResponse(
        {'status': 'ready' if ready else 'unavailable', 'checks': checks},
        status=200 if ready else 503,
    )

@login_required
def api_sii_taxpayer_info(request):
    """
    Requerimiento 4: Información e integración con la API del SII.
    """
    rut = request.GET.get('rut', '')
    info = SIIService.get_taxpayer_info(rut)
    return JsonResponse(info)

@login_required
def api_sii_calculate_taxes(request):
    net_str = request.GET.get('net_amount', '0').replace('.', '').replace(',', '.')
    tax_type = request.GET.get('tax_type', 'IVA_19')
    try:
        net = Decimal(net_str)
    except Exception:
        net = Decimal('0')
    res = SIIService.calculate_taxes(net, tax_type)
    return JsonResponse({
        'tax_type': res['tax_type'],
        'net_amount': float(res['net_amount']),
        'tax_rate_percent': float(res.get('tax_rate_percent', 19.0)),
        'tax_amount': float(res['tax_amount']),
        'total_amount': float(res['total_amount']),
        'description': res['description']
    })


from datetime import datetime, date
import calendar
from django.db.models import Sum
from procurement.models import PurchaseOrder

@login_required
@role_required('Administrador', 'Administrador Finanzas')
def f29_simulator(request):
    year = request.GET.get('year', date.today().year)
    month = request.GET.get('month', date.today().month)
    ventas_netas = request.GET.get('ventas_netas', 0)
    ventas_exentas = request.GET.get('ventas_exentas', 0)
    tasa_ppm = request.GET.get('tasa_ppm', 0.01)
    
    try:
        year, month = int(year), int(month)
        if not 1 <= month <= 12 or not 1900 <= year <= 9998:
            raise ValueError
        ventas_netas = float(ventas_netas)
        ventas_exentas = float(ventas_exentas)
        tasa_ppm = float(tasa_ppm)
    except ValueError:
        year, month = date.today().year, date.today().month
        ventas_netas, ventas_exentas, tasa_ppm = 0, 0, 0.01
        
    _, last_day = calendar.monthrange(year, month)
    start_date = date(year, month, 1)
    end_date = date(year, month, last_day)
    
    # 1. Compras Netas (Facturas con IVA 19%)
    compras_expenses = Expense.objects.filter(
        date__range=(start_date, end_date),
        tax_type='IVA_19',
        approval_status='LIBERADO_PAGADO'
    ).aggregate(total=Sum('amount_clp'))['total'] or 0
    
    compras_po = PurchaseOrder.objects.filter(
        issue_date__range=(start_date, end_date),
        status='LIBERADA_PAGADA'
    ).aggregate(total=Sum('net_amount_clp'))['total'] or 0
    
    compras_netas = float(compras_expenses) + float(compras_po)
    
    # 2. Honorarios
    honorarios_expenses = Expense.objects.filter(
        date__range=(start_date, end_date),
        tax_type='HONORARIOS_13_75',
        approval_status='LIBERADO_PAGADO'
    ).aggregate(total=Sum('tax_amount_clp'))['total'] or 0
    retenciones_honorarios = float(honorarios_expenses)
    
    f29_data = {
        'ventas_netas': ventas_netas,
        'compras_netas': compras_netas,
        'ventas_exentas': ventas_exentas,
        'compras_activo_fijo': 0,
        'remanente_anterior': 0,
        'tasa_ppm': tasa_ppm,
        'retenciones_honorarios': retenciones_honorarios
    }
    
    simulation = SIIService.simulate_f29(f29_data)
    
    context = {
        'year': year,
        'month': month,
        'months': range(1, 13),
        'years': range(date.today().year - 2, date.today().year + 2),
        'ventas_netas': ventas_netas,
        'ventas_exentas': ventas_exentas,
        'tasa_ppm': tasa_ppm,
        'simulation': simulation,
        'compras_netas': compras_netas,
        'retenciones_honorarios': retenciones_honorarios
    }
    return render(request, 'expenses/f29_simulator.html', context)

EXCEL_ASYNC_EXPORT_THRESHOLD = 500


@login_required
def download_excel_template(request):
    excel_file = generate_expense_template()
    response = HttpResponse(excel_file, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Plantilla_Gastos.xlsx"'
    return response

@login_required
@role_required('Administrador', 'Administrador Finanzas')
def export_expenses_excel(request):
    category_id = request.GET.get('category_id')
    queryset = filtered_expenses(request, Expense.objects.select_related('vendor', 'category', 'project'))
    if queryset.count() > EXCEL_ASYNC_EXPORT_THRESHOLD:
        filters = {}
        project_id = request.GET.get('project')
        if project_id and project_id.isdigit():
            filters['project'] = project_id
        if category_id and category_id.isdigit():
            filters['category'] = category_id
        job = ExpenseExportJob.objects.create(user=request.user, filters=filters)

        def enqueue_export(job_id):
            try:
                from .tasks import process_expense_export
                process_expense_export.delay(job_id)
            except Exception:
                logger.exception('Unable to enqueue expense export job %s', job_id)
                ExpenseExportJob.objects.filter(pk=job_id).update(
                    status=ExpenseExportJob.Status.FAILED,
                    error='No se pudo iniciar la exportación. Intenta nuevamente más tarde.',
                    completed_at=timezone.now(),
                )

        transaction.on_commit(lambda job_id=job.pk: enqueue_export(job_id))
        return redirect('expense_export_job_status', pk=job.pk)

    excel_file = export_expenses_to_excel(queryset)
    
    filename = f"Gastos_{category_id}.xlsx" if category_id else "Gastos_General.xlsx"
    response = HttpResponse(excel_file, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def _get_accessible_export_job(request, pk):
    job = get_object_or_404(ExpenseExportJob, pk=pk)
    if job.user_id != request.user.pk and not (is_admin(request.user) or is_finance(request.user)):
        raise PermissionDenied
    return job


@login_required
def expense_export_job_status(request, pk):
    job = _get_accessible_export_job(request, pk)
    return render(request, 'expenses/expense_export_status.html', {'job': job})


@login_required
def expense_export_job_download(request, pk):
    job = _get_accessible_export_job(request, pk)
    if job.status != ExpenseExportJob.Status.SUCCEEDED or not job.result_file:
        return HttpResponse(status=404)
    return FileResponse(
        job.result_file.open('rb'),
        as_attachment=True,
        filename=f'Gastos_{job.pk}.xlsx',
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )

@login_required
@require_POST
def import_expenses_excel(request):
    uploaded_file = request.FILES.get('excel_file')
    if not uploaded_file:
        messages.error(request, 'Selecciona un archivo Excel para continuar.')
        return redirect('expense_list')

    job = ExpenseImportJob(user=request.user)
    job.source_file.save(uploaded_file.name, uploaded_file, save=False)
    job.save()
    with job.source_file.open('rb') as source_file:
        result = preview_expenses_from_excel(source_file, request.user)
    job.row_count = result['row_count']
    job.valid_rows = result['valid_rows']
    job.errors = result['errors']
    job.status = ExpenseImportJob.Status.INVALID if result['errors'] else ExpenseImportJob.Status.PREVIEWED
    job.save(update_fields=['row_count', 'valid_rows', 'errors', 'status', 'updated_at'])
    return redirect('expense_import_preview', pk=job.pk)


def _get_accessible_import_job(request, pk):
    job = get_object_or_404(ExpenseImportJob, pk=pk)
    if job.user_id != request.user.pk and not (is_admin(request.user) or is_finance(request.user)):
        raise PermissionDenied
    return job


@login_required
def expense_import_preview(request, pk):
    job = _get_accessible_import_job(request, pk)
    return render(request, 'expenses/expense_import_preview.html', {'job': job})


@login_required
@require_POST
@transaction.atomic
def expense_import_confirm(request, pk):
    job = get_object_or_404(ExpenseImportJob.objects.select_for_update(), pk=pk)
    if job.user_id != request.user.pk and not (is_admin(request.user) or is_finance(request.user)):
        raise PermissionDenied
    if job.status != ExpenseImportJob.Status.PREVIEWED:
        messages.error(request, 'Esta importación no está lista para confirmar.')
        return redirect('expense_import_preview', pk=job.pk)

    job.status = ExpenseImportJob.Status.QUEUED
    job.save(update_fields=['status', 'updated_at'])

    def enqueue_import(job_id):
        try:
            from .tasks import process_expense_import
            process_expense_import.delay(job_id)
        except Exception:
            logger.exception('Unable to enqueue expense import job %s', job_id)
            ExpenseImportJob.objects.filter(pk=job_id).update(
                status=ExpenseImportJob.Status.FAILED,
                errors=[{'row': None, 'message': 'No se pudo iniciar el procesamiento. Intenta nuevamente más tarde.'}],
                completed_at=timezone.now(),
            )

    transaction.on_commit(lambda job_id=job.pk: enqueue_import(job_id))
    messages.success(request, 'La importación quedó en cola. Puedes seguir su estado en esta pantalla.')
    return redirect('expense_import_preview', pk=job.pk)


@login_required
def expense_import_error_report(request, pk):
    job = _get_accessible_import_job(request, pk)
    if not job.errors:
        return HttpResponse(status=404)
    response = HttpResponse(
        generate_import_error_report(job.errors),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="errores_importacion_{job.pk}.xlsx"'
    return response
