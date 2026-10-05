from django.shortcuts import redirect, get_object_or_404
from expenses.ui import render
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.http import HttpResponse
from django.core.exceptions import PermissionDenied
from django.views.decorators.http import require_POST
from django.utils.text import slugify
from django.db import transaction
from django.db.models import Q, Count, Avg
from decimal import Decimal
from datetime import date
import json

from .models import SpecialistCandidate, EvaluationRubric7D, SpecialistCategoryEnum, SeniorityEnum, CandidateStatusEnum
from .forms import SpecialistCandidateForm, EvaluationRubric7DForm
from .services.rubric import TalentScoringEngine
from .taxonomy import SPECIALTY_TAXONOMY
from expenses.chile_regions import REGIONS_COMMUNES
from expenses.services.audit import audit_timeline
from expenses.services.audit import record_state_transition
from expenses.permissions import is_admin
from expenses.models import AuditLog
from .services.pdf import build_candidate_pdf

@login_required
def candidate_list(request):
    candidates = SpecialistCandidate.objects.prefetch_related('evaluations').all().order_by('-created_at')
    
    # Filter params
    category = request.GET.get('category')
    seniority = request.GET.get('seniority')
    trl = request.GET.get('trl')
    status = request.GET.get('status')
    query = request.GET.get('q')

    if category:
        candidates = candidates.filter(category_code=category)
    if seniority:
        candidates = candidates.filter(seniority=seniority)
    if trl and trl.isdigit():
        candidates = candidates.filter(trl_level=int(trl))
    if status:
        candidates = candidates.filter(status=status)
    if query:
        candidates = candidates.filter(
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query) |
            Q(rut__icontains=query) |
            Q(specialty_title__icontains=query) |
            Q(summary__icontains=query)
        )

    # Statistics
    stats = {
        'total': SpecialistCandidate.objects.count(),
        'approved': SpecialistCandidate.objects.filter(status=CandidateStatusEnum.APROBADO_CARTERA).count(),
        'reserve': SpecialistCandidate.objects.filter(status=CandidateStatusEnum.EN_RESERVA).count(),
        'evaluating': SpecialistCandidate.objects.filter(status=CandidateStatusEnum.EN_EVALUACION).count(),
    }

    return render(request, 'talent/candidate_list.html', {
        'candidates': candidates,
        'stats': stats,
        'categories': SpecialistCategoryEnum.choices,
        'seniorities': SeniorityEnum.choices,
        'statuses': CandidateStatusEnum.choices,
        'selected_category': category,
        'selected_seniority': seniority,
        'selected_trl': trl,
        'selected_status': status,
        'query': query,
    })

@login_required
def candidate_create(request):
    if request.method == 'POST':
        form = SpecialistCandidateForm(request.POST)
        if form.is_valid():
            cand = form.save()
            messages.success(request, f"Especialista {cand.full_name} registrado en cartera.")
            return redirect('talent:candidate_detail', pk=cand.pk)
    else:
        form = SpecialistCandidateForm()
    return render(request, 'talent/candidate_form.html', {
        'form': form, 
        'title': 'Registrar Nuevo Especialista I+D+i',
        'regions_communes': REGIONS_COMMUNES,
        'taxonomy_data': SPECIALTY_TAXONOMY,
    })

@login_required
def candidate_edit(request, pk):
    cand = get_object_or_404(SpecialistCandidate, pk=pk)
    if request.method == 'POST':
        form = SpecialistCandidateForm(request.POST, instance=cand)
        if form.is_valid():
            cand = form.save()
            messages.success(request, f"Perfil de {cand.full_name} actualizado.")
            return redirect('talent:candidate_detail', pk=cand.pk)
    else:
        form = SpecialistCandidateForm(instance=cand)
    return render(request, 'talent/candidate_form.html', {
        'form': form, 
        'title': f"Editar Especialista: {cand.full_name}",
        'regions_communes': REGIONS_COMMUNES,
        'taxonomy_data': SPECIALTY_TAXONOMY,
    })

@login_required
def candidate_detail(request, pk):
    cand = get_object_or_404(SpecialistCandidate, pk=pk)
    evaluations = cand.evaluations.select_related('evaluator').order_by('-evaluation_date', '-created_at')
    latest_eval = evaluations.first()
    
    return render(request, 'talent/candidate_detail.html', {
        'candidate': cand,
        'evaluations': evaluations,
        'latest_eval': latest_eval,
        'timeline': audit_timeline('SpecialistCandidate', cand.pk),
        'candidate_statuses': CandidateStatusEnum.choices,
    })


