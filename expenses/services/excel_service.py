import pandas as pd
import io
from django.db import transaction
from django.utils.dateparse import parse_date
from decimal import Decimal, InvalidOperation
import traceback
from datetime import datetime

from expenses.models import (
    Expense, Vendor, Category, Project,
    CurrencyEnum, TaxTypeEnum, ApprovalStatusEnum,
    ExpenseReportStatusEnum,
)
from django.contrib.auth.models import User

# ---------------------------------------------------------------------------
# Definición canónica de columnas (nombre exacto del template del usuario)
# ---------------------------------------------------------------------------

TEMPLATE_COLUMNS = [
    'Fecha',
    'Centro de Costos/Proyecto',
    'Monto Neto (CLP)',
    'Tipo de Impuesto',
    'Monto Impuesto (CLP)',
    'Monto Total (CLP)',
    'Moneda Original',
    '¿Rendición de Gastos?',
    'Responsable',
    'Estado de Rendición',
    'Proveedor Nombre',
    'Proveedor RUT',
    'Región',
    'Comuna',
    'Evidencia',
    'Total',
]

# Fila de ejemplo que acompaña la plantilla descargable
TEMPLATE_EXAMPLE_ROW = {
    'Fecha': '2026-09-10',
    'Centro de Costos/Proyecto': 'PRJ-EFINTEL-01',
    'Monto Neto (CLP)': 100000,
    'Tipo de Impuesto': 'IVA_19',
    'Monto Impuesto (CLP)': 19000,
    'Monto Total (CLP)': 119000,
    'Moneda Original': 'CLP',
    '¿Rendición de Gastos?': 'No',
    'Responsable': 'nombre.apellido@empresa.cl  (dejar en blanco si no aplica)',
    'Estado de Rendición': 'BORRADOR',
    'Proveedor Nombre': 'Proveedor Demo S.A.',
    'Proveedor RUT': '76.123.456-K',
    'Región': 'Región Metropolitana de Santiago',
    'Comuna': 'Las Condes',
    'Evidencia': '(se adjunta en el sistema)',
    'Total': 119000,
}

# ---------------------------------------------------------------------------
# Helper: detectar columna por palabra clave (tolerancia a variaciones menores)
# ---------------------------------------------------------------------------

def _find_col(columns, *keywords):
    """Return the first column name whose lowercase text contains any keyword."""
    for col in columns:
        col_lower = col.lower()
        if any(kw in col_lower for kw in keywords):
            return col
    return None


def _safe_decimal(value, default=Decimal('0')):
    """Convert a value to Decimal, returning default on failure."""
    try:
        return Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError, AttributeError):
        return default


# ---------------------------------------------------------------------------
# 1. Generar plantilla descargable
# ---------------------------------------------------------------------------

def generate_expense_template():
    """
    Generates a downloadable .xlsx template matching the official column layout.
    Includes one example row and basic validation notes in a second sheet.
    """
    # Hoja principal con encabezados + fila de ejemplo
    df = pd.DataFrame([TEMPLATE_EXAMPLE_ROW], columns=TEMPLATE_COLUMNS)

    # Hoja de instrucciones
    instrucciones = pd.DataFrame({
        'Campo': TEMPLATE_COLUMNS,
        'Obligatorio': [
            'Sí', 'Sí', 'Sí', 'Sí', 'No', 'No', 'No',
            'No', 'No', 'No', 'No', 'Sí', 'No', 'No', 'No', 'No',
        ],
        'Formato / Valores Aceptados': [
            'YYYY-MM-DD  (ej: 2026-09-10)',
            'Código exacto del proyecto (ej: PRJ-01)',
            'Número entero o decimal en CLP',
            'IVA_19  |  EXENTO  |  HONORARIOS_13_75',
            'Calculado automáticamente; puede dejarse en 0',
            'Calculado automáticamente; puede dejarse en 0',
            'CLP  |  USD',
            'Sí  |  No',
            'Email del responsable (debe existir en el sistema)',
            'BORRADOR  |  ENVIADO  |  APROBADO  |  REEMBOLSADO  |  OBSERVADO',
            'Nombre comercial del proveedor (referencial)',
            'RUT con puntos y guión  (ej: 76.123.456-K)',
            'Nombre de la región (ej: Región Metropolitana de Santiago)',
            'Nombre de la comuna',
            'Dejar en blanco; las evidencias se adjuntan en el sistema',
            'Suma de Monto Neto + Monto Impuesto (puede calcularse con fórmula)',
        ],
    })

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Plantilla_Gastos')
        instrucciones.to_excel(writer, index=False, sheet_name='Instrucciones')

        # Auto-ajustar ancho de columnas en hoja principal
        ws = writer.sheets['Plantilla_Gastos']
        for col_idx, col_name in enumerate(TEMPLATE_COLUMNS, start=1):
            ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = max(len(col_name) + 4, 18)

    return output.getvalue()


# ---------------------------------------------------------------------------
# 2. Exportar gastos a Excel
# ---------------------------------------------------------------------------

