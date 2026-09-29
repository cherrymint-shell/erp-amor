from django.shortcuts import redirect, get_object_or_404
from expenses.ui import render
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.db.models import Sum, Count, Q
from decimal import Decimal
from datetime import date

from .models import (
    ItemCatalog, PurchaseRequisition, RequisitionItem,
    PurchaseOrder, PurchaseOrderItem, GoodsReceipt, ThreeWayMatch,
    RequisitionStatusEnum, PurchaseOrderStatusEnum, MatchStatusEnum
)
from .forms import (
    ItemCatalogForm, PurchaseRequisitionForm, PurchaseOrderForm,
    GoodsReceiptForm, ThreeWayMatchForm
)
from .services.matching import ThreeWayMatchingEngine
from expenses.models import Project, Vendor, Category
from expenses.services.audit import audit_timeline, record_state_transition
from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.views.decorators.http import require_POST
from expenses.decorators import role_required
from expenses.permissions import is_admin, is_finance, can_manage_project, visible_requisitions, visible_purchase_orders
from .forms import purchase_lines
from uuid import uuid4

def document_code(prefix):
    return f"{prefix}-{date.today().year}-{uuid4().hex[:12]}"

# ----------------- CATALOG VIEWS -----------------
@login_required
def catalog_list(request):
    query = request.GET.get('q', '')
    cat_id = request.GET.get('category', '')
    
    items = ItemCatalog.objects.filter(is_active=True).select_related('category', 'preferred_vendor')
    if query:
        items = items.filter(Q(name__icontains=query) | Q(code__icontains=query) | Q(specifications__icontains=query))
    if cat_id:
        items = items.filter(category_id=cat_id)
        
    categories = Category.objects.filter(is_active=True)
    return render(request, 'procurement/catalog_list.html', {
        'items': items,
        'categories': categories,
        'selected_cat': cat_id,
        'query': query,
    })

@login_required
@role_required('Administrador', 'Administrador Finanzas')
def catalog_create(request):
    if request.method == 'POST':
        form = ItemCatalogForm(request.POST)
        if form.is_valid():
            item = form.save()
            messages.success(request, f"Ítem {item.code} - {item.name} agregado al catálogo.")
            return redirect('procurement:catalog_list')
    else:
        form = ItemCatalogForm()
    return render(request, 'procurement/catalog_form.html', {'form': form, 'title': 'Nuevo Ítem de Catálogo'})

@login_required
@role_required('Administrador', 'Administrador Finanzas')
def catalog_edit(request, pk):
    item = get_object_or_404(ItemCatalog, pk=pk)
    if request.method == 'POST':
        form = ItemCatalogForm(request.POST, instance=item)
        if form.is_valid():
            item = form.save()
            messages.success(request, f"Ítem {item.code} actualizado.")
            return redirect('procurement:catalog_list')
    else:
        form = ItemCatalogForm(instance=item)
    return render(request, 'procurement/catalog_form.html', {'form': form, 'title': f"Editar Ítem: {item.code}"})


# ----------------- REQUISITION VIEWS -----------------
@login_required
def requisition_list(request):
    requisitions = visible_requisitions(
        request.user,
        PurchaseRequisition.objects.select_related('requester', 'project', 'approved_by'),
    ).order_by('-created_at')
    
    status_filter = request.GET.get('status')
    if status_filter:
        requisitions = requisitions.filter(status=status_filter)
        
    return render(request, 'procurement/requisition_list.html', {
        'requisitions': requisitions,
        'selected_status': status_filter,
    })

