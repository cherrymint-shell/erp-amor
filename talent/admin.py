from django.contrib import admin
from .models import SpecialistCandidate, EvaluationRubric7D

@admin.register(SpecialistCandidate)
class SpecialistCandidateAdmin(admin.ModelAdmin):
    list_display = ('rut', 'first_name', 'last_name', 'category_code', 'specialty_title', 'seniority', 'trl_level', 'status', 'availability')
    search_fields = ('rut', 'first_name', 'last_name', 'specialty_title')
    list_filter = ('category_code', 'seniority', 'trl_level', 'status', 'availability')

@admin.register(EvaluationRubric7D)
class EvaluationRubric7DAdmin(admin.ModelAdmin):
    list_display = ('candidate', 'evaluator', 'evaluation_date', 'total_weighted_score', 'is_knockout', 'result_status', 'valid_until')
    search_fields = ('candidate__rut', 'candidate__first_name', 'candidate__last_name')
    list_filter = ('result_status', 'is_knockout', 'evaluation_date')
