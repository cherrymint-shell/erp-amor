import pandas as pd
import io
from django.db import transaction
from django.utils.dateparse import parse_date
from django.core.exceptions import ValidationError
from decimal import Decimal
import traceback
from datetime import datetime
from expenses.models import Expense, Vendor, Category, Project, CurrencyEnum, TaxTypeEnum

def generate_expense_template():
    """Generates an empty Excel template for expense importing."""
    df = pd.DataFrame(columns=[
        'RUT Proveedor (ej: 76123456-K)', 
        'Fecha (YYYY-MM-DD)', 
        'Tipo Impuesto (IVA_19 / EXENTO / BOLETA_HONORARIOS)',
        'Categoría (Nombre Exacto)', 
        'Centro de Costo (Código Exacto)', 
        'Moneda (CLP / USD)', 
        'Monto Bruto',
        'Descripción'
    ])
    
    # Agregar una fila de ejemplo (instrucciones)
    df.loc[0] = [
        '76123456-K (OBLIGATORIO)', 
        '2026-09-10 (OBLIGATORIO)', 
        'IVA_19',
        'Materiales de Oficina', 
        'PRJ-01', 
        'CLP', 
        '119000 (OBLIGATORIO)',
        'Compra de resmas y lápices'
    ]
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Plantilla_Gastos')
        
    return output.getvalue()

def export_expenses_to_excel(queryset):
    """Exports a given expense queryset to an Excel file."""
    data = []
    for exp in queryset:
        data.append({
            'Código Transacción': exp.expense_code,
            'Fecha': exp.date.strftime('%Y-%m-%d') if exp.date else '',
            'Proveedor': f"{exp.vendor.name} ({exp.vendor.rut})" if exp.vendor else 'Sin Proveedor',
            'Categoría': exp.category.name if exp.category else 'N/A',
            'Proyecto': exp.project.name if exp.project else 'N/A',
            'Moneda': exp.get_currency_display(),
            'Monto Neto': float(exp.amount_clp) if exp.currency == CurrencyEnum.CLP else float(exp.amount_usd),
            'Impuesto': exp.get_tax_type_display(),
            'Monto Impuesto': float(exp.tax_amount_clp),
            'Monto Total': float(exp.total_amount_clp),
            'Descripción': exp.description,
            'Estado': exp.get_approval_status_display()
        })
        
    df = pd.DataFrame(data)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Gastos_Exportados')
        
    return output.getvalue()