@login_required
@transaction.atomic
def requisition_create(request):
    lines = purchase_lines(request)
    if request.method == 'POST':
        form = PurchaseRequisitionForm(request.POST)
        if form.is_valid() and lines.is_valid():
            req = form.save(commit=False)
            req.requester = request.user
            
            # Generate code REQ-2026-XXXX
            req.code = document_code('REQ')
            req.status = RequisitionStatusEnum.SOLICITADA
            req.save()
            
            # Process dynamic items submitted
            total_est = Decimal('0')
            for line in lines.cleaned_data:
                if not line or line.get('DELETE'):
                    continue
                desc, qty, price = line['description'], line['quantity'], line['unit_price']
                cat_obj = line.get('catalog_item')
                subtotal = qty * price
                total_est += subtotal
                
                RequisitionItem.objects.create(
                    requisition=req,
                    catalog_item=cat_obj,
                    description=desc,
                    quantity=qty,
                    unit_price=price,
                    subtotal=subtotal
                )
                
            req.total_estimated_clp = total_est
            req.save(update_fields=['total_estimated_clp'])
            
            messages.success(request, f"Requisición {req.code} creada con éxito y enviada a revisión técnica.")
            return redirect('procurement:requisition_detail', pk=req.pk)
    else:
        form = PurchaseRequisitionForm()
        
    catalog_items = ItemCatalog.objects.filter(is_active=True).order_by('code')
    return render(request, 'procurement/requisition_form.html', {
        'form': form,
        'catalog_items': catalog_items, 'lines': lines
    })

@login_required
def requisition_detail(request, pk):
    req = get_object_or_404(visible_requisitions(
        request.user,
        PurchaseRequisition.objects.select_related('requester', 'project', 'approved_by'),
    ), pk=pk)
    purchase_order = req.purchase_orders.select_related('requisition').prefetch_related('receipts', 'expenses', 'items').first()
    process_trace = []
    quantity_summary = None
    if purchase_order:
        from .services.traceability import purchase_quantity_summary, purchase_trace
        process_trace = purchase_trace(purchase_order)
        quantity_summary = purchase_quantity_summary(purchase_order)
    return render(request, 'procurement/requisition_detail.html', {
        'req': req, 'vendors': Vendor.objects.filter(is_active=True),
        'can_approve_tech': is_admin(request.user) or (req.project_id and can_manage_project(request.user, req.project)),
        'timeline': audit_timeline('PurchaseRequisition', req.code),
        'process_trace': process_trace, 'quantity_summary': quantity_summary,
    })

