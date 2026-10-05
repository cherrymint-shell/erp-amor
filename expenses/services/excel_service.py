import pandas as pd
import io
from django.db import transaction
from django.utils.dateparse import parse_date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging
import re
import hashlib
import unicodedata
from datetime import datetime
from uuid import uuid4

from expenses.models import (
    Expense, ExpenseReport, Vendor, Category, Project, ProjectAlias,
    CurrencyEnum, TaxTypeEnum, ApprovalStatusEnum,
    ExpenseReportStatusEnum,
)
from django.utils.text import slugify

logger = logging.getLogger(__name__)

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
    'Categoría',
    'Código de Rendición',
    'Responsable',
    'Estado de Rendición',
    'Proveedor Nombre',
    'Proveedor RUT',
    'N° Documento',
    'Región',
    'Comuna',
    'Evidencia',
    'Total',
    'Orden de Compra',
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
    'Categoría': 'TRASLADOS',
    'Código de Rendición': '',
    'Responsable': 'nombre.apellido@empresa.cl  (dejar en blanco si no aplica)',
    'Estado de Rendición': 'BORRADOR',
    'Proveedor Nombre': 'Proveedor Demo S.A.',
    'Proveedor RUT': '76.123.456-K',
    'N° Documento': 'F-12345',
    'Región': 'Región Metropolitana de Santiago',
    'Comuna': 'Las Condes',
    'Evidencia': '(se adjunta en el sistema)',
    'Total': 119000,
    'Orden de Compra': '',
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


MAX_MONEY = Decimal('9999999999999.99')


def _normalize_lookup(value):
    raw = unicodedata.normalize('NFKD', str(value or '').strip())
    return ' '.join(''.join(char for char in raw if not unicodedata.combining(char)).casefold().split())