def import_expenses_from_excel(file, user):
    """
    Imports expenses from an Excel file robustly handling versions and formats.
    Returns (success_count, error_messages)
    """
    try:
        df = pd.read_excel(file)
    except Exception as e:
        return 0, [f"Error al leer el archivo Excel. Asegúrese de que sea un formato válido (.xlsx o .xls): {str(e)}"]
        
    if df.empty:
        return 0, ["El archivo está vacío."]
        
    # Validar que existan las columnas principales aunque sea de forma flexible
    columns = list(df.columns)
    col_str = " ".join(columns).lower()
    
    # Encontrar las columnas relevantes usando aproximaciones o los nombres exactos de la plantilla
    try:
        col_rut = [c for c in columns if 'rut' in c.lower()][0]
        col_fecha = [c for c in columns if 'fecha' in c.lower()][0]
        col_monto = [c for c in columns if 'monto' in c.lower()][0]
    except IndexError:
        return 0, ["Faltan columnas obligatorias. Por favor, descargue y utilice la plantilla base proporcionada."]
        
    # Variables opcionales con fallback
    col_tipo_impuesto = [c for c in columns if 'impuesto' in c.lower() or 'tipo' in c.lower()]
    col_tipo_impuesto = col_tipo_impuesto[0] if col_tipo_impuesto else None
    
    col_categoria = [c for c in columns if 'categor' in c.lower()]
    col_categoria = col_categoria[0] if col_categoria else None
    
    col_proyecto = [c for c in columns if 'proyecto' in c.lower() or 'centro' in c.lower() or 'costo' in c.lower()]
    col_proyecto = col_proyecto[0] if col_proyecto else None
    
    col_moneda = [c for c in columns if 'moneda' in c.lower()]
    col_moneda = col_moneda[0] if col_moneda else None
    
    col_descripcion = [c for c in columns if 'descrip' in c.lower()]
    col_descripcion = col_descripcion[0] if col_descripcion else None

    errors = []
    success_count = 0
    
    # Procesar transaccionalmente: si falla una fila, se hace rollback de todo
    try:
        with transaction.atomic():
            for index, row in df.iterrows():
                row_num = index + 2  # +2 porque index es 0-based y la fila 1 son encabezados
                
                # Ignorar la fila de ejemplo si el usuario no la borró
                if index == 0 and 'EJEMPLO' in str(row.get(col_descripcion, '')).upper():
                    continue
                if str(row[col_rut]).strip() == '76123456-K (OBLIGATORIO)':
                    continue
                    
                # RUT Proveedor
                rut_raw = str(row[col_rut]).strip()
                if pd.isna(row[col_rut]) or not rut_raw or rut_raw.lower() == 'nan':
                    errors.append(f"Fila {row_num}: RUT Proveedor es obligatorio.")
                    continue
                    
                vendor = Vendor.objects.filter(rut=rut_raw).first()
                if not vendor:
                    errors.append(f"Fila {row_num}: Proveedor con RUT '{rut_raw}' no encontrado en el sistema. Créelo primero.")
                    continue
                    
                # Fecha
                try:
                    raw_date = row[col_fecha]
                    if pd.isna(raw_date):
                        errors.append(f"Fila {row_num}: Fecha es obligatoria.")
                        continue
                    if isinstance(raw_date, datetime):
                        expense_date = raw_date.date()
                    else:
                        expense_date = parse_date(str(raw_date).split(' ')[0])
                        if not expense_date:
                            raise ValueError
                except Exception:
                    errors.append(f"Fila {row_num}: Formato de fecha inválido. Use YYYY-MM-DD.")
                    continue
                    
                # Monto
                try:
                    amount = Decimal(str(row[col_monto]).replace(',', '').strip())
                except Exception:
                    errors.append(f"Fila {row_num}: Monto inválido '{row[col_monto]}'.")
                    continue
                    
                # Opcionales y foráneas
                expense = Expense(
                    user=user,
                    vendor=vendor,
                    date=expense_date,
                    amount_clp=amount, # Asumimos monto bruto por defecto
                    currency=CurrencyEnum.CLP
                )
                
                if col_moneda and not pd.isna(row[col_moneda]):
                    moneda_raw = str(row[col_moneda]).strip().upper()
                    if moneda_raw == 'USD':
                        expense.currency = CurrencyEnum.USD
                        expense.amount_usd = amount
                        expense.amount_clp = 0 # El sistema asume que calcularás esto luego o en el save
                    
                if col_descripcion and not pd.isna(row[col_descripcion]):
                    expense.description = str(row[col_descripcion])
                else:
                    expense.description = "Gasto importado masivamente"
                    
                if col_tipo_impuesto and not pd.isna(row[col_tipo_impuesto]):
                    imp_raw = str(row[col_tipo_impuesto]).strip().upper()
                    if 'EXENTO' in imp_raw:
                        expense.tax_type = TaxTypeEnum.EXENTO
                    elif 'HONORARIO' in imp_raw:
                        expense.tax_type = TaxTypeEnum.BOLETA_HONORARIOS
                    else:
                        expense.tax_type = TaxTypeEnum.IVA_19
                        
                if col_categoria and not pd.isna(row[col_categoria]):
                    cat_name = str(row[col_categoria]).strip()
                    category = Category.objects.filter(name__iexact=cat_name).first()
                    if not category:
                        errors.append(f"Fila {row_num}: Categoría '{cat_name}' no encontrada.")
                        continue
                    expense.category = category
                    
                if col_proyecto and not pd.isna(row[col_proyecto]):
                    proj_code = str(row[col_proyecto]).strip()
                    project = Project.objects.filter(code__iexact=proj_code).first()
                    if not project:
                        errors.append(f"Fila {row_num}: Proyecto/Centro Costo '{proj_code}' no encontrado.")
                        continue
                    expense.project = project
                    
                # Guardar en memoria de la transacción
                expense.save()
                success_count += 1
                
            if errors:
                # Si hay errores, abortar transacción
                raise ValueError("Errores en la validación.")
                
    except ValueError as ve:
        if not errors:
            errors.append(str(ve))
    except Exception as e:
        traceback.print_exc()
        errors.append(f"Error inesperado durante la importación: {str(e)}")
        
    if errors:
        return 0, errors
        
    return success_count, []
