import re

with open('expenses/views.py', 'r') as f:
    content = f.read()

imports_to_add = """from .services.excel_service import generate_expense_template, export_expenses_to_excel, import_expenses_from_excel
"""

if "import_expenses_from_excel" not in content:
    content = content.replace("from django.shortcuts import render, redirect, get_object_or_404", 
                              "from django.shortcuts import render, redirect, get_object_or_404\n" + imports_to_add)

views_to_add = """
@login_required
@role_required('Administrador', 'Administrador Finanzas', 'Aprobador', 'Rendidor')
def download_excel_template(request):
    excel_file = generate_expense_template()
    response = HttpResponse(excel_file, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="Plantilla_Gastos.xlsx"'
    return response

@login_required
@role_required('Administrador', 'Administrador Finanzas')
def export_expenses_excel(request):
    category_id = request.GET.get('category_id')
    queryset = Expense.objects.select_related('vendor', 'category', 'project')
    if category_id:
        queryset = queryset.filter(category_id=category_id)
        
    excel_file = export_expenses_to_excel(queryset)
    
    filename = f"Gastos_{category_id}.xlsx" if category_id else "Gastos_General.xlsx"
    response = HttpResponse(excel_file, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response

@login_required
@role_required('Administrador', 'Administrador Finanzas')
def import_expenses_excel(request):
    if request.method == 'POST' and request.FILES.get('excel_file'):
        file = request.FILES['excel_file']
        success_count, errors = import_expenses_from_excel(file, request.user)
        
        if errors:
            for error in errors[:10]: # Solo mostrar los primeros 10 errores para no saturar
                messages.error(request, error)
            if len(errors) > 10:
                messages.error(request, f"... y {len(errors) - 10} errores más.")
        else:
            messages.success(request, f"¡Importación exitosa! Se importaron {success_count} gastos.")
            
    return redirect('expense_list')
"""

if "def import_expenses_excel" not in content:
    content += views_to_add
    with open('expenses/views.py', 'w') as f:
        f.write(content)