def _parse_money(value, field_name, *, required=False):
    """Parse common Chilean/international money formats into a bounded Decimal."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValueError(f'{field_name}: el valor es obligatorio.')
        return Decimal('0.00')

    raw = str(value).strip().replace('\u00a0', '').replace(' ', '')
    raw = re.sub(r'(?i)(CLP|USD)', '', raw).replace('$', '')
    if not raw or not re.fullmatch(r'[+-]?[0-9][0-9.,]*', raw):
        raise ValueError(f"{field_name}: '{value}' no es un importe válido.")

    sign = ''
    if raw[0] in '+-':
        sign, raw = raw[0], raw[1:]

    dot_positions = [m.start() for m in re.finditer(r'\.', raw)]
    comma_positions = [m.start() for m in re.finditer(',', raw)]
    decimal_sep = None
    if dot_positions and comma_positions:
        candidate = '.' if dot_positions[-1] > comma_positions[-1] else ','
        if len(raw.rsplit(candidate, 1)[1]) in (1, 2):
            decimal_sep = candidate
    elif dot_positions or comma_positions:
        separator = '.' if dot_positions else ','
        pieces = raw.split(separator)
        if len(pieces) == 2 and len(pieces[-1]) in (1, 2):
            decimal_sep = separator
        elif not all(len(piece) == 3 for piece in pieces[1:]):
            raise ValueError(f"{field_name}: '{value}' tiene separadores ambiguos.")

    if decimal_sep:
        integer_part, decimal_part = raw.rsplit(decimal_sep, 1)
        integer_part = integer_part.replace('.', '').replace(',', '')
        normalized = f'{sign}{integer_part}.{decimal_part}'
    else:
        normalized = f"{sign}{raw.replace('.', '').replace(',', '')}"

    try:
        amount = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"{field_name}: '{value}' no es un importe válido.") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError(f'{field_name}: el importe debe ser finito y no negativo.')
    amount = amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if amount > MAX_MONEY:
        raise ValueError(
            f"{field_name}: '{value}' supera el máximo permitido de 9.999.999.999.999,99."
        )
    if required and amount <= 0:
        raise ValueError(f'{field_name}: el importe debe ser mayor que cero.')
    return amount


def _safe_decimal(value, default=Decimal('0')):
    """Compatibility wrapper for callers that do not require contextual errors."""
    try:
        return _parse_money(value, 'Importe')
    except ValueError:
        return default


def _normalize_rut(value):
    raw = str(value).strip().upper()
    if re.fullmatch(r'\d{8,9}\.0', raw):
        raw = raw[:-2]
    return re.sub(r'[^0-9K]', '', raw)


def _format_rut(rut_key):
    body, verifier = rut_key[:-1], rut_key[-1]
    groups = []
    while body:
        groups.insert(0, body[-3:])
        body = body[:-3]
    return f"{'.'.join(groups)}-{verifier}"


def _valid_rut_key(rut_key):
    """Validate a normalized Chilean RUT without an external lookup."""
    if not re.fullmatch(r'\d{7,8}[0-9K]', rut_key or ''):
        return False

    body, verifier = rut_key[:-1], rut_key[-1]
    total = 0
    factor = 2
    for digit in reversed(body):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1

    result = 11 - (total % 11)
    expected = '0' if result == 11 else 'K' if result == 10 else str(result)
    return verifier == expected


def _normalize_tax_type(value, tax_amount):
    """Map common spreadsheet labels to the closed ERP tax catalogue."""
    raw = str(value or '').strip()
    normalized = slugify(raw).replace('-', ' ').upper()
    compact = re.sub(r'[^A-Z0-9]', '', normalized)

    if not compact:
        return (
            TaxTypeEnum.IVA_19 if tax_amount > 0 else TaxTypeEnum.EXENTO,
            False,
        )
    if any(token in compact for token in ('EXENTO', 'EXENTA', 'NOAFECTO', 'NOAFECTA', 'SINIVA')) or compact in ('0', '0PORCIENTO'):
        return TaxTypeEnum.EXENTO, False
    if any(token in compact for token in ('HONORARIO', 'RETENCION', 'BOLETAHON')):
        return TaxTypeEnum.HONORARIOS, False
    if compact in ('IVA', 'IVA19', 'AFECTO', 'AFECTA', 'AFECTOIVA', '19', '19PORCIENTO') or compact.startswith('IVA19'):
        return TaxTypeEnum.IVA_19, False

    inferred = TaxTypeEnum.IVA_19 if tax_amount > 0 else TaxTypeEnum.EXENTO
    return inferred, True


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
            'No', 'Si es rendición', 'No', 'No', 'No', 'No', 'No',
            'No', 'No', 'No', 'No', 'No', 'No',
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
            'Código o nombre de una categoría; obligatorio en rendiciones',
            'Agrupa filas de la misma rendición; si está vacío se agrupa por proyecto',
            'Informativo. El responsable será el usuario que importe el archivo',
            'Informativo. Toda rendición importada se crea en BORRADOR',
            'Nombre comercial del proveedor (referencial)',
            'RUT con puntos y guión  (ej: 76.123.456-K)',
            'Folio único de la factura, boleta u otro documento (recomendado)',
            'Nombre de la región (ej: Región Metropolitana de Santiago)',
            'Nombre de la comuna',
            'Dejar en blanco; las evidencias se adjuntan en el sistema',
            'Suma de Monto Neto + Monto Impuesto (puede calcularse con fórmula)',
            'Código de OC registrada para el mismo proyecto y proveedor (opcional)',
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
    for exp in queryset.select_related('project', 'vendor', 'responsible_person', 'report', 'category'):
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
            'Categoría': exp.category.code if exp.category else '',
            'Código de Rendición': exp.report.report_code if exp.report else '',
            'Responsable': responsable,
            'Estado de Rendición': estado_rendicion,
            'Proveedor Nombre': exp.vendor.name if exp.vendor else '',
            'Proveedor RUT': exp.vendor.rut if exp.vendor else '',
            'N° Documento': exp.document_number or '',
            'Región': exp.region or '',
            'Comuna': exp.comuna or '',
            'Evidencia': '',  # Las evidencias viven en S3; no se exportan inline
            'Total': total,
                    'Orden de Compra': exp.purchase_order.code if exp.purchase_order else '',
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

def _process_expenses_from_excel(file, user, *, persist):
    """
    Imports Expenses from an .xlsx/.xls file conforming to the canonical template.

    Detection strategy:
      - First tries to match exact canonical column names.
      - Falls back to keyword-based fuzzy matching for each required field.

    Returns structured row errors and counts. When persist is false, this only
    validates and performs no writes.
    """
    # ---- Leer archivo ----
    try:
        file.seek(0)
        workbook_bytes = file.read()
        if isinstance(workbook_bytes, str):
            workbook_bytes = workbook_bytes.encode()
        source_hash = hashlib.sha256(workbook_bytes).hexdigest()
        df = pd.read_excel(io.BytesIO(workbook_bytes), dtype=str)  # dtype=str evita conversiones silenciosas
    except Exception as e:
        logger.info('Unable to read expense import workbook: %s', e)
        return {
            'row_count': 0,
            'valid_rows': 0,
            'review_rows': 0,
            'imported_count': 0,
            'report_count': 0,
            'pending_categories': [],
            'errors': [{'row': None, 'message': 'No se pudo leer el Excel. Verifica que sea un archivo .xlsx o .xls válido.'}],
        }

    if df.empty:
        return {
            'row_count': 0,
            'valid_rows': 0,
            'review_rows': 0,
            'imported_count': 0,
            'report_count': 0,
            'pending_categories': [],
            'errors': [{'row': None, 'message': 'El archivo está vacío o no contiene filas de datos.'}],
        }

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
    col_category    = get_col('Categoría', 'Categoria', 'categoría', 'categoria')
    col_report_group = get_col('Código de Rendición', 'Codigo de Rendicion', 'grupo de rendición', 'grupo rendicion')
    col_responsable = get_col('Responsable', 'responsable')
    col_prov_rut    = get_col('Proveedor RUT', 'proveedor rut', 'rut')
    col_prov_name   = get_col('Proveedor Nombre', 'Nombre del Proveedor', 'Razón Social Proveedor')
    col_document    = get_col('N° Documento', 'Nº Documento', 'Número Documento', 'Numero Documento', 'Folio', 'N° Factura')
    col_purchase_order = get_col('Orden de Compra', 'orden de compra', 'código oc', 'codigo oc')
    col_region      = get_col('Región', 'region', 'región')
    col_comuna      = get_col('Comuna', 'comuna')
    # Evidencia y Total son columnas de solo lectura en import

    # Validar columnas mínimas obligatorias
    missing = []
    if not col_fecha:    missing.append('Fecha')
    if not col_proyecto: missing.append('Centro de Costos/Proyecto')
    if not col_neto:     missing.append('Monto Neto (CLP)')
    # Proveedor RUT is optional. Rows without it are imported for later review.

    if missing:
        return {
            'row_count': len(df),
            'valid_rows': 0,
            'review_rows': 0,
            'imported_count': 0,
            'report_count': 0,
            'pending_categories': [],
            'errors': [{
                'row': None,
                'message': f"Faltan columnas obligatorias: {', '.join(missing)}. Por favor descarga y usa la plantilla oficial.",
            }],
        }

    errors = []
    success_count = 0
    pending = []
    pending_vendors = {}
    pending_categories = {}
    review_category_names = set()

    def add_error(message, row=None):
        errors.append({'row': row, 'message': message})

    def flag_review(expense, message):
        expense.needs_review = True
        notes = [note.strip() for note in expense.review_notes.split(';') if note.strip()]
        if message not in notes:
            notes.append(message)
        expense.review_notes = '; '.join(notes)

    def result():
        invalid_rows = {error['row'] for error in errors if error['row'] is not None}
        valid_rows = sum(1 for item in pending if item['row_num'] not in invalid_rows)
        review_rows = sum(
            1 for item in pending
            if item['row_num'] not in invalid_rows and item['expense'].needs_review
        )
        report_groups = {
            (item['expense'].project_id, item['report_group'])
            for item in pending
            if item['row_num'] not in invalid_rows and item['expense'].is_reimbursement
        }
        ordered_errors = sorted(errors, key=lambda error: (error['row'] is not None, error['row'] or 0))
        return {
            'row_count': len(df),
            'valid_rows': valid_rows,
            'review_rows': review_rows,
            'imported_count': success_count,
            'report_count': len(report_groups),
            'pending_categories': sorted(review_category_names),
            'errors': ordered_errors,
        }

    seen_similar = {}
    seen_documents = {}
    projects = list(Project.objects.all())
    project_codes = {p.code.casefold(): p for p in projects}
    project_names = {p.name.casefold(): p for p in projects}
    project_aliases = {
        alias.value.casefold(): alias.project
        for alias in ProjectAlias.objects.select_related('project').all()
    }
    vendors = {_normalize_rut(v.rut): v for v in Vendor.objects.all()}
    categories = list(Category.objects.all())
    categories_by_key = {}
    for category in categories:
        categories_by_key.setdefault(_normalize_lookup(category.code), category)
        categories_by_key.setdefault(_normalize_lookup(category.name), category)
    from procurement.models import PurchaseOrder
    purchase_orders = {
        order.code.casefold(): order
        for order in PurchaseOrder.objects.select_related('project', 'vendor').all()
    }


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
                if not any(val(col) for col in columns):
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
                    add_error(f"Fecha inválida '{fecha_raw}'. Usa formato YYYY-MM-DD.", row_num)
                    continue

                # ---- Proyecto / Centro de Costos ----
                proj_raw = val(col_proyecto)
                if not proj_raw:
                    add_error('Centro de Costos/Proyecto es obligatorio.', row_num)
                    continue
                project_key = proj_raw.casefold()
                project = (
                    project_codes.get(project_key)
                    or project_names.get(project_key)
                    or project_aliases.get(project_key)
                )
                if not project:
                    add_error(f"Proyecto/Centro '{proj_raw}' no encontrado en el sistema.", row_num)
                    continue

                # ---- Monto Neto ----
                neto_raw = val(col_neto)
                try:
                    amount_clp = _parse_money(neto_raw, 'Monto Neto (CLP)', required=True)
                except ValueError as exc:
                    add_error(str(exc), row_num)
                    continue

                # ---- Proveedor ----
                # A new valid RUT creates a reviewable vendor. Without a RUT,
                # retain the source name on the expense and flag it for review.
                vendor_name = val(col_prov_name)
                rut_key = _normalize_rut(rut_raw) if rut_raw else ''
                vendor = None
                vendor_requires_review = False
                if rut_key:
                    if not _valid_rut_key(rut_key):
                        add_error(f"RUT de proveedor inválido '{rut_raw}'.", row_num)
                        continue
                    vendor = vendors.get(rut_key) or pending_vendors.get(rut_key)
                    if not vendor:
                        formatted_rut = _format_rut(rut_key)
                        vendor = Vendor(
                            rut=formatted_rut,
                            name=(vendor_name or f'Proveedor {formatted_rut}')[:200],
                            provider_type='AMBOS',
                            needs_review=True,
                        )
                        pending_vendors[rut_key] = vendor
                    vendor_requires_review = bool(vendor.needs_review)
                else:
                    vendor_requires_review = True
                    vendor_name = vendor_name or 'Proveedor no informado'

                purchase_order = None
                purchase_order_raw = val(col_purchase_order)
                if purchase_order_raw:
                    purchase_order = purchase_orders.get(purchase_order_raw.casefold())
                    if not purchase_order:
                        add_error(f"Orden de Compra '{purchase_order_raw}' no encontrada.", row_num)
                        continue
                    if purchase_order.project_id != project.pk:
                        add_error('La Orden de Compra pertenece a otro proyecto.', row_num)
                        continue
                    if vendor is None or purchase_order.vendor_id != vendor.pk:
                        add_error('La Orden de Compra pertenece a otro proveedor.', row_num)
                        continue
                    if purchase_order.status == 'CANCELADA':
                        add_error('No se puede imputar un gasto a una Orden de Compra cancelada.', row_num)
                        continue

                # ---- Montos opcionales ----
                try:
                    tax_amount = _parse_money(val(col_tax_amount), 'Monto Impuesto (CLP)')
                    total_clp = _parse_money(val(col_total_clp), 'Monto Total (CLP)')
                except ValueError as exc:
                    add_error(str(exc), row_num)
                    continue
                if total_clp == Decimal('0'):
                    total_clp = amount_clp + tax_amount
                if total_clp > MAX_MONEY:
                    add_error(
                        'Monto Total (CLP): la suma calculada supera el máximo permitido de 9.999.999.999.999,99.',
                        row_num,
                    )
                    continue

                # ---- Tipo de Impuesto ----
                tax_raw = val(col_tax_type)
                tax_type, tax_requires_review = _normalize_tax_type(
                    tax_raw,
                    tax_amount,
                )

                # ---- Moneda ----
                moneda_raw = val(col_moneda).upper()
                if moneda_raw not in ('', 'CLP', 'USD'):
                    add_error('Moneda inválida. Usa CLP o USD.', row_num)
                    continue
                currency = CurrencyEnum.USD if moneda_raw == 'USD' else CurrencyEnum.CLP

                # ---- Rendición ----
                rendicion_raw = val(col_rendicion).upper()
                is_reimbursement = rendicion_raw in ('SÍ', 'SI', 'S', 'YES', 'Y', '1', 'TRUE')

                # ---- Categoría ----
                category_raw = val(col_category)
                if is_reimbursement and not category_raw:
                    add_error('Categoría es obligatoria para los gastos de rendición.', row_num)
                    continue
                category = None
                category_requires_review = False
                category_key = _normalize_lookup(category_raw)
                if category_key:
                    category = categories_by_key.get(category_key) or pending_categories.get(category_key)
                    if category is None:
                        digest = hashlib.sha256(category_key.encode('utf-8')).hexdigest()[:12].upper()
                        category = Category(
                            code=f'IMP-{digest}',
                            name=category_raw[:200],
                            description='Categoría creada automáticamente desde una importación de gastos.',
                            is_active=False,
                            needs_review=True,
                        )
                        pending_categories[category_key] = category
                    category_requires_review = bool(
                        category.needs_review
                        or not category.is_active
                        or (category.pk and category.children.exists())
                    )
                    if category_requires_review:
                        review_category_names.add(category.name)

                group_raw = val(col_report_group)
                report_group = _normalize_lookup(group_raw) if group_raw else f'auto:{project.pk}'

                # ---- Responsable ----
                # The importing user owns every row. Keep the spreadsheet value
                # only for traceability; it never blocks the import.
                responsable_raw = val(col_responsable)
                responsible_person = user
                document_number = val(col_document) or None

                # ---- Región y Comuna ----
                region_val = val(col_region) or None
                comuna_val = val(col_comuna) or None

                # ---- Construir y guardar Expense ----
                expense = Expense(
                    user=user,
                    vendor=vendor,
                    project=project,
                    purchase_order=purchase_order,
                    category=category,
                    date=expense_date,
                    amount_clp=amount_clp,
                    tax_type=tax_type,
                    tax_amount_clp=tax_amount,
                    total_amount_clp=total_clp,
                    currency=currency,
                    is_reimbursement=is_reimbursement,
                    responsible_person=responsible_person,
                    responsible_name=responsable_raw,
                    document_number=document_number,
                    vendor_name=vendor_name,
                    tax_type_source=tax_raw,
                    needs_review=vendor_requires_review or tax_requires_review or category_requires_review,
                    review_notes='; '.join(filter(None, [
                        'Proveedor pendiente de completar o revisar' if vendor_requires_review else '',
                        f"Tipo de impuesto original pendiente de revisar: {tax_raw}" if tax_requires_review else '',
                        f"Categoría pendiente de revisión: {category_raw}" if category_requires_review else '',
                    ])),
                    region=region_val,
                    comuna=comuna_val,
                    description=f"Importado masivamente — {proj_raw}",
                    import_source_hash=source_hash,
                    import_source_row=row_num,
                )

                # Columns are always denominated in CLP, including imported USD originals.
                from django.core.exceptions import ValidationError
                duplicate_vendor_key = rut_key or f"NAME:{vendor_name.casefold()}"
                if document_number:
                    document_key = (duplicate_vendor_key, document_number.casefold())
                    if document_key in seen_documents:
                        add_error(
                            f"El documento '{document_number}' ya aparece en la fila {seen_documents[document_key]} para el mismo proveedor.",
                            row_num,
                        )
                        continue
                    seen_documents[document_key] = row_num

                similar_key = (duplicate_vendor_key, expense_date, amount_clp)
                if similar_key in seen_similar:
                    first_row, first_expense = seen_similar[similar_key]
                    note = f'Posible coincidencia con otra fila del archivo (filas {first_row} y {row_num})'
                    flag_review(first_expense, note)
                    flag_review(expense, note)
                else:
                    seen_similar[similar_key] = (row_num, expense)
                if not tax_amount.is_finite() or not total_clp.is_finite() or tax_amount < 0 or total_clp < 0:
                    add_error('Los montos deben ser finitos y no negativos.', row_num)
                    continue
                try:
                    exclude = ['expense_code']
                    if vendor is not None and vendor.pk is None:
                        exclude.append('vendor')
                    if category is not None and category.pk is None:
                        exclude.append('category')
                    expense.full_clean(
                        exclude=exclude,
                        validate_unique=False,
                        validate_constraints=False,
                    )
                except ValidationError as exc:
                    add_error(' '.join(exc.messages), row_num)
                    continue
                pending.append({
                    'row_num': row_num,
                    'expense': expense,
                    'rut_key': rut_key,
                    'category_key': category_key,
                    'report_group': report_group,
                    'report_group_label': group_raw,
                })

            if not pending and not errors:
                add_error('El archivo solo contiene ejemplos o filas vacías.')
            if persist:
                # Serialize importers using the existing project rows, in a stable order.
                list(Project.objects.select_for_update().filter(
                    pk__in={item['expense'].project_id for item in pending}
                ).order_by('pk'))
                resolved_vendors = {
                    _normalize_rut(vendor.rut): vendor
                    for vendor in Vendor.objects.select_for_update().all()
                }
                for item in pending:
                    expense = item['expense']
                    rut_key = item['rut_key']
                    if rut_key and rut_key in resolved_vendors:
                        expense.vendor = resolved_vendors[rut_key]
            previously_imported_rows = set(Expense.objects.filter(
                import_source_hash=source_hash,
                import_source_row__in=[item['row_num'] for item in pending],
            ).values_list('import_source_row', flat=True))
            for item in pending:
                row_num = item['row_num']
                if row_num in previously_imported_rows:
                    add_error('Esta fila ya fue importada anteriormente desde el mismo archivo.', row_num)

            existing_documents = set(Expense.objects.filter(
                vendor_id__in={item['expense'].vendor_id for item in pending if item['expense'].vendor_id},
                document_number__isnull=False,
            ).exclude(document_number='').values_list('vendor__rut', 'document_number'))
            existing_documents = {
                (_normalize_rut(rut), document.casefold())
                for rut, document in existing_documents
            }
            existing_similar = set(Expense.objects.filter(
                vendor_id__in={item['expense'].vendor_id for item in pending if item['expense'].vendor_id},
                date__in={item['expense'].date for item in pending}
            ).values_list('vendor__rut', 'date', 'amount_clp'))
            existing_similar = {
                (_normalize_rut(rut), expense_date, amount)
                for rut, expense_date, amount in existing_similar
            }
            for item in pending:
                row_num = item['row_num']
                expense = item['expense']
                rut_key = item['rut_key']
                if (
                    rut_key
                    and expense.document_number
                    and (rut_key, expense.document_number.casefold()) in existing_documents
                ):
                    add_error(
                        f"El documento '{expense.document_number}' ya fue registrado para este proveedor.",
                        row_num,
                    )
                elif rut_key and (rut_key, expense.date, expense.amount_clp) in existing_similar:
                    flag_review(expense, 'Coincide en proveedor, fecha y monto con un gasto existente')
            if errors:
                return result()
            if persist:
                for rut_key, vendor in pending_vendors.items():
                    if rut_key not in resolved_vendors:
                        vendor.save()
                        resolved_vendors[rut_key] = vendor

                resolved_categories = {}
                for stored_category in Category.objects.select_for_update().all():
                    resolved_categories.setdefault(_normalize_lookup(stored_category.code), stored_category)
                    resolved_categories.setdefault(_normalize_lookup(stored_category.name), stored_category)
                for category_key, category in pending_categories.items():
                    resolved = resolved_categories.get(category_key)
                    if resolved is None:
                        resolved, _ = Category.objects.get_or_create(
                            code=category.code,
                            defaults={
                                'name': category.name,
                                'description': category.description,
                                'is_active': False,
                                'needs_review': True,
                            },
                        )
                        resolved_categories[category_key] = resolved

                report_groups = {}
                for item in pending:
                    expense = item['expense']
                    category_key = item['category_key']
                    if category_key:
                        expense.category = resolved_categories.get(category_key, expense.category)
                    if expense.is_reimbursement:
                        group_key = (expense.project_id, item['report_group'])
                        report_groups.setdefault(group_key, []).append(item)

                for group_items in report_groups.values():
                    group_expenses = [item['expense'] for item in group_items]
                    project = group_expenses[0].project
                    start_date = min(expense.date for expense in group_expenses)
                    end_date = max(expense.date for expense in group_expenses)
                    label = group_items[0]['report_group_label'] or project.code
                    report = ExpenseReport.objects.create(
                        report_code=f'EXP-REP-{start_date.year}-{uuid4().hex[:12]}',
                        title=f'Rendición importada {label}'[:250],
                        user=user,
                        project=project,
                        start_date=start_date,
                        end_date=end_date,
                        purpose=f'Rendición creada automáticamente desde importación de gastos ({label}).',
                        status=ExpenseReportStatusEnum.BORRADOR,
                    )
                    for expense in group_expenses:
                        expense.report = report

                for item in pending:
                    expense = item['expense']
                    rut_key = item['rut_key']
                    if rut_key:
                        expense.vendor = resolved_vendors[rut_key]
                    expense.save()
                    success_count += 1

    except ValueError:
        if not errors:
            add_error('No se pudo procesar la importación.')
    except Exception as e:
        logger.exception('Unexpected error processing expense import')
        add_error('No se pudo procesar la importación.')

    return result()


def preview_expenses_from_excel(file, user):
    return _process_expenses_from_excel(file, user, persist=False)


def import_expenses_from_excel_result(file, user):
    return _process_expenses_from_excel(file, user, persist=True)


def import_expenses_from_excel(file, user):
    result = import_expenses_from_excel_result(file, user)
    return result['imported_count'], [
        f"Fila {error['row']}: {error['message']}" if error['row'] else error['message']
        for error in result['errors']
    ]


def generate_import_error_report(errors):
    dataframe = pd.DataFrame(
        [{'Fila': error.get('row') or '', 'Error': error['message']} for error in errors],
        columns=['Fila', 'Error'],
    )
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        dataframe.to_excel(writer, index=False, sheet_name='Errores')
        worksheet = writer.sheets['Errores']
        worksheet.column_dimensions['A'].width = 12
        worksheet.column_dimensions['B'].width = 90
    return output.getvalue()