def export_expenses_to_excel(queryset):
    """
    Exports an Expense queryset to .xlsx using the canonical column layout.
    The 'Total' column mirrors 'Monto Total (CLP)' for formula-friendly usage.
    """
    data = []
    for exp in queryset.select_related('project', 'vendor', 'responsible_person', 'report'):
        is_reimb = 'Sí' if exp.is_reimbursement else 'No'

        # Estado de rendición: viene del informe asociado o sin rendición
        if exp.report:
            estado_rendicion = exp.report.get_status_display() if hasattr(exp.report, 'get_status_display') else str(exp.report.status)
        else:
            estado_rendicion = 'Sin Rendición'

        responsable = ''
        if exp.responsible_person:
            responsable = exp.responsible_person.email or exp.responsible_person.get_full_name()

        total = float(exp.total_amount_clp)

        data.append({
            'Fecha': exp.date.strftime('%Y-%m-%d') if exp.date else '',
            'Centro de Costos/Proyecto': exp.project.code if exp.project else '',
            'Monto Neto (CLP)': float(exp.amount_clp),
            'Tipo de Impuesto': exp.tax_type,
            'Monto Impuesto (CLP)': float(exp.tax_amount_clp),
            'Monto Total (CLP)': total,
            'Moneda Original': exp.currency,
            '¿Rendición de Gastos?': is_reimb,
            'Responsable': responsable,
            'Estado de Rendición': estado_rendicion,
            'Proveedor Nombre': exp.vendor.name if exp.vendor else '',
            'Proveedor RUT': exp.vendor.rut if exp.vendor else '',
            'Región': exp.region or '',
            'Comuna': exp.comuna or '',
            'Evidencia': '',  # Las evidencias viven en S3; no se exportan inline
            'Total': total,
        })

    df = pd.DataFrame(data, columns=TEMPLATE_COLUMNS) if data else pd.DataFrame(columns=TEMPLATE_COLUMNS)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Gastos_Exportados')

        ws = writer.sheets['Gastos_Exportados']
        for col_idx, col_name in enumerate(TEMPLATE_COLUMNS, start=1):
            ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = max(len(col_name) + 4, 18)

    return output.getvalue()


# ---------------------------------------------------------------------------
# 3. Importar gastos desde Excel
# ---------------------------------------------------------------------------