@login_required
@transaction.atomic
@require_POST
def requisition_action(request, pk, action):
    req = get_object_or_404(PurchaseRequisition.objects.select_for_update(), pk=pk)
    technical = is_admin(request.user) or (req.project_id and can_manage_project(request.user, req.project))
    finance = is_finance(request.user)
    expected = {'approve_tech': [RequisitionStatusEnum.SOLICITADA],
                'approve_finance': [RequisitionStatusEnum.APROBADA_TECNICA],
                'convert_po': [RequisitionStatusEnum.APROBADA_FINANZAS],
                'reject': [RequisitionStatusEnum.SOLICITADA, RequisitionStatusEnum.APROBADA_TECNICA]}
    allowed = technical if action == 'approve_tech' else (technical or finance if action == 'reject' else finance)
    if not allowed:
        raise PermissionDenied
    if action not in expected or req.status not in expected[action]:
        messages.error(request, 'La solicitud cambió de estado o esta acción ya fue realizada.')
        return redirect('procurement:requisition_detail', pk=pk)
    old_status = req.status
    if request.method == 'POST':
        if action == 'approve_tech':
            req.status = RequisitionStatusEnum.APROBADA_TECNICA
            req.technical_approved_by = request.user
            req.technical_approved_at = timezone.now()
            messages.success(request, f"Requisición {req.code} aprobada técnicamente.")
        elif action == 'approve_finance':
            req.status = RequisitionStatusEnum.APROBADA_FINANZAS
            req.approved_by = request.user
            req.approved_at = timezone.now()
            messages.success(request, f"Requisición {req.code} aprobada por Finanzas. Lista para emitir OC.")
        elif action == 'reject':
            req.status = RequisitionStatusEnum.RECHAZADA
            req.rejection_reason = request.POST.get('reason', 'Sin motivo especificado')
            messages.warning(request, f"Requisición {req.code} rechazada.")
        elif action == 'convert_po':
            # Create PO directly
            po_code = document_code('OC')
            
            # Default vendor: from first catalog item or first available
            vendor = None
            first_item = req.items.first()
            if first_item and first_item.catalog_item and first_item.catalog_item.preferred_vendor:
                vendor = first_item.catalog_item.preferred_vendor
            else:
                vendor = Vendor.objects.filter(pk=request.POST.get('vendor')).first() if request.POST.get('vendor', '').isdigit() else None
            if vendor is None:
                messages.error(request, 'Selecciona un proveedor para emitir la orden.')
                return redirect('procurement:requisition_detail', pk=pk)
                
            po = PurchaseOrder.objects.create(
                code=po_code,
                requisition=req,
                vendor=vendor,
                project=req.project,
                issuer=request.user,
                issue_date=date.today(),
                payment_terms="30 Días Contra Factura",
                delivery_address="Casa Matriz EFINTEL / Terreno Faena",
                net_amount_clp=req.total_estimated_clp,
                tax_rate=Decimal('19.00'),
                tax_amount_clp=(req.total_estimated_clp * Decimal('0.19')).quantize(Decimal('1')),
                total_amount_clp=(req.total_estimated_clp * Decimal('1.19')).quantize(Decimal('1')),
                status=PurchaseOrderStatusEnum.EMITIDA
            )
            
            for item in req.items.all():
                PurchaseOrderItem.objects.create(
                    purchase_order=po,
                    catalog_item=item.catalog_item,
                    description=item.description,
                    quantity=item.quantity,
                    unit_price_net=item.unit_price,
                    subtotal_net=item.subtotal
                )
                
            req.status = RequisitionStatusEnum.CONVERTIDA_OC
            req.save(update_fields=['status'])
            record_state_transition(
                request.user, 'PurchaseRequisition', req.code, 'CONVERT_TO_PO',
                old_status, req.status, f'Orden de Compra generada: {po.code}',
            )
            record_state_transition(
                request.user, 'PurchaseOrder', po.code, 'ISSUE_PURCHASE_ORDER',
                '', po.status, f'Emitida desde requisición {req.code}.',
            )
            
            messages.success(request, f"Se generó exitosamente la Orden de Compra {po.code} a partir de la requisición.")
            return redirect('procurement:purchase_order_detail', pk=po.pk)

        req.save()
        record_state_transition(
            request.user,
            'PurchaseRequisition',
            req.code,
            {'approve_tech': 'APPROVE_TECHNICAL', 'approve_finance': 'APPROVE_FINANCE', 'reject': 'REJECT'}[action],
            old_status,
            req.status,
            req.rejection_reason if action == 'reject' else '',
        )
    return redirect('procurement:requisition_detail', pk=pk)


# ----------------- PURCHASE ORDER VIEWS -----------------
@login_required
def purchase_order_list(request):
    orders = visible_purchase_orders(
        request.user,
        PurchaseOrder.objects.select_related('vendor', 'project', 'issuer'),
    ).order_by('-issue_date', '-created_at')
    status_filter = request.GET.get('status')
    if status_filter:
        orders = orders.filter(status=status_filter)
        
    totals = orders.aggregate(
        total_net=Sum('net_amount_clp'),
        total_tax=Sum('tax_amount_clp'),
        total_gross=Sum('total_amount_clp')
    )
    return render(request, 'procurement/purchase_order_list.html', {
        'orders': orders,
        'selected_status': status_filter,
        'total_net': totals['total_net'] or 0,
        'total_tax': totals['total_tax'] or 0,
        'total_gross': totals['total_gross'] or 0,
    })