@login_required
def candidate_pdf(request, pk):
    candidate = get_object_or_404(SpecialistCandidate, pk=pk)
    evaluations = list(candidate.evaluations.select_related('evaluator').order_by('-evaluation_date', '-created_at'))
    payload = build_candidate_pdf(candidate, evaluations)
    filename = f"ficha-especialista-{slugify(candidate.full_name) or candidate.pk}.pdf"
    response = HttpResponse(payload, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_POST
@transaction.atomic
def candidate_status_override(request, pk):
    if not is_admin(request.user):
        raise PermissionDenied
    candidate = get_object_or_404(SpecialistCandidate.objects.select_for_update(), pk=pk)
    new_status = request.POST.get('status', '').strip()
    reason = request.POST.get('reason', '').strip()
    valid_statuses = {value for value, _ in CandidateStatusEnum.choices}
    if new_status not in valid_statuses:
        messages.error(request, 'Selecciona un estado válido.')
        return redirect('talent:candidate_detail', pk=pk)
    if not reason:
        messages.error(request, 'El motivo de la excepción administrativa es obligatorio.')
        return redirect('talent:candidate_detail', pk=pk)
    old_status = candidate.status
    candidate.status = new_status
    candidate.save(update_fields=['status', 'updated_at'])
    AuditLog.objects.create(
        user=request.user,
        action='TALENT_STATUS_OVERRIDE',
        entity_name='SpecialistCandidate',
        entity_id=str(candidate.pk),
        field_changed='status',
        old_value=old_status,
        new_value=new_status,
        description=reason,
    )
    messages.success(request, 'La excepción de estado quedó registrada en auditoría.')
    return redirect('talent:candidate_detail', pk=pk)

@login_required
@transaction.atomic
def evaluation_create(request, candidate_pk=None):
    candidate = get_object_or_404(SpecialistCandidate, pk=candidate_pk) if candidate_pk else None
    
    if request.method == 'POST':
        form = EvaluationRubric7DForm(request.POST)
        if form.is_valid():
            ev = form.save(commit=False)
            ev.candidate = SpecialistCandidate.objects.select_for_update().get(pk=ev.candidate_id)
            ev.evaluator = request.user
            
            # Run Scoring Engine
            result = TalentScoringEngine.evaluate(
                dim_case_study=ev.dim_case_study,
                dim_portfolio=ev.dim_portfolio,
                dim_tech_specific=ev.dim_tech_specific,
                dim_cardinal_skills=ev.dim_cardinal_skills,
                dim_experience=ev.dim_experience,
                dim_principles_safety=ev.dim_principles_safety,
                dim_innovation_rndi=ev.dim_innovation_rndi,
                evaluation_date=ev.evaluation_date
            )
            
            ev.total_weighted_score = result['weighted_score']
            ev.is_knockout = result['is_knockout']
            ev.result_status = result['result_status']
            ev.valid_until = result['valid_until']
            ev.save()
            
            # Sync candidate status
            cand_obj = ev.candidate
            old_status = cand_obj.status
            cand_obj.status = ev.result_status
            cand_obj.save(update_fields=['status'])
            if old_status != cand_obj.status:
                record_state_transition(
                    request.user,
                    'SpecialistCandidate',
                    cand_obj.pk,
                    'EVALUATION_STATUS',
                    old_status,
                    cand_obj.status,
                    f'Estado actualizado por la evaluación 7D #{ev.pk}.',
                )
            
            if ev.is_knockout:
                messages.error(request, f"Evaluación finalizada: {result['verdict_message']}")
            else:
                messages.success(request, f"Evaluación 7D guardada exitosamente. Score: {ev.total_weighted_score}/100 - {result['verdict_message']}")
                
            return redirect('talent:candidate_detail', pk=cand_obj.pk)
    else:
        initial = {'evaluation_date': date.today()}
        if candidate:
            initial['candidate'] = candidate
        form = EvaluationRubric7DForm(initial=initial)
        
    return render(request, 'talent/evaluation_form.html', {
        'form': form,
        'candidate': candidate,
    })

@login_required
def evaluation_detail(request, pk):
    eval_obj = get_object_or_404(EvaluationRubric7D.objects.select_related('candidate', 'evaluator'), pk=pk)
    return render(request, 'talent/evaluation_detail.html', {'eval': eval_obj})


@login_required
def taxonomy_dictionary(request):
    """
    R3: Diccionario visual interactivo de la taxonomía oficial de 9 partidas,
    subcategorías y especialidades técnicas.
    """
    specialist_counts = dict(SpecialistCandidate.objects.filter(
        status=CandidateStatusEnum.APROBADO_CARTERA).values('category_code').annotate(total=Count('pk')).values_list('category_code', 'total'))

    total_specialties = sum(
        len(specs)
        for cat in SPECIALTY_TAXONOMY.values()
        for specs in cat["subcategories"].values()
    )

    return render(request, 'talent/dictionary.html', {
        'taxonomy': SPECIALTY_TAXONOMY,
        'specialist_counts': specialist_counts,
        'total_categories': len(SPECIALTY_TAXONOMY),
        'total_specialties': total_specialties,
    })