def import_expenses_from_excel(file, user):
    """
    Imports Expenses from an .xlsx/.xls file conforming to the canonical template.

    Detection strategy:
      - First tries to match exact canonical column names.
      - Falls back to keyword-based fuzzy matching for each required field.

    Returns: (success_count: int, errors: list[str])
    Behaviour: Atomic transaction — any row error rolls back ALL changes.
    """
    # ---- Leer archivo ----
    try:
        df = pd.read_excel(file, dtype=str)  # dtype=str evita conversiones silenciosas
    except Exception as e:
        return 0, [f"Error al leer el archivo Excel. Verifique que sea .xlsx o .xls: {str(e)}"]

    if df.empty:
        return 0, ["El archivo está vacío o no contiene filas de datos."]

    columns = list(df.columns)

    # ---- Mapear columnas canónicas ----
    def get_col(*keywords):
        # Búsqueda exacta primero
        for kw in keywords:
            if kw in columns:
                return kw
        # Búsqueda fuzzy
        return _find_col(columns, *[kw.lower() for kw in keywords])

    col_fecha       = get_col('Fecha', 'fecha')
    col_proyecto    = get_col('Centro de Costos/Proyecto', 'centro', 'proyecto', 'costo')
    col_neto        = get_col('Monto Neto (CLP)', 'neto', 'monto neto')
    col_tax_type    = get_col('Tipo de Impuesto', 'tipo de impuesto', 'impuesto', 'tipo')
    col_tax_amount  = get_col('Monto Impuesto (CLP)', 'monto impuesto', 'impuesto clp')
    col_total_clp   = get_col('Monto Total (CLP)', 'monto total', 'total clp')
    col_moneda      = get_col('Moneda Original', 'moneda')
    col_rendicion   = get_col('¿Rendición de Gastos?', 'rendicion', 'rendición')
    col_responsable = get_col('Responsable', 'responsable')
    col_prov_rut    = get_col('Proveedor RUT', 'proveedor rut', 'rut')
    col_region      = get_col('Región', 'region', 'región')
    col_comuna      = get_col('Comuna', 'comuna')
    # Evidencia y Total son columnas de solo lectura en import

    # Validar columnas mínimas obligatorias
    missing = []
    if not col_fecha:    missing.append('Fecha')
    if not col_proyecto: missing.append('Centro de Costos/Proyecto')
    if not col_neto:     missing.append('Monto Neto (CLP)')
    if not col_prov_rut: missing.append('Proveedor RUT')

    if missing:
        return 0, [
            f"Faltan columnas obligatorias: {', '.join(missing)}. "
            "Por favor descargue y use la plantilla oficial."
        ]

    errors = []
    success_count = 0

    try:
        with transaction.atomic():
            for index, row in df.iterrows():
                row_num = index + 2  # +2: índice 0-based + fila de encabezado

                def val(col):
                    """Safe cell accessor — returns stripped string or ''."""
                    if col is None:
                        return ''
                    v = row.get(col, '')
                    try:
                        if pd.isna(v):
                            return ''
                    except (TypeError, ValueError):
                        pass
                    return str(v).strip()

                # ---- Saltar fila de ejemplo de la plantilla ----
                rut_raw = val(col_prov_rut)
                if '76.123.456-K' in rut_raw or 'OBLIGATORIO' in rut_raw.upper():
                    continue
                fecha_raw = val(col_fecha)
                if not fecha_raw or fecha_raw.lower() in ('nan', 'fecha', ''):
                    continue

                # ---- Fecha ----
                try:
                    raw_date_cell = row.get(col_fecha)
                    if isinstance(raw_date_cell, datetime):
                        expense_date = raw_date_cell.date()
                    else:
                        expense_date = parse_date(fecha_raw.split(' ')[0])
                        if not expense_date:
                            raise ValueError
                except Exception:
                    errors.append(f"Fila {row_num}: Fecha inválida '{fecha_raw}'. Use formato YYYY-MM-DD.")
                    continue

                # ---- Proyecto / Centro de Costos ----
                proj_raw = val(col_proyecto)
                if not proj_raw:
                    errors.append(f"Fila {row_num}: Centro de Costos/Proyecto es obligatorio.")
                    continue
                project = Project.objects.filter(code__iexact=proj_raw).first()
                if not project:
                    errors.append(f"Fila {row_num}: Proyecto/Centro '{proj_raw}' no encontrado en el sistema.")
                    continue

                # ---- Monto Neto ----
                neto_raw = val(col_neto)
                amount_clp = _safe_decimal(neto_raw)
                if not neto_raw or amount_clp == Decimal('0'):
                    errors.append(f"Fila {row_num}: Monto Neto inválido o vacío '{neto_raw}'.")
                    continue

                # ---- Proveedor por RUT ----
                if not rut_raw or rut_raw.lower() == 'nan':
                    errors.append(f"Fila {row_num}: Proveedor RUT es obligatorio.")
                    continue

                vendor = Vendor.objects.filter(rut__iexact=rut_raw).first()
                if not vendor:
                    # Intentar sin puntos (ej: "76123456-K")
                    rut_clean = rut_raw.replace('.', '').replace(' ', '')
                    vendor = Vendor.objects.filter(rut__iexact=rut_clean).first()
                if not vendor:
                    errors.append(f"Fila {row_num}: Proveedor con RUT '{rut_raw}' no existe. Créelo primero en Proveedores.")
                    continue

                # ---- Tipo de Impuesto ----
                tax_raw = val(col_tax_type).upper()
                if 'EXENTO' in tax_raw:
                    tax_type = TaxTypeEnum.EXENTO
                elif 'HONORARIO' in tax_raw or '13' in tax_raw:
                    tax_type = TaxTypeEnum.HONORARIOS
                else:
                    tax_type = TaxTypeEnum.IVA_19  # default

                # ---- Montos opcionales ----
                tax_amount = _safe_decimal(val(col_tax_amount))
                total_clp  = _safe_decimal(val(col_total_clp))
                if total_clp == Decimal('0'):
                    total_clp = amount_clp + tax_amount

                # ---- Moneda ----
                moneda_raw = val(col_moneda).upper()
                currency = CurrencyEnum.USD if moneda_raw == 'USD' else CurrencyEnum.CLP

                # ---- Rendición ----
                rendicion_raw = val(col_rendicion).upper()
                is_reimbursement = rendicion_raw in ('SÍ', 'SI', 'S', 'YES', 'Y', '1', 'TRUE')

                # ---- Responsable (por email) ----
                responsable_raw = val(col_responsable)
                responsible_person = None
                if responsable_raw and '@' in responsable_raw:
                    email_clean = responsable_raw.split('(')[0].strip()
                    responsible_person = User.objects.filter(email__iexact=email_clean).first()

                # ---- Región y Comuna ----
                region_val = val(col_region) or None
                comuna_val = val(col_comuna) or None

                # ---- Construir y guardar Expense ----
                expense = Expense(
                    user=user,
                    vendor=vendor,
                    project=project,
                    date=expense_date,
                    amount_clp=amount_clp,
                    tax_type=tax_type,
                    tax_amount_clp=tax_amount,
                    total_amount_clp=total_clp,
                    currency=currency,
                    is_reimbursement=is_reimbursement,
                    responsible_person=responsible_person,
                    region=region_val,
                    comuna=comuna_val,
                    description=f"Importado masivamente — {proj_raw}",
                )

                if currency == CurrencyEnum.USD:
                    expense.amount_usd = amount_clp

                expense.save()
                success_count += 1

            if errors:
                raise ValueError("Errores de validación en una o más filas.")

    except ValueError:
        if not errors:
            errors.append("Error inesperado durante la importación.")
    except Exception as e:
        traceback.print_exc()
        errors.append(f"Error inesperado: {str(e)}")

    if errors:
        return 0, errors

    return success_count, []