@login_required
@transaction.atomic
@role_required('Administrador', 'Administrador Finanzas')
def purchase_order_create(request):
    lines = purchase_lines(request)
    if request.method == 'POST':
        form = PurchaseOrderForm(request.POST)
        if form.is_valid() and lines.is_valid():
            po = form.save(commit=False)
            po.issuer = request.user
            po.code = document_code('OC')
            po.save()
            
            # Items
            neto_total = Decimal('0')
            for line in lines.cleaned_data:
                if not line or line.get('DELETE'):
                    continue
                desc, qty, price = line['description'], line['quantity'], line['unit_price']
                cat_obj = line.get('catalog_item')
                subtotal = qty * price
                neto_total += subtotal
                
                PurchaseOrderItem.objects.create(
                    purchase_order=po,
                    catalog_item=cat_obj,
                    description=desc,
                    quantity=qty,
                    unit_price_net=price,
                    subtotal_net=subtotal
                )
                
            po.net_amount_clp = neto_total
            po.tax_amount_clp = (neto_total * Decimal('0.19')).quantize(Decimal('1'))
            po.total_amount_clp = po.net_amount_clp + po.tax_amount_clp
            po.save()
            
            messages.success(request, f"Orden de Compra {po.code} generada exitosamente.")
            return redirect('procurement:purchase_order_detail', pk=po.pk)
    else:
        form = PurchaseOrderForm(initial={'issue_date': date.today()})
        
    catalog_items = ItemCatalog.objects.filter(is_active=True).order_by('code')
    return render(request, 'procurement/purchase_order_form.html', {
        'form': form,
        'catalog_items': catalog_items, 'lines': lines
    })

@login_required
def purchase_order_detail(request, pk):
    po = get_object_or_404(visible_purchase_orders(
        request.user,
        PurchaseOrder.objects.select_related('vendor', 'project', 'issuer', 'requisition'),
    ), pk=pk)
    from .services.traceability import purchase_quantity_summary, purchase_trace
    return render(request, 'procurement/purchase_order_detail.html', {
        'po': po, 'timeline': audit_timeline('PurchaseOrder', po.code),
        'process_trace': purchase_trace(po),
        'quantity_summary': purchase_quantity_summary(po),
    })


# ----------------- GOODS RECEIPT VIEWS -----------------
@login_required
@transaction.atomic
def goods_receipt_create(request, po_pk=None):
    initial = {'receipt_date': date.today()}
    if po_pk:
        po = get_object_or_404(visible_purchase_orders(request.user, PurchaseOrder.objects.all()), pk=po_pk)
        if not (is_finance(request.user) or can_manage_project(request.user, po.project)):
            raise PermissionDenied
        initial['purchase_order'] = po

    if request.method == 'POST':
        form = GoodsReceiptForm(request.POST)
        if form.is_valid():
            gr = form.save(commit=False)
            po = PurchaseOrder.objects.select_for_update().get(pk=gr.purchase_order_id)
            if not (is_finance(request.user) or can_manage_project(request.user, po.project)):
                raise PermissionDenied
            if po.status not in (PurchaseOrderStatusEnum.EMITIDA, PurchaseOrderStatusEnum.ENVIADA_PROVEEDOR, PurchaseOrderStatusEnum.RECEPCION_PARCIAL):
                form.add_error('purchase_order', 'Esta orden no admite otra recepción.')
                return render(request, 'procurement/goods_receipt_form.html', {'form': form})
            gr.purchase_order = po
            gr.received_by = request.user
            gr.code = document_code('REC')
            gr.save()
            
            # Update PO status to reception
            po = gr.purchase_order
            old_status = po.status
            po.status = PurchaseOrderStatusEnum.RECEPCION_TOTAL if gr.technical_conformity else PurchaseOrderStatusEnum.RECEPCION_PARCIAL
            po.save(update_fields=['status'])
            record_state_transition(
                request.user, 'PurchaseOrder', po.code, 'RECORD_GOODS_RECEIPT',
                old_status, po.status, f'Recepción {gr.code}.',
            )
            
            messages.success(request, f"Acta de Recepción {gr.code} registrada conforme para la OC {po.code}.")
            return redirect('procurement:purchase_order_detail', pk=po.pk)
    else:
        form = GoodsReceiptForm(initial=initial)
    return render(request, 'procurement/goods_receipt_form.html', {'form': form})


# ----------------- 3-WAY MATCHING VIEWS -----------------
@login_required
@role_required('Administrador', 'Administrador Finanzas')
def three_way_match_list(request):
    matches = ThreeWayMatch.objects.select_related('purchase_order', 'goods_receipt', 'matched_by', 'purchase_order__vendor').all().order_by('-created_at')
    
    # Also find POs pending matching
    matched_po_ids = ThreeWayMatch.objects.values_list('purchase_order_id', flat=True)
    pending_pos = PurchaseOrder.objects.exclude(id__in=matched_po_ids).select_related('vendor', 'project')
    
    return render(request, 'procurement/three_way_match.html', {
        'matches': matches,
        'pending_pos': pending_pos
    })

@login_required
@transaction.atomic
@role_required('Administrador', 'Administrador Finanzas')
def three_way_match_create(request):
    po_id = request.GET.get('po_id') or request.POST.get('purchase_order')
    po = get_object_or_404(PurchaseOrder, pk=po_id) if po_id else None

    if request.method == 'POST':
        form = ThreeWayMatchForm(request.POST)
        if form.is_valid():
            match = form.save(commit=False)
            match.purchase_order = PurchaseOrder.objects.select_for_update().get(pk=match.purchase_order_id)
            if ThreeWayMatch.objects.filter(purchase_order=match.purchase_order, dte_invoice_number=match.dte_invoice_number).exists():
                form.add_error('dte_invoice_number', 'Esta factura ya fue conciliada para la orden.')
                return render(request, 'procurement/three_way_match_form.html', {'form': form, 'po': po})
            if match.purchase_order.status == PurchaseOrderStatusEnum.CANCELADA:
                form.add_error('purchase_order', 'La orden está cancelada.')
                return render(request, 'procurement/three_way_match_form.html', {'form': form, 'po': po})
            match.matched_by = request.user
            match.matched_at = timezone.now()
            
            # Evaluate match with engine (0% tolerance)
            eval_result = ThreeWayMatchingEngine.evaluate_match(
                po=match.purchase_order,
                goods_receipt=match.goods_receipt,
                dte_invoice_net=match.dte_net_amount,
                dte_invoice_total=match.dte_total_amount,
                dte_invoice_rut=match.dte_invoice_rut
            )
            
            match.price_difference_clp = eval_result['price_difference']
            old_match_status = match.match_status
            match.match_status = eval_result['status']
            match.save()
            record_state_transition(
                request.user, 'ThreeWayMatch', match.pk, 'RECONCILE_INVOICE',
                old_match_status, match.match_status, match.resolution_notes,
            )
            
            if eval_result['is_match']:
                old_po_status = match.purchase_order.status
                match.purchase_order.status = PurchaseOrderStatusEnum.CONCILIADA_MATCH
                match.purchase_order.save(update_fields=['status'])
                record_state_transition(
                    request.user, 'PurchaseOrder', match.purchase_order.code, 'RECONCILE_PURCHASE_ORDER',
                    old_po_status, match.purchase_order.status, f'Factura {match.dte_invoice_number} conciliada.',
                )
                messages.success(request, f"¡3-Way Match Exitoso! {eval_result['message']}")
            else:
                messages.warning(request, f"Alerta 3-Way Match: {eval_result['message']}")
                
            return redirect('procurement:three_way_match_list')
    else:
        initial = {'dte_invoice_date': date.today()}
        if po:
            initial['purchase_order'] = po
            initial['dte_net_amount'] = po.net_amount_clp
            initial['dte_tax_amount'] = po.tax_amount_clp
            initial['dte_total_amount'] = po.total_amount_clp
            initial['dte_invoice_rut'] = po.vendor.rut
            latest_receipt = po.receipts.first()
            if latest_receipt:
                initial['goods_receipt'] = latest_receipt
        form = ThreeWayMatchForm(initial=initial)
        
    return render(request, 'procurement/three_way_match_form.html', {'form': form, 'po': po})
